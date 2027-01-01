"""Universal hook I/O adapter for Antigravity, Claude Code, Codex, Gemini CLI, Cursor, and generic clients."""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import sys
from typing import Any

SUPPORTED_CLIENTS = ("auto", "antigravity", "claude", "codex", "gemini", "cursor", "generic")

SHELL_TOOLS = frozenset(
    {
        "run_command",
        "bash",
        "run_shell_command",
        "shell",
        "execute_command",
        "command",
        "beforeshellexecution",
    }
)

WRITE_TOOLS = frozenset(
    {
        "write_file",
        "edit_file",
        "write",
        "edit",
        "multiedit",
        "replace",
        "apply_patch",
        "str_replace_editor",
        "afterfileedit",
    }
)


@dataclass(frozen=True)
class NormalizedEvent:
    client: str
    tool_name: str
    command: str
    file_path: str
    content: str
    cwd: str | None
    continuation_active: bool
    termination_reason: str
    is_subagent: bool = False
    fully_idle: bool = True
    stop_status: str = "completed"
    last_message: str = ""
    tool_error: str = ""


def detect_client(payload: dict[str, Any], requested: str) -> str:
    if requested != "auto":
        return requested
    if "toolCall" in payload or "continuationActive" in payload or "workspacePaths" in payload:
        return "antigravity"
    if "loop_count" in payload or (
        "conversation_id" in payload and ("command" in payload or "file_path" in payload)
    ):
        return "cursor"
    if "hook_event_name" in payload and str(payload.get("hook_event_name", "")).startswith(
        ("Before", "After")
    ):
        return "gemini"
    if "tool_name" in payload or "stop_hook_active" in payload:
        return "claude"
    if "command" in payload or "file_path" in payload:
        return "cursor"
    return "generic"


def _collect_content(args: dict[str, Any]) -> str:
    parts = [
        str(args.get("Content") or ""),
        str(args.get("Replacement") or ""),
        str(args.get("content") or ""),
        str(args.get("new_string") or ""),
        str(args.get("patch") or ""),
        str(args.get("input") or ""),
    ]
    for edit in args.get("Edits") or args.get("edits") or []:
        if isinstance(edit, dict):
            parts.append(str(edit.get("Replacement") or edit.get("new_string") or ""))
    return "\n".join(p for p in parts if p)


def _extract_tool_error(payload: dict[str, Any]) -> str:
    if payload.get("error"):
        return str(payload["error"])
    resp = payload.get("tool_response") or payload.get("toolResponse")
    if isinstance(resp, dict) and (resp.get("is_error") or resp.get("error")):
        return str(resp.get("error") or "tool_error")
    return ""


def normalize_payload(payload: dict[str, Any], requested_client: str) -> NormalizedEvent:
    client = detect_client(payload, requested_client)
    loop_count = int(payload.get("loop_count", 0) or 0)
    is_subagent = bool(
        payload.get("agent_id")
        or payload.get("agent_type")
        or payload.get("isSubagent")
        or payload.get("parentConversationId")
        or os.environ.get("CLAUDE_AGENT_NAME")
    )
    fully_idle = payload.get("fullyIdle") is not False
    stop_status = str(payload.get("status", "completed") or "completed")
    last_msg = str(payload.get("last_assistant_message") or payload.get("lastAssistantMessage") or "")
    tool_err = _extract_tool_error(payload)

    if client == "antigravity":
        tc = payload.get("toolCall") or {}
        tool_name = str(tc.get("name", ""))
        args = dict(tc.get("args") or {})
        cwd = payload.get("cwd") or (payload.get("workspacePaths") or [None])[0]
        continuation = bool(payload.get("continuationActive", False)) or loop_count > 0
        term_reason = str(payload.get("terminationReason", "NO_TOOL_CALL"))
    else:
        tool_name = str(
            payload.get("tool_name")
            or payload.get("toolName")
            or payload.get("hook_event_name")
            or ("beforeShellExecution" if "command" in payload else "")
            or ("afterFileEdit" if "file_path" in payload else "")
        )
        raw_input = payload.get("tool_input") or payload.get("toolInput")
        args = dict(raw_input) if isinstance(raw_input, dict) else dict(payload)
        cwd = payload.get("cwd") or (payload.get("workspace_roots") or [None])[0]
        continuation = (
            bool(payload.get("stop_hook_active") or payload.get("continuationActive"))
            or loop_count > 0
        )
        term_reason = str(payload.get("terminationReason", "NO_TOOL_CALL"))

    command = str(
        args.get("CommandLine")
        or args.get("command")
        or args.get("cmd")
        or payload.get("command")
        or ""
    )
    file_path = str(
        args.get("Path")
        or args.get("file_path")
        or args.get("path")
        or payload.get("file_path")
        or ""
    )
    content = _collect_content(args)

    return NormalizedEvent(
        client=client,
        tool_name=tool_name,
        command=command,
        file_path=file_path,
        content=content,
        cwd=str(cwd) if cwd else None,
        continuation_active=continuation,
        termination_reason=term_reason,
        is_subagent=is_subagent,
        fully_idle=fully_idle,
        stop_status=stop_status,
        last_message=last_msg,
        tool_error=tool_err,
    )


def read_stdin_payload() -> dict[str, Any]:
    raw = sys.stdin.read().strip()
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def format_pre_tool_response(decision: str, reason: str, client: str) -> tuple[dict[str, Any], int, str]:
    """Return (stdout_json, exit_code, stderr_message)."""
    if client == "antigravity":
        if decision == "allow":
            return {"decision": "allow"}, 0, ""
        return {"decision": decision, "reason": reason}, 0, ""

    if client == "claude":
        if decision == "allow":
            return {}, 0, ""
        return (
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": decision,
                    "permissionDecisionReason": reason,
                }
            },
            0,
            "",
        )

    if client == "gemini":
        if decision == "allow":
            return {"decision": "allow"}, 0, ""
        gem_decision = "deny" if decision == "deny" else "ask"
        return {"decision": gem_decision, "reason": reason, "systemMessage": reason}, 0, ""

    if client == "cursor":
        if decision == "allow":
            return {"permission": "allow"}, 0, ""
        code = 2 if decision == "deny" else 0
        return (
            {"permission": decision, "user_message": reason, "agent_message": reason},
            code,
            reason if code else "",
        )

    if client == "codex":
        if decision == "allow":
            return {}, 0, ""
        hook_out = {
            "decision": decision,
            "reason": reason,
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": decision,
                "permissionDecisionReason": reason,
            },
        }
        if decision == "deny":
            return hook_out, 2, reason
        return hook_out, 0, ""

    # generic / CLI fallback
    if decision == "allow":
        return {"decision": "allow"}, 0, ""
    code = 2 if decision == "deny" else 3
    return {"decision": decision, "reason": reason}, code, reason


def format_post_edit_response(warnings: list[str], client: str) -> tuple[dict[str, Any], int, str]:
    if not warnings:
        return {}, 0, ""
    note = "Post-edit check warnings:\n" + "\n".join(f"- {w}" for w in warnings)
    if client == "antigravity":
        return {"overwriteResult": f"Edit applied with warnings:\n{note}"}, 0, ""
    if client == "claude" or client == "codex":
        return (
            {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": note}},
            0,
            "",
        )
    if client == "gemini":
        return {"systemMessage": note}, 0, ""
    return {"warnings": warnings, "message": note}, 0, note


def format_session_start_response(summary: str, client: str) -> dict[str, Any]:
    if client == "antigravity":
        return {"injectSteps": [{"systemMessage": {"systemMessage": summary}}]}
    if client == "claude" or client == "codex":
        return {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": summary}}
    if client == "gemini":
        return {"systemMessage": summary}
    return {"context": summary}


def format_stop_response(should_continue: bool, reason: str, client: str) -> tuple[dict[str, Any], int, str]:
    if not should_continue:
        return {}, 0, ""
    if client == "antigravity":
        return {"decision": "continue", "reason": reason}, 0, ""
    if client == "claude":
        return {"decision": "block", "reason": reason}, 0, ""
    if client == "cursor":
        return {"followup_message": reason}, 0, ""
    if client == "codex":
        return {"decision": "block", "reason": reason}, 2, reason
    return {"decision": "continue", "reason": reason}, 0, reason


def resolve_repo_hint(cwd: str | None) -> Path | None:
    return Path(cwd) if cwd else None
