import hashlib
import importlib.util
import io
import json
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("installer", ROOT / "scripts/install-plugin-release.py")
installer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(installer)


class ArtifactDistributionTest(unittest.TestCase):
    def test_source_only_checkout_builds_all_artifacts_and_installable_marketplace(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "source"
            shutil.copytree(ROOT, root, ignore=shutil.ignore_patterns(".git", "dist", "plugins", ".cache", "__pycache__"))
            output = root / "dist"
            for target, prefix in (("openai", "astria"), ("claude", "astria-claude"),
                                   ("grok", "astria-grok"), ("gemini", "astria-gemini"),
                                   ("antigravity", "astria-antigravity"),
                                   ("marketplace", "astria-marketplace")):
                result = subprocess.run(["python3", str(root / "scripts/build-plugin.py"), "--target", target],
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                version = json.loads((root / "packaging/openai/plugin.json").read_text())["version"]
                archive = output / f"{prefix}-{version}.zip"
                self.assertTrue(archive.is_file())
                self.assertEqual(hashlib.sha256(archive.read_bytes()).hexdigest(),
                                 archive.with_suffix(".zip.sha256").read_text().split()[0])
            name = f"astria-marketplace-{version}.zip"
            payload = (output / name).read_bytes()
            checksum = (output / f"{name}.sha256").read_text()
            installed = Path(directory) / "installed"
            # Exercise the same verified download/extraction flow used by end users.
            with patch.object(installer, "download", side_effect=[payload, checksum.encode()]):
                installer.install(version, installed)
            for relative, key in ((".agents/plugins/marketplace.json", "codex"),
                                  (".claude-plugin/marketplace.json", "claude"),
                                  (".grok-plugin/marketplace.json", "grok"),
                                  (".cursor-plugin/marketplace.json", "cursor")):
                entry = json.loads((installed / relative).read_text())["plugins"][0]
                source = entry["source"]
                path = source["path"] if isinstance(source, dict) else source
                self.assertTrue((installed / path / "skills/prompt-writing/SKILL.md").is_file(), key)
            self.assertTrue((installed / "plugins/astria/bin/astria").stat().st_mode & 0o111)
            self.assertEqual(json.loads((installed / "plugins/astria/plugin.json").read_text())["name"], "astria")
            with zipfile.ZipFile(output / f"astria-{version}.zip") as bundle:
                self.assertEqual(json.loads(bundle.read("plugin.json"))["name"], "astria-mcp")
            (output / "marketplace/stale-payload").write_text("must not ship")
            result = subprocess.run(["python3", str(root / "scripts/build-plugin.py"), "--target", "marketplace"], capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((output / name).read_bytes(), payload)
            self.assertFalse((root / "plugins").exists())
            self.assertFalse((root / ".agents/plugins/marketplace.json").exists())
            result = subprocess.run(["python3", str(root / "scripts/set-plugin-version.py"), "9.8.7"], capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            result = subprocess.run(["python3", str(root / "scripts/build-plugin.py"), "--target", "marketplace"], capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((output / "astria-marketplace-9.8.7.zip").is_file())

    def test_default_branch_marketplace_points_at_built_marketplace_branch(self):
        # ChatGPT desktop adds a Git marketplace without a branch, so the default branch only points at built packages.
        pointer = json.loads((ROOT / ".agents/plugins/marketplace.json").read_text())
        codex = json.loads((ROOT / "packaging/marketplaces/codex.json").read_text())
        self.assertEqual([plugin["source"] for plugin in pointer["plugins"]],
                         [{"source": "git-subdir", "url": "https://github.com/astriaai/skills.git",
                           "path": plugin["source"]["path"], "ref": "marketplace"} for plugin in codex["plugins"]])

    def test_gemini_release_assets_are_installable_extensions(self):
        # Gemini CLI installs the release asset named for the host platform; its root must be the extension.
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            result = subprocess.run(["python3", str(ROOT / "scripts/build-plugin.py"), str(output), "--target", "gemini"],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            version = json.loads((ROOT / ".claude-plugin/plugin.json").read_text())["version"]
            archive = output / f"astria-gemini-{version}.zip"
            for platform in ("darwin", "linux", "win32"):
                self.assertEqual((output / f"{platform}.{archive.name}").read_bytes(), archive.read_bytes())
            with zipfile.ZipFile(archive) as bundle:
                names = set(bundle.namelist())
                manifest = json.loads(bundle.read("gemini-extension.json"))
            self.assertEqual(manifest["mcpServers"], {"astria": {"type": "http", "url": "https://mcp.astria.ai/mcp",
                                                                 "headers": {"X-Astria-Plugin-Version": version}}})
            self.assertIn("GEMINI.md", names)
            skills = json.loads((ROOT / "packaging/marketplaces/claude.json").read_text())["plugins"][0]["skills"]
            for skill in skills:
                self.assertIn(f"skills/{Path(skill).name}/SKILL.md", names)
            self.assertEqual(json.loads((ROOT / "gemini-extension.json").read_text()), manifest)

    def test_rejects_corrupt_download_before_extracting(self):
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "plugin"
            with self.assertRaisesRegex(ValueError, "checksum"):
                installer.extract_verified(b"corrupt", "0" * 64, destination)
            self.assertFalse(destination.exists())

    def test_rejects_archive_traversal_and_symlinks(self):
        for filename, mode in (("../outside", 0o100644), ("/outside", 0o100644), ("link", 0o120777)):
            payload = io.BytesIO()
            with zipfile.ZipFile(payload, "w") as archive:
                member = zipfile.ZipInfo(filename)
                member.external_attr = mode << 16
                archive.writestr(member, "outside")
            contents = payload.getvalue()
            with tempfile.TemporaryDirectory() as directory:
                with self.assertRaisesRegex(ValueError, "unsafe path|symlink"):
                    installer.extract_verified(contents, hashlib.sha256(contents).hexdigest(), Path(directory))

    def test_rejects_existing_install_without_downloading_or_changing_it(self):
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory)
            (destination / "user-file").write_text("keep")
            with patch.object(installer, "download") as download:
                with self.assertRaisesRegex(ValueError, "already exists"):
                    installer.install("1.5.17", destination)
                download.assert_not_called()
            self.assertEqual((destination / "user-file").read_text(), "keep")

    def codex_calls(self, registered):
        with patch.object(installer.subprocess, "run") as run:
            installer.register_codex(Path("/plugins/new"), registered)
        return [call.args[0][2:] for call in run.call_args_list]

    def test_register_codex_replaces_only_a_different_local_registration(self):
        install = [["marketplace", "add", "/plugins/new"], ["add", "astria@astria"]]
        self.assertEqual(self.codex_calls(None), install)
        self.assertEqual(self.codex_calls({"sourceType": "local", "source": "/plugins/new"}), install)
        self.assertEqual(
            self.codex_calls({"sourceType": "local", "source": "/plugins/old"}),
            [["marketplace", "remove", "astria"], *install],
        )

    def test_register_codex_leaves_a_git_registration_alone(self):
        registered = {"sourceType": "git", "source": "https://github.com/astriaai/skills.git"}
        with (
            patch("sys.argv", ["install-plugin-release.py", "--version", "1.5.28", "--register-codex"]),
            patch("sys.stderr", new_callable=io.StringIO) as stderr,
            patch.object(installer.shutil, "which", return_value="/usr/bin/codex"),
            patch.object(installer, "registered_source", return_value=registered),
            patch.object(installer, "install") as install,
            patch.object(installer, "register_codex") as register,
            self.assertRaises(SystemExit) as stopped,
        ):
            installer.main()
        self.assertEqual(stopped.exception.code, 1)
        self.assertIn("codex plugin marketplace upgrade astria", stderr.getvalue())
        install.assert_not_called()
        register.assert_not_called()


if __name__ == "__main__":
    unittest.main()
