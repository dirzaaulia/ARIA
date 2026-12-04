# Migrating Daily Work from Antigravity to A.R.I.A.

A.R.I.A. provides feature parity for daily engineering workflows across both **Remote Cloud (`https://aria.dirzaaulia.com`)** and **Direct Local (`127.0.0.1:8765`)**:

| Antigravity Workflow | A.R.I.A. Equivalent |
| --- | --- |
| IDE Chat & Multi-Step Coding | **Control Center UI** (`Auto`, `Direct`, `Team`, `Mission` modes) + **Native `$0` ReAct** or **`agy acp`** |
| `AGENTS.md`, `.openspec`, `SKILL.md` Rules | Auto-loaded & pinned on every turn by `rule_loader.py` + `STRICT_TRUTH_AND_RULE_POLICY` |
| Ask / Clarify Before Guessing | `ask_user` tool pauses via `ApprovalPanel` instead of fabricating/mocking missing data |
| `/plan`, `/grill-me`, `/review`, `/verify`, `/compact` | Built-in **Slash Command Palette** (`PromptComposer` -> `SlashCommandMenu`) |
| Subagent Delegation | `delegate_subagent` (`researcher`, `code_reviewer`, `security_reviewer`, `test_engineer`) + Swarm |
| MCP Servers | Config-driven stdio `MCPRegistry` (`mcp_list_tools` / `mcp_call_tool`) |
| Web Lookup (`search_web` / URL fetch) | `$0` SSRF-safe `web_search` & `web_fetch` (auto-disabled in `--strict-offline`) |
| File Explorer, Diff Review, Merge | Isolated `.aria-worktrees/<id>` + **Monaco Diff Editor** (`DiffPanel`) + Merge/Discard |
| Android CLI / Compose Preview / Emulator | Built-in `android_tools.py` + `ArtifactGallery` |
| Auth & Cross-Device Access | **Cloudflare Access Zero-Click**, **Owner Passkey (30d)**, & **`uv run aria open --start`** |

## Recommended Daily Setup
- **On Desktop/Laptop (working on local repos):** Run `uv run aria open --start` (or `--strict-offline` for sensitive/offline work) to pair your local runner with `https://aria.dirzaaulia.com`.
- **On Mobile / Any Browser:** Open `https://aria.dirzaaulia.com` and sign in via **Cloudflare Access** or **Passkey** to run tasks on your Oracle 24/7 workspaces.
