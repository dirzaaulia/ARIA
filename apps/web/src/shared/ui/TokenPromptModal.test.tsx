import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ariaApi } from "@/shared/api/client";
import { TokenPromptModal } from "./TokenPromptModal";

describe("TokenPromptModal", () => {
  afterEach(() => {
    cleanup();
    window.localStorage.clear();
    vi.restoreAllMocks();
  });

  it("exchanges token for HttpOnly session cookie and invokes callbacks", async () => {
    const loginSpy = vi.spyOn(ariaApi, "loginWithSession").mockResolvedValue({ authenticated: true });
    const onClose = vi.fn();
    const onSaved = vi.fn();

    render(<TokenPromptModal open={true} onClose={onClose} onSaved={onSaved} />);

    const input = screen.getByPlaceholderText("Paste ARIA_API_TOKEN...");
    fireEvent.change(input, { target: { value: "my-secret-token" } });
    fireEvent.click(screen.getByText("Save & Reconnect"));

    await waitFor(() => {
      expect(loginSpy).toHaveBeenCalledWith({ token: "my-secret-token" });
      expect(onSaved).toHaveBeenCalledTimes(1);
      expect(onClose).toHaveBeenCalledTimes(1);
    });
  });

  it("clears token when Clear Token is clicked", () => {
    window.localStorage.setItem("aria_api_token", "old-tok");
    const onClose = vi.fn();
    const onSaved = vi.fn();

    render(<TokenPromptModal open={true} onClose={onClose} onSaved={onSaved} />);
    fireEvent.click(screen.getByText("Clear Token"));

    expect(window.localStorage.getItem("aria_api_token")).toBeNull();
    expect(onSaved).toHaveBeenCalledTimes(1);
  });
});
