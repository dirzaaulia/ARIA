"""Static command-classification tables for the safety policy engine (pure data)."""

import re

DENY_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"rm\s+-rf\s+(/|~|\\|\$HOME|C:\\|D:\\)", "Refusing destructive root delete"),
    (r":\(\)\s*\{\s*:\|:&\s*\};:", "Refusing fork bomb"),
    (r"mkfs\.", "Refusing filesystem format"),
    (r"dd\s+if=/dev/", "Refusing raw block write"),
)

APPROVAL_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"\bgit\s+push\b", "Pushing changes to remote git repository"),
    (r"\bgit\s+reset\s+--hard\b", "Hard resetting git state"),
    (r"\bgit\s+clean\b", "Cleaning untracked files from git repository"),
    (r"\b(rm|del|erase|rmdir|Remove-Item|Clear-Content|Format-Volume)\b", "Deleting or wiping files"),
    (r"\b(pip|uv|npm|pnpm|yarn)\s+(install|add|remove|uninstall)\b", "Modifying project dependencies"),
    (r"\badb\s+(uninstall|shell\s+rm)\b", "Modifying connected Android device state"),
    (r"\b(Set-Content|Out-File|Add-Content|Invoke-Expression|iex)\b", "Executing mutating shell operation"),
    (
        r"\b(curl|wget|nc|ncat|scp|rsync|ssh|Invoke-WebRequest|Invoke-RestMethod|iwr|irm)\b",
        "Network transfer or remote shell operation",
    ),
    (
        r"(?:^|\s|/)\.env(?:\.|\b)|secret\s+config|print\s+tokens?",
        "Accessing or modifying .env / secret configuration",
    ),
)

SAFE_READ_CMDS: frozenset[str] = frozenset(
    {
        "ls",
        "ll",
        "la",
        "dir",
        "tree",
        "pwd",
        "gl",
        "get-location",
        "get-childitem",
        "gci",
        "get-content",
        "gc",
        "cat",
        "head",
        "tail",
        "select-object",
        "select",
        "select-string",
        "sls",
        "where-object",
        "where",
        "?",
        "sort-object",
        "sort",
        "measure-object",
        "measure",
        "foreach-object",
        "foreach",
        "%",
        "format-table",
        "ft",
        "format-list",
        "fl",
        "findstr",
        "rg",
        "grep",
        "fd",
        "ag",
        "ack",
        "wc",
        "cut",
        "tr",
        "uniq",
        "stat",
        "file",
        "which",
        "get-command",
        "gcm",
        "echo",
        "write-output",
        "test-path",
        "resolve-path",
        "readlink",
        "realpath",
        "cd",
        "set-location",
        "sl",
        "push-location",
        "pushd",
        "type",
        "more",
    }
)
SAFE_GIT_SUBCMDS: frozenset[str] = frozenset(
    {
        "status",
        "log",
        "diff",
        "show",
        "branch",
        "tag",
        "rev-parse",
        "ls-files",
        "remote",
        "describe",
        "grep",
        "blame",
        "shortlog",
    }
)
UNSAFE_GIT_FLAGS: tuple[str, ...] = (
    "-d",
    "--delete",
    "-f",
    "--force",
    "-m",
    "set-url",
    "add",
    "rm",
    "remove",
)
WRAPPER_RE = re.compile(
    r"^(?:powershell(?:\.exe)?|pwsh(?:\.exe)?|cmd(?:\.exe)?|bash|sh)\s+"
    r"(?:-[a-z]+\s+)*(?:/c|-c|-lc|-command)\s+(.+)$",
    re.IGNORECASE | re.DOTALL,
)
