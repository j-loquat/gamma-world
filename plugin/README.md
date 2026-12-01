# Gamma World 1E Antigravity MCP App Plugin

Run Gamma World v2 directly inside Antigravity's side pane (`aux_pane`) or full-page sidebar (`global`) so you can generate characters, manage playable sheets, browse the bestiary, and ask your Antigravity agent to write backstories or generate portraits using your subscription with zero extra API billing.

## Installation

1. Copy `plugin.json` and `mcp_config.json` into `~/.gemini/config/plugins/gamma-world/`.
2. Replace `${GAMMA_WORLD_REPO_ROOT}` in `mcp_config.json` with the absolute path to your local Gamma World repository (for example, `C:/Users/david/Downloads/GitHub/Gamma World`).
3. Antigravity discovers new plugins automatically without a restart. Open **Gamma World** from the side pane `+` menu or the left sidebar.

## Exposed MCP Resource & Tools

- **UI Resource**: `ui://gamma-world/app.html` (`text/html;profile=mcp-app`)
- **UI Entrypoint Tool**: `open_gamma_world` (`aux_pane` + `global`)
- **Bestiary Tools**: `list_creatures`, `get_creature`, `roll_encounter`
- **Character Tools**: `generate_character`, `list_characters`, `save_character`, `update_character`, `get_character_prompts`

## Fast UI Iteration

Set `GW_MCP_APP_HTML` to a local HTML file path if you want the MCP server to reload UI edits on each view open without restarting.
