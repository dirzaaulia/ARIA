# Spec 02 — Multi-Agent Orchestration, Context & MCP

## LangGraph Self-Healing Workflow
- Graph nodes: `plan -> context -> approval_gate -> execute -> verify -> review -> END`.
- `approval_gate` uses LangGraph `interrupt()` backed by `AsyncPostgresSaver` for `mission` mode or high-risk commands.
- `verify` loops back to `execute` with `verify_feedback` up to `max_retries` (`ARIA_MAX_VERIFY_RETRIES`) when quality checks fail, emitting `EventKind.QUALITY_RETRY`.
- `review` runs `AgentRole.CODE_REVIEWER` in `mission` mode, emitting `EventKind.REVIEW_COMPLETED`.

## Progressive Context Disclosure
- `ContextEngine` assembles bounded context (`default_budget_chars=12000`): project rule files, `tree-sitter` AST repo maps (`ast_mapper.py`), hybrid `pgvector`+FTS memory hits, and objective-referenced files.

## ACP & MCP Integration
- `AntigravityACPAdapter` forwards enabled `McpServerStdio` entries from `MCPRegistry`, enforces `acp_task_timeout_s`, and terminates subprocesses on `cancel()`.
- `ZeroCostLLMRouter` protects each provider with `ProviderCircuitBreaker` (`CLOSED -> OPEN -> HALF_OPEN`) and jittered retries.
