"""Pure domain safety classifier for Android CLI, Android Studio, Gradle, and ADB."""

from pathlib import PurePath

from aria.domain.entities import SafetyDecision

_ANDROID_READ_ONLY = frozenset({"info", "describe", "docs", "layout", "screen", "help"})
_ANDROID_DEV_LOOP = frozenset({"run", "install"})
_STUDIO_SAFE = frozenset(
    {
        "check",
        "analyze-file",
        "find-declaration",
        "find-usages",
        "render-compose-preview",
        "version-lookup",
        "open-file",
    }
)
_EMULATOR_SAFE = frozenset({"list", "start", "stop"})
_ADB_SAFE = frozenset({"devices", "version", "get-state", "get-serialno"})
_GRADLE_PUBLISH_MARKERS = ("publish", "upload", "bundle", "signing")


def _extract_subcommands(tokens: list[str], *, skip_arg_flags: set[str]) -> list[str]:
    positional: list[str] = []
    i = 1
    while i < len(tokens):
        tok = tokens[i]
        if tok in skip_arg_flags:
            i += 2
            continue
        if tok.startswith("-"):
            i += 1
            continue
        positional.append(tok.lower())
        i += 1
    return positional


def _eval_android_cli(args: list[str]) -> SafetyDecision:
    if not args:
        return SafetyDecision(True, False, "Auto-approved Android CLI inspection", "low")
    sub = args[0]
    action = args[1] if len(args) > 1 else ""
    if sub in _ANDROID_READ_ONLY:
        return SafetyDecision(True, False, f"Auto-approved read-only android {sub}", "low")
    if sub in _ANDROID_DEV_LOOP:
        return SafetyDecision(True, False, f"Auto-approved Android dev-loop command: android {sub}", "low")
    if sub == "studio" and (not action or action in _STUDIO_SAFE):
        return SafetyDecision(True, False, f"Auto-approved Android Studio {action or 'cmd'}", "low")
    if sub == "emulator":
        if not action or action in _EMULATOR_SAFE:
            return SafetyDecision(True, False, f"Auto-approved android emulator {action or 'list'}", "low")
        return SafetyDecision(
            True, True, f"Destructive/create android emulator {action} requires HITL", "high"
        )
    if sub == "sdk":
        if action == "list" or not action:
            return SafetyDecision(True, False, "Auto-approved android sdk list", "low")
        return SafetyDecision(True, True, f"Android SDK mutation '{action}' requires HITL", "high")
    return SafetyDecision(True, True, f"Android CLI command 'android {sub}' requires approval", "medium")


def _eval_adb(tokens: list[str], args: list[str]) -> SafetyDecision:
    if not args:
        return SafetyDecision(True, False, "Auto-approved adb inspection", "low")
    sub = args[0]
    if sub in _ADB_SAFE:
        return SafetyDecision(True, False, f"Auto-approved read-only adb {sub}", "low")
    if sub == "logcat" and any(f in tokens for f in ("-d", "--dump")):
        return SafetyDecision(True, False, "Auto-approved bounded adb logcat dump", "low")
    if sub == "uninstall" or (sub == "shell" and any(t.lower() == "rm" for t in args[1:])):
        return SafetyDecision(True, True, f"Destructive device command 'adb {sub}' requires HITL", "high")
    return SafetyDecision(True, True, f"ADB device command 'adb {sub}' requires approval", "medium")


def _eval_gradle(tokens: list[str]) -> SafetyDecision:
    joined = " ".join(tokens[1:]).lower()
    if any(m in joined for m in _GRADLE_PUBLISH_MARKERS):
        return SafetyDecision(True, True, "Gradle release/publish task requires HITL approval", "high")
    return SafetyDecision(True, False, "Auto-approved Gradle dev build/test task", "low")


def evaluate_android_command(segment: str) -> SafetyDecision | None:
    """Evaluates a single shell segment if it invokes android CLI, Gradle, or ADB."""
    tokens = segment.strip().split()
    if not tokens:
        return None
    raw_head = tokens[0].strip("\"'")
    head = PurePath(raw_head).name.lower().removesuffix(".exe").removesuffix(".bat")
    if head == "android":
        args = _extract_subcommands(tokens, skip_arg_flags={"--sdk"})
        return _eval_android_cli(args)
    if head in {"gradlew", "gradle"}:
        return _eval_gradle(tokens)
    if head == "adb":
        args = _extract_subcommands(tokens, skip_arg_flags={"-s", "-t", "-H", "-P"})
        return _eval_adb(tokens, args)
    return None
