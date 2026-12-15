"""Declarative specs for the Android CLI, Android Studio & ADB agent tools."""

from aria.domain.agent_tools import ToolSpec

STUDIO_ACTIONS = {
    "check",
    "analyze-file",
    "find-declaration",
    "find-usages",
    "render-compose-preview",
    "version-lookup",
    "open-file",
}

ANDROID_TOOL_SPECS: tuple[ToolSpec, ...] = (
    ToolSpec(
        "android_info",
        "Inspect local Android SDK, devices, and environment info.",
        {
            "type": "object",
            "properties": {"fields": {"type": "string", "default": ""}},
        },
        read_only=True,
    ),
    ToolSpec(
        "android_describe",
        "Describe Gradle/Android project structure, build targets & APK outputs.",
        {
            "type": "object",
            "properties": {"project_dir": {"type": "string", "default": "."}},
        },
        read_only=True,
    ),
    ToolSpec(
        "android_docs",
        "Search or fetch official Google Android Developer documentation.",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["search", "fetch"], "default": "search"},
                "target": {"type": "string"},
            },
            "required": ["target"],
        },
        read_only=True,
    ),
    ToolSpec(
        "android_studio",
        "Run official `android studio` IDE commands.",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": sorted(STUDIO_ACTIONS)},
                "file_path": {"type": "string", "default": ""},
                "symbol": {"type": "string", "default": ""},
                "composable": {"type": "string", "default": ""},
                "artifacts": {"type": "array", "items": {"type": "string"}, "default": []},
                "project": {"type": "string", "default": ""},
            },
            "required": ["action"],
        },
        read_only=True,
    ),
    ToolSpec(
        "android_emulator",
        "List, start, or stop Android Virtual Devices (AVDs).",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["list", "start", "stop"], "default": "list"},
                "avd_name": {"type": "string", "default": ""},
            },
            "required": ["action"],
        },
        read_only=False,
    ),
    ToolSpec(
        "android_run",
        "Build, delta-install, and launch Android app on device/emulator.",
        {
            "type": "object",
            "properties": {
                "device": {"type": "string", "default": ""},
                "activity": {"type": "string", "default": ""},
                "debug": {"type": "boolean", "default": False},
            },
        },
        read_only=False,
    ),
    ToolSpec(
        "android_ui_inspect",
        "Capture Android UI layout JSON tree or annotated screen PNG.",
        {
            "type": "object",
            "properties": {
                "mode": {"type": "string", "enum": ["layout", "screenshot"], "default": "layout"},
                "device": {"type": "string", "default": ""},
                "flat": {"type": "boolean", "default": False},
            },
        },
        read_only=True,
    ),
    ToolSpec(
        "adb_logcat",
        "Dump recent bounded ADB logcat lines from connected device.",
        {
            "type": "object",
            "properties": {
                "device": {"type": "string", "default": ""},
                "filter_spec": {"type": "string", "default": ""},
                "lines": {"type": "integer", "default": 80},
            },
        },
        read_only=True,
    ),
)
