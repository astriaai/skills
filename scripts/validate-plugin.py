#!/usr/bin/env python3
"""Validate manifests and prove the generated plugin matches its sources."""

import argparse
import hashlib
import json
import re
import runpy
import struct
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
MARKETPLACE_ROOT = ROOT / "dist" / "marketplace"
PLUGIN_ROOT = MARKETPLACE_ROOT / "plugins" / "astria"
CLAUDE_ROOT = MARKETPLACE_ROOT / "plugins" / "astria-claude"
GROK_ROOT = MARKETPLACE_ROOT / "plugins" / "astria-grok"
GEMINI_ROOT = MARKETPLACE_ROOT / "plugins" / "astria-gemini"
ANTIGRAVITY_ROOT = MARKETPLACE_ROOT / "plugins" / "astria-antigravity"
SEMVER = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$")


def read_json(path):
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def require(condition, message):
    if not condition:
        raise SystemExit(f"validate-plugin: {message}")


def file_map(directory):
    return {
        path.relative_to(directory).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in directory.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc"
    }


def validate_tool_examples(sources):
    # Offline: schemas come from the bundled shared CLI, not a second tool list.
    core = runpy.run_path(str(ROOT / "bin" / "astria"), run_name="astria_plugin_validation")
    schemas = {tool["name"]: tool["inputSchema"] for tool in core["operation_catalog"]()}
    for source in sources.values():
        for path in source.rglob("*.md"):
            for block in re.findall(r"```json\s*\n(.*?)\n```", path.read_text(encoding="utf-8"), re.DOTALL):
                example = json.loads(block)
                if not isinstance(example, dict) or "tool" not in example:
                    continue
                name = example["tool"]
                require(name in schemas, f"unknown tool in {path}: {name}")
                schema = schemas[name]
                arguments = example["arguments"]
                require(isinstance(arguments, dict), f"non-object arguments in {path}")
                require(not set(arguments) - schema["properties"].keys(), f"unknown arguments in {path}: {name}")
                require(set(schema["required"]) <= arguments.keys(), f"missing arguments in {path}: {name}")
                for key, value in arguments.items():
                    field = schema["properties"][key]
                    require(valid_example_value(value, field), f"invalid {name}.{key} value in {path}")


def valid_example_value(value, field):
    if "anyOf" in field:
        return any(valid_example_value(value, alternative) for alternative in field["anyOf"])
    valid = {
        "string": isinstance(value, str),
        "boolean": isinstance(value, bool),
        "null": value is None,
        "array": isinstance(value, list),
    }[field["type"]]
    if not valid or ("enum" in field and value not in field["enum"]):
        return False
    return all(valid_example_value(item, field["items"]) for item in value) if field["type"] == "array" else True



def mcp_config(version=None, header_field=None):
    headers = {header_field: {"X-Astria-Plugin-Version": version}} if header_field else {}
    return {"mcpServers": {"astria": {"type": "http", "url": "https://mcp.astria.ai/mcp", **headers}}}


def validate_grok(claude):
    grok = read_json(GROK_ROOT / ".grok-plugin" / "plugin.json")
    cursor = read_json(GROK_ROOT / ".cursor-plugin" / "plugin.json")
    require({key: grok[key] for key in claude} == claude, "Grok metadata differs from canonical metadata")
    require(cursor == {**grok, "skills": "./skills/", "mcpServers": "./mcp.json"}, "Cursor manifest is stale")
    require(file_map(GROK_ROOT / "skills") == file_map(PLUGIN_ROOT / "skills"), "Grok skills differ from canonical skills")
    for filename in (".mcp.json", "mcp.json"):
        require(read_json(GROK_ROOT / filename) == mcp_config(), f"Grok {filename} is stale")
    require((GROK_ROOT / grok["logo"]).read_bytes() == (PLUGIN_ROOT / "assets" / "logo.png").read_bytes(), "Grok logo is stale")
    require((GROK_ROOT / "LICENSE").read_bytes() == (ROOT / "LICENSE").read_bytes(), "Grok license is stale")
    require((GROK_ROOT / "README.md").read_bytes() == (ROOT / "docs" / "GROK.md").read_bytes(), "Grok README is stale")
    require(not (GROK_ROOT / "hooks").exists(), "Grok MCP workflows need no login hooks")
    require(not (GROK_ROOT / "bin").exists(), "Grok package should use the hosted MCP")
    require(not list(GROK_ROOT.rglob("*.pyc")), "Grok package contains Python bytecode")

    for host, source in (
        ("grok", {"type": "local", "path": "./plugins/astria-grok"}),
        ("cursor", "./plugins/astria-grok"),
    ):
        marketplace = read_json(MARKETPLACE_ROOT / f".{host}-plugin" / "marketplace.json")
        require(marketplace["name"] == "astria", f"{host} marketplace name is incorrect")
        require(marketplace["owner"] == claude["author"], f"{host} marketplace owner is incorrect")
        require(len(marketplace["plugins"]) == 1, f"{host} marketplace must contain one Astria entry")
        entry = marketplace["plugins"][0]
        require(entry["source"] == source, f"{host} marketplace source is incorrect")
        for key in ("name", "description", "version", "homepage", "keywords"):
            require(entry[key] == grok[key], f"{host} marketplace {key} is stale")
    require(read_json(MARKETPLACE_ROOT / ".cursor-plugin" / "marketplace.json")["metadata"]["version"] == claude["version"], "Cursor marketplace version is stale")


def validate_gemini(claude):
    gemini = read_json(GEMINI_ROOT / "gemini-extension.json")
    require(gemini == {
        "name": claude["name"],
        "version": claude["version"],
        "description": claude["description"],
        **mcp_config(claude["version"], "headers"),
    }, "Gemini extension manifest is stale")
    require(read_json(ROOT / "gemini-extension.json") == gemini, "root Gemini extension manifest is stale")
    require(file_map(GEMINI_ROOT / "skills") == file_map(PLUGIN_ROOT / "skills"), "Gemini skills differ from canonical skills")
    require((GEMINI_ROOT / "GEMINI.md").read_bytes() == (ROOT / "packaging" / "gemini" / "GEMINI.md").read_bytes(), "Gemini context file is stale")
    require((GEMINI_ROOT / "LICENSE").read_bytes() == (ROOT / "LICENSE").read_bytes(), "Gemini license is stale")
    require(not (GEMINI_ROOT / "bin").exists(), "Gemini package should use the hosted MCP")


def validate_antigravity(claude):
    # Mirrors the fields the Antigravity Marketplace requires; `agy plugin validate --strict` is the full check.
    plugin = read_json(ANTIGRAVITY_ROOT / "plugin.json")
    require(plugin["$schema"] == "https://antigravity.google/schemas/v1/plugin.json", "invalid Antigravity schema")
    for key in ("name", "version", "author", "homepage", "repository", "license"):
        require(plugin[key] == claude[key], f"Antigravity {key} is stale")
    require(120 <= len(plugin["description"]) <= 160, "Antigravity recommends a description of 120-160 characters")
    require(len(plugin["suggestedPrompts"]) <= 3, "Antigravity allows at most three suggested prompts")
    require((ANTIGRAVITY_ROOT / plugin["logo"]).read_bytes() == (PLUGIN_ROOT / "assets" / "logo.png").read_bytes(), "Antigravity logo is stale")
    require(read_json(ANTIGRAVITY_ROOT / "mcp_config.json") == {"mcpServers": {"astria": {"url": "https://mcp.astria.ai/mcp"}}}, "incorrect Antigravity MCP config")
    require(file_map(ANTIGRAVITY_ROOT / "skills") == file_map(PLUGIN_ROOT / "skills"), "Antigravity skills differ from canonical skills")
    require((ANTIGRAVITY_ROOT / "README.md").read_bytes() == (ROOT / "packaging" / "antigravity" / "README.md").read_bytes(), "Antigravity README is stale")
    require((ANTIGRAVITY_ROOT / "LICENSE").read_bytes() == (ROOT / "LICENSE").read_bytes(), "Antigravity license is stale")
    require(not (ANTIGRAVITY_ROOT / "bin").exists(), "Antigravity package should use the hosted MCP")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--expected-version")
    args = parser.parse_args()

    portable = read_json(PLUGIN_ROOT / "plugin.json")
    codex = read_json(PLUGIN_ROOT / ".codex-plugin" / "plugin.json")
    claude = read_json(ROOT / ".claude-plugin" / "plugin.json")
    generated_claude = read_json(PLUGIN_ROOT / ".claude-plugin" / "plugin.json")
    claude_marketplace = read_json(MARKETPLACE_ROOT / ".claude-plugin" / "marketplace.json")
    codex_marketplace = read_json(MARKETPLACE_ROOT / ".agents" / "plugins" / "marketplace.json")

    versions = {
        portable["version"],
        codex["version"],
        claude["version"],
        generated_claude["version"],
        claude_marketplace["metadata"]["version"],
        claude_marketplace["plugins"][0]["version"],
    }
    require(len(versions) == 1, f"version mismatch: {sorted(versions)}")
    version = versions.pop()
    require(SEMVER.fullmatch(version), f"invalid semantic version: {version}")
    if args.expected_version:
        require(version == args.expected_version, f"expected {args.expected_version}, found {version}")

    require(portable["$schema"] == "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json", "invalid portable schema")
    require(portable["name"] == "astria", "marketplace source manifest must use astria")
    require({codex["name"], claude["name"]} == {"astria"}, "native marketplace names must remain astria")
    require(codex["skills"] == "./skills/", "Codex manifest must load ./skills/")
    interface = portable["extensions"]["com.openai"]["interface"]
    require(interface == codex["interface"], "portable and Codex interface metadata differ")
    require(len(interface["defaultPrompt"]) <= 3, "at most three default prompts are allowed")
    require(all(len(prompt) <= 128 for prompt in interface["defaultPrompt"]), "default prompt exceeds 128 characters")
    for field in ("composerIcon", "logo", "logoDark"):
        require(field in interface, f"interface.{field} is required")
        asset = PLUGIN_ROOT / interface[field].removeprefix("./")
        require(asset.is_file(), f"interface.{field} does not exist: {interface[field]}")
        contents = asset.read_bytes()
        require(contents.startswith(b"\x89PNG\r\n\x1a\n"), f"interface.{field} must be a PNG")
        width, height = struct.unpack(">II", contents[16:24])
        require(width == height, f"interface.{field} must be square, found {width}x{height}")

    marketplace_entry = codex_marketplace["plugins"][0]
    require(codex_marketplace["name"] == "astria", "Codex marketplace name must be astria")
    require(marketplace_entry["name"] == "astria", "Codex marketplace plugin must be astria")
    require(marketplace_entry["source"] == {"source": "local", "path": "./plugins/astria"}, "Codex marketplace source is incorrect")
    require(marketplace_entry["policy"] == {"installation": "AVAILABLE", "authentication": "ON_INSTALL"}, "Codex marketplace policy is incorrect")

    sources = {
        Path(entry).name: ROOT / Path(entry).name
        for entry in claude_marketplace["plugins"][0]["skills"]
    }
    require(claude_marketplace == read_json(ROOT / "packaging" / "marketplaces" / "claude.json"), "Claude marketplace template is stale")
    require(codex_marketplace == read_json(ROOT / "packaging" / "marketplaces" / "codex.json"), "Codex marketplace template is stale")
    generated = {path.name: path for path in (PLUGIN_ROOT / "skills").iterdir() if path.is_dir()}
    require(sources.keys() == generated.keys(), "generated skill names do not match the source marketplace")
    for name, source in sources.items():
        require(file_map(source) == file_map(generated[name]), f"generated skill differs from source: {name}")

    require(claude_marketplace["plugins"][0]["source"] == "./plugins/astria-claude", "Claude marketplace must use the chat-compatible package")
    require(read_json(CLAUDE_ROOT / ".claude-plugin" / "plugin.json") == claude, "Claude manifest is stale")
    require(not (CLAUDE_ROOT / "bin").exists(), "top-level bin prevents Claude chat and Cowork installation")
    require(not (CLAUDE_ROOT / "hooks").exists(), "Claude OAuth workflows need no login hooks")
    require(file_map(CLAUDE_ROOT / "skills") == file_map(PLUGIN_ROOT / "skills"), "Claude and OpenAI skills differ")
    require((CLAUDE_ROOT / ".mcp.json").read_bytes() == (ROOT / ".mcp.json").read_bytes(), "Claude MCP configuration is stale")
    require((CLAUDE_ROOT / "README.md").read_bytes() == (ROOT / "docs" / "CLAUDE.md").read_bytes(), "Claude README is stale")
    require(len((CLAUDE_ROOT / "README.md").read_text().split()) >= 40, "Claude directory requires a README of at least 40 words")
    require(claude["license"] == "MIT", "Claude license is required")
    require(not list(CLAUDE_ROOT.rglob("*.pyc")), "Claude plugin contains Python bytecode")

    validate_tool_examples(sources)
    validate_grok(claude)
    validate_gemini(claude)
    validate_antigravity(claude)

    require((ROOT / "bin" / "astria").read_bytes() == (PLUGIN_ROOT / "bin" / "astria").read_bytes(), "generated CLI is stale")
    require((ROOT / "mcp.json").read_bytes() == (PLUGIN_ROOT / "mcp.json").read_bytes(), "generated MCP config is stale")
    mcp = read_json(PLUGIN_ROOT / "mcp.json")
    require(mcp["$schema"] == "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json", "invalid MCP schema")
    require(mcp["mcpServers"] == {"astria": {"type": "streamable-http", "url": "https://mcp.astria.ai/mcp"}}, "incorrect Astria MCP endpoint")
    require(codex["mcpServers"] == "./.mcp.json", "Codex MCP wiring is missing")
    require(read_json(PLUGIN_ROOT / ".mcp.json") == mcp_config(version, "http_headers"), "incorrect Codex MCP config")
    require(read_json(ROOT / ".mcp.json") == mcp_config(version, "headers"), "incorrect Claude MCP config")
    require(not (ROOT / "hooks" / "hooks.json").exists(), "CLI login hook must not run in MCP plugins")
    require(not (PLUGIN_ROOT / "hooks").exists(), "OpenAI directory packages cannot contain hooks")
    require(not list(PLUGIN_ROOT.rglob("*.pyc")), "generated plugin contains .pyc files")
    require(not list(PLUGIN_ROOT.rglob("__pycache__")), "generated plugin contains __pycache__")

    print(f"Astria plugin {version} is valid ({len(sources)} skills)")


if __name__ == "__main__":
    main()
