import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { ArtifactGallery } from "./ArtifactGallery";

describe("ArtifactGallery", () => {
  afterEach(() => {
    cleanup();
  });

  it("renders Compose preview thumbnail and toggles fullscreen lightbox", () => {
    render(
      <ArtifactGallery
        conversationId="conv-1"
        artifacts={[{ filename: "compose_123.png", kind: "compose_preview", tool: "android_studio" }]}
      />
    );

    const img = screen.getByAltText("compose_123.png") as HTMLImageElement;
    expect(img.getAttribute("src")).toBe("/api/conversations/conv-1/artifacts/compose_123.png");
    expect(screen.getByText(/Compose Preview/i)).toBeTruthy();

    fireEvent.click(img);
    expect(screen.getByRole("button", { name: /Close preview/i })).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /Close preview/i }));
    expect(screen.queryByRole("button", { name: /Close preview/i })).toBeNull();
  });
});
