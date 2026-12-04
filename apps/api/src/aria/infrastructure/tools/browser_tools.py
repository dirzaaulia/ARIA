"""Zero-cost ($0) SSRF-safe Playwright headless browser inspection tool for NativeCodingAgent."""

import asyncio
import importlib
import uuid
from pathlib import Path
from typing import Any

from aria.domain.agent_tools import ToolSpec
from aria.infrastructure.tools.web_tools import assert_public_url

BROWSER_TOOL_SPECS: tuple[ToolSpec, ...] = (
    ToolSpec(
        name="browser_inspect",
        description=(
            "Open a public URL in headless Chromium ($0), inspect text/console errors, "
            "and capture screenshot."
        ),
        parameters={
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "wait_ms": {"type": "integer", "default": 1500},
                "take_screenshot": {"type": "boolean", "default": True},
            },
            "required": ["url"],
        },
        read_only=True,
    ),
)


async def execute_browser_tool(name: str, args: dict[str, Any], cwd: Path) -> str:
    if name != "browser_inspect":
        raise ValueError(f"Unknown browser tool: {name}")
    url = assert_public_url(str(args["url"]))
    wait_ms = min(max(int(args.get("wait_ms", 1500)), 200), 8000)
    take_shot = bool(args.get("take_screenshot", True))

    try:
        pw_mod = importlib.import_module("playwright.async_api")
    except ImportError:
        return (
            "Playwright is not installed in this environment. "
            "Run `uv add playwright && uv run playwright install chromium` or use `web_fetch`."
        )

    errors: list[str] = []

    def _on_page_error(err: Any) -> None:
        errors.append(str(err))

    async with pw_mod.async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        try:
            page = await browser.new_page(viewport={"width": 1280, "height": 800})
            page.on("pageerror", _on_page_error)
            await page.goto(url, wait_until="domcontentloaded", timeout=20000)
            await asyncio.sleep(wait_ms / 1000.0)
            title = await page.title()
            body_text = (await page.locator("body").inner_text())[:3000]
            lines = [f"Title: {title}", f"URL: {page.url}", f"ConsoleErrors: {len(errors)}"]
            if errors:
                lines.append("Errors: " + " | ".join(errors[:5]))
            if take_shot:
                art_dir = cwd / ".aria-artifacts"
                art_dir.mkdir(parents=True, exist_ok=True)
                fname = f"browser-{uuid.uuid4().hex[:8]}.png"
                await page.screenshot(path=str(art_dir / fname), full_page=False)
                lines.append(f"ARTIFACT_FILE:{fname}")
            lines.append("--- Visible Text ---\n" + body_text)
            return "\n".join(lines)
        finally:
            await browser.close()
