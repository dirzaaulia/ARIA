# Spec 02 — Multi-Agent Orchestration, Context, Rules & MCP

## LangGraph Self-Healing Workflow
- Graph nodes: `plan -> context -> approval_gate -> execute -> verify -> review -> END`.
- `approval_gate` uses LangGraph `interrupt()` backed by `AsyncPostgresSaver` for `mission` mode or high-risk commands (`ask_user` / shell / edits).
- `verify` loops back to `execute` with `verify_feedback` up to `max_retries` (`ARIA_MAX_VERIFY_RETRIES`) when quality checks fail, emitting `EventKind.QUALITY_RETRY`.
- `review` runs `AgentRole.CODE_REVIEWER` in `mission` mode, emitting `EventKind.REVIEW_COMPLETED`.

## Always-On Rules, Anti-Fake-Data & Clarification Gate
- `rule_loader.py` deterministically pins `AGENTS.md`, `.aria/rules/*.md`, `.openspec/specs/*.md`, and matching `SKILL.md` files into `NativeCodingAgent`'s system prompt on every turn.
- `STRICT_TRUTH_AND_RULE_POLICY` forbids fabricated/mock data and requires calling `ask_user` whenever data is missing, mismatched, or infeasible.
- UI `SlashCommandMenu` (`/plan`, `/grill-me`, `/review`, `/verify`, `/compact`) maps directly to orchestration modes and compaction.

## Progressive Context Disclosure, ACP & MCP
- `ContextEngine` assembles bounded context (`default_budget_chars=12000`): project rule files, `tree-sitter` AST repo maps (`ast_mapper.py`), hybrid `pgvector`+FTS memory hits, and objective-referenced files.
- `AntigravityACPAdapter` & `ACPPool` manage warm `agy acp` stdio sessions, multi-profile switching, `acp_task_timeout_s`, and `McpServerStdio` forwarding.
- `NativeCodingAgent` + `ToolBelt` provide role-scoped workspace, Git/AST, Android CLI/Studio, MCP, SSRF-safe `$0` `web_fetch`/`web_search`, `ask_user`, and `delegate_subagent` tools.
- `ZeroCostLLMRouter` protects each provider with `ProviderCircuitBreaker` (`CLOSED -> OPEN -> HALF_OPEN`) and jittered retries.
