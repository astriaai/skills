# Astria

This extension connects Gemini CLI to Astria's hosted MCP server
(`https://mcp.astria.ai/mcp`) for image, video and music generation,
references (people, products, garments), and photoshoot templates.

- Sign in once with `/mcp auth astria`. Gemini CLI opens a browser for Astria
  OAuth and stores the token; never ask the user for an API key.
- Use the live Astria tool schemas. Call `list_models` before choosing a model
  rather than assuming model names or prices.
- Generation is asynchronous and may charge the user's Astria balance. Submit
  once with an idempotency key, reuse that key on retries, and check results
  with `get_prompt`.
- Activate the bundled skills when they match the task: `prompt-writing` for
  generation prompts, `packs-guide` for photoshoot templates, `navigation` for
  where things are in the Astria web app, and `landing-page-editor` for
  workspace landing pages.
