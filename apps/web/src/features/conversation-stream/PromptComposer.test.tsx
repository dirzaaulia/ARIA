import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { PromptComposer } from "./PromptComposer";

describe("PromptComposer slash commands", () => {
  it("shows /plan and /compact menu and applies selection", () => {
    const onPromptChange = vi.fn();
    const onModeChange = vi.fn();
    const onCompact = vi.fn();
    render(
      <PromptComposer
        prompt="/p"
        onPromptChange={onPromptChange}
        mode="auto"
        onModeChange={onModeChange}
        engine="auto"
        onEngineChange={vi.fn()}
        autoSpeak={false}
        onToggleAutoSpeak={vi.fn()}
        onOpenVoiceModal={vi.fn()}
        onCompact={onCompact}
        onSubmit={vi.fn()}
        isSending={false}
      />
    );

    const planBtn = screen.getByText("/plan");
    fireEvent.click(planBtn);
    expect(onPromptChange).toHaveBeenCalledWith(expect.stringContaining("/plan "));
  });
});
