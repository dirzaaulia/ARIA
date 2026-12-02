"""Rolling semantic conversation compactor for long multi-turn threads ($0)."""

from aria.domain.entities import AgentRole, ConversationMessage
from aria.domain.ports import LLMRouterPort


def _format_slice(messages: list[ConversationMessage], char_cap: int = 700) -> str:
    return "\n".join(
        f"[{m.role.upper()}]: {m.content[:char_cap]}" for m in messages if m.content.strip()
    )


def _deterministic_summary(messages: list[ConversationMessage]) -> str:
    lines: list[str] = []
    for m in messages[-12:]:
        snippet = " ".join(m.content.strip().splitlines())[:160]
        if snippet:
            lines.append(f"- {m.role}: {snippet}")
    return "\n".join(lines)


class ConversationCompactor:
    """Compacts older conversation history while keeping recent turns intact."""

    def __init__(self, llm_router: LLMRouterPort | None = None) -> None:
        self._llm = llm_router

    async def compact_messages(self, messages: list[ConversationMessage]) -> str:
        usable = [m for m in messages if m.content.strip()]
        if not usable:
            return "No conversation messages to compact."
        transcript = _format_slice(usable, char_cap=1000)[-12000:]
        if self._llm is None:
            return _deterministic_summary(usable)
        try:
            res = await self._llm.complete(
                system=(
                    "Summarize these engineering conversation turns into concise bullet points: "
                    "User Intent, Files Modified, Architectural Constraints, and Current State."
                ),
                prompt=transcript,
                role=AgentRole.RESEARCHER,
            )
            out = str(res.get("content", "")).strip()
            return out or _deterministic_summary(usable)
        except Exception:
            return _deterministic_summary(usable)

    async def build_history(
        self, messages: list[ConversationMessage], max_chars: int = 9000, keep_recent: int = 6
    ) -> str:
        usable = [m for m in messages if m.content.strip()]
        if not usable:
            return ""
        last_compacted = next(
            (i for i in range(len(usable) - 1, -1, -1) if usable[i].metadata.get("compacted")),
            None,
        )
        if last_compacted is not None:
            usable = usable[last_compacted:]
        raw = _format_slice(usable[-12:], char_cap=850)
        if len(usable) <= keep_recent or len(raw) <= max_chars:
            return raw[:max_chars]
        summary = await self.compact_messages(usable[:-keep_recent])
        recent = _format_slice(usable[-keep_recent:], char_cap=850)
        return f"Compacted Prior Context:\n{summary[:2600]}\n\nRecent Turns:\n{recent}"[:max_chars]
