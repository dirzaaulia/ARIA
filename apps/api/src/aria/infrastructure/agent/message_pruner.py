"""Sliding tool-output pruner to prevent context rot across long multi-step ReAct loops."""

from dataclasses import replace

from aria.domain.agent_tools import LLMMessage


def prune_tool_history(
    messages: list[LLMMessage],
    keep_recent_tools: int = 4,
    max_old_chars: int = 900,
) -> list[LLMMessage]:
    """Keep the newest N tool outputs verbatim while compacting oversized older tool results."""
    tool_indices = [i for i, m in enumerate(messages) if m.role == "tool"]
    if len(tool_indices) <= keep_recent_tools:
        return messages
    protected = set(tool_indices[-keep_recent_tools:]) if keep_recent_tools > 0 else set()
    pruned: list[LLMMessage] = []
    for idx, msg in enumerate(messages):
        if msg.role == "tool" and idx not in protected and len(msg.content) > max_old_chars:
            dropped = len(msg.content) - 800
            compact = (
                f"{msg.content[:500]}\n"
                f"...[pruned {dropped} chars from earlier tool output]...\n"
                f"{msg.content[-300:]}"
            )
            pruned.append(replace(msg, content=compact))
        else:
            pruned.append(msg)
    return pruned
