# Astria MCP server

Astria's hosted MCP server creates and edits images, videos and music, and
manages reusable references, templates and results for one Astria account.

- Endpoint: `https://mcp.astria.ai/mcp`
- Transport: Streamable HTTP
- Nothing to install, and no API key

## Connect

1. Add `https://mcp.astria.ai/mcp` as an MCP server in your client.
2. Sign in to Astria in the browser window that opens and approve access.

Sign-in uses OAuth 2.1 with PKCE (S256), refresh tokens, and either dynamic
client registration or a client ID metadata document. Clients discover the
addresses from `https://mcp.astria.ai/.well-known/oauth-protected-resource`.
There are no separate scopes: a connection can use every tool below, within
what the signed-in account may do.

## Cost

Generation spends the prepaid balance of the connected Astria account. No tool
takes a payment or adds balance; that happens on https://www.astria.ai. When
the balance is too low the action does not run, and the result has
`"status": "blocked"` and `"code": "insufficient_balance"`.

## Tools

Read tools change nothing. Write tools create or change data in the account.
Sensitive writes charge the balance or affect a public post, so clients should
ask the user every time. Each tool's full input schema is in the `tools/list`
response, which needs no sign-in.

### Account and models

| Tool | Type | What it does | Required input |
| --- | --- | --- | --- |
| `get_profile` | Read | Identify the connected Astria account. | None |
| `list_models` | Read | List current image, video and music models with their limits and defaults. | None |

### Generate

| Tool | Type | What it does | Required input |
| --- | --- | --- | --- |
| `generate_images` | Sensitive write | Create or edit images. Charges the balance. | `text` |
| `generate_lookbook_images` | Sensitive write | Create on-model fashion, try-on and lookbook images. Charges the balance. | `text` |
| `generate_video` | Sensitive write | Create a video from a prompt, images or references. Charges the balance. | `video_prompt` |
| `generate_music` | Sensitive write | Create a song, soundtrack or voiceover. Charges the balance. | `text` |
| `enhance_video` | Sensitive write | Upscale a finished video or raise its frame rate, as a new result. Charges the balance. | `id` |
| `run_template` | Sensitive write | Run a photoshoot template on a person or product. Charges the balance. | `slug` |
| `validate_generation` | Read | Check a drafted generation for errors without running it. | `schema_version`, `prompts` |

### Results

| Tool | Type | What it does | Required input |
| --- | --- | --- | --- |
| `open_astria` | Read | Open the gallery of images and videos. | None |
| `list_prompts` | Read | Find past generations. | None |
| `get_prompt` | Read | Check progress and get finished media or errors. | `id` |
| `update_prompt` | Write | Move a result to another template or workspace. | `id` |
| `archive_prompt` | Write | Hide a result, or restore it. | `id` |
| `save_media_as_prompt` | Write | Save finished media made elsewhere as a new result. | `text`, `blob_signed_ids` |
| `attach_prompt_media` | Write | Add an uploaded image or video to a result. | `id`, `blob_signed_id` |
| `replace_prompt_media` | Write | Replace a saved image or video in a result. | `id`, `blob_signed_id` |

### Uploads and analysis

| Tool | Type | What it does | Required input |
| --- | --- | --- | --- |
| `create_upload` | Write | Prepare an upload address for a local file. | `files` |
| `request_upload` | Read | Show the user an upload card. | `purpose` |
| `import_media` | Write | Copy a public HTTPS file or an attachment into Astria. | None |
| `classify_image` | Sensitive write | Identify what an image shows. May charge the balance. | `source` |
| `inspect_video` | Sensitive write | Describe a video as a timestamped prompt. Charges the balance. | None |
| `get_video_inspection` | Read | Get the result of a video inspection. | `id` |
| `compose_video_edit` | Write | Prepare a prompt for editing an existing video. | None |

### References (people, products and garments)

| Tool | Type | What it does | Required input |
| --- | --- | --- | --- |
| `list_references` | Read | Find saved references. | None |
| `get_reference` | Read | Inspect one reference and its images. | `id` |
| `create_reference` | Sensitive write | Create a reusable reference from photos. Charges the balance. | `title`, `name`, `image_url` |
| `update_reference` | Write | Change the title, class or description of a reference. | `id` |
| `archive_reference` | Write | Hide a reference, or restore it. | `id` |
| `detect_reference_regions` | Write | Detect logos, prints and small text on a product reference, replacing earlier detections. | `id`, `blob_id` |

### Templates

| Tool | Type | What it does | Required input |
| --- | --- | --- | --- |
| `list_gallery_templates` | Read | Browse public templates. | None |
| `list_templates` | Read | List available templates. | None |
| `get_template` | Read | Inspect a template, its reference slots and base price. | `slug` |
| `get_template_text` | Read | Read a template's prompts. | `slug` |
| `create_template` | Write | Create an empty template. | `title` |
| `update_template` | Write | Change the title, subtitle or reference categories of a template. | `id` |

### Workspaces

| Tool | Type | What it does | Required input |
| --- | --- | --- | --- |
| `list_workspaces` | Read | List workspaces the account can use. | None |
| `get_workspace` | Read | Inspect a workspace and its landing page. | `id` |
| `create_workspace` | Write | Create a workspace for a brand or team. | `title` |
| `update_workspace` | Write | Change the title, website or landing page of a workspace. | `id` |
| `attach_workspace_images` | Write | Add images to a workspace. | `id` |

### Skills (saved instructions)

| Tool | Type | What it does | Required input |
| --- | --- | --- | --- |
| `list_skills` | Read | List creative workflows. | None |
| `get_skill` | Read | Read the instructions of a workflow. | `name` |
| `create_skill` | Write | Save a private workflow. | `name`, `description`, `body` |
| `update_skill` | Write | Edit a private or workspace workflow. | `name` |

### Agent runs

| Tool | Type | What it does | Required input |
| --- | --- | --- | --- |
| `get_agent_run` | Read | Follow an agent run. | `id` |
| `reply_agent_run` | Sensitive write | Answer an agent's question. The run resumes and may charge the balance. | `id`, `tool_call_id`, `answers` |
| `cancel_agent_run` | Write | Stop an agent run. Generations already submitted finish and are charged. | `id` |

### Instagram

| Tool | Type | What it does | Required input |
| --- | --- | --- | --- |
| `get_instagram_capabilities` | Read | Check the connected Instagram account and supported formats. | `workspace` |
| `list_instagram_posts` | Read | List the posts of a workspace. | `workspace` |
| `get_instagram_post` | Read | Read the status of one post. | `workspace`, `id` |
| `publish_instagram_post` | Sensitive write | Publish or schedule a public post. | `workspace`, `connection_id`, `media_type`, `media`, `idempotency_key` |
| `update_instagram_post` | Sensitive write | Change a scheduled public post. | `workspace`, `id` |
| `retry_instagram_post` | Sensitive write | Publish a failed post again. | `workspace`, `id` |
| `cancel_instagram_post` | Write | Cancel a scheduled post. | `workspace`, `id` |
| `recheck_instagram_post` | Write | Check an unconfirmed post with Instagram, without sending it again. | `workspace`, `id` |

The server also lists tools that only its own result cards call: `search_astria_references`, `get_prompt_view`, `get_agent_run_view`, `save_on_device_result`, `get_on_device_result`, `send_to_computer`.

## Status, retries and errors

- Generation runs in the background. A generation tool returns an ID right
  away; call `get_prompt` with it until the media or an error is ready.
  Checking never charges.
- Generation tools, and most others that change data, accept an
  `idempotency_key`. Repeat a request
  with the same key to retry safely: it is the same submission, not a new one.
- Invalid input returns an error that names the field.

## Limits

120 requests a minute for each connection. Above that the server answers with
HTTP 429.

## Privacy and support

Prompts and media are sent to Astria and to the provider of the model that is
used. See the [privacy policy](https://www.astria.ai/privacy) and
[terms](https://www.astria.ai/terms), or write to support@astria.ai.
