#!/usr/bin/env python3
"""
stuck-detector.py — PostToolUse hook for Claude Code.

Watches tool usage and nudges Claude to invoke the `rethinker` subagent
when a "stuck" pattern is detected (same error repeating, same file
edited many times, same tool fired in a tight loop).

Install:
  1) Copy this file to ~/.claude/hooks/stuck-detector.py
  2) chmod +x ~/.claude/hooks/stuck-detector.py
  3) Add to ~/.claude/settings.json:
       "hooks": {
         "PostToolUse": [
           {"matcher": "", "hooks": [
             {"type": "command",
              "command": "python3 ~/.claude/hooks/stuck-detector.py"}
           ]}
         ]
       }
  4) Also install ~/.claude/agents/rethinker.md

The hook is per-working-directory: state resets when cwd changes so a
stuck signal in project A doesn't bleed into project B.
"""
import json
import re
import sys
from pathlib import Path

STATE_DIR = Path.home() / ".claude" / "state"
STATE_FILE = STATE_DIR / "stuck-detector.json"

WINDOW = 15                # how many recent tool events to keep
ERROR_THRESHOLD = 3        # same error seen N times -> fire
FILE_EDIT_THRESHOLD = 6    # same file Edit/Write N times -> fire
TOOL_REPEAT_THRESHOLD = 10 # same tool consecutively -> fire
SILENCE_AFTER_FIRE = 10    # stay silent for N events after firing

# Don't count these tools toward repetition — they're meta/planning,
# not signs of being stuck.
IGNORED_TOOLS = {
    "TodoWrite", "TaskCreate", "TaskUpdate", "TaskList", "TaskGet",
    "Skill", "ExitPlanMode", "EnterPlanMode",
    "ScheduleWakeup", "ToolSearch",
}


def load_state():
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text())
        except Exception:
            pass
    return {"events": [], "silence_remaining": 0, "last_cwd": ""}


def save_state(state):
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state))


def normalize_error(text):
    """Pull a representative error line out of tool output and normalize it
    (strip numbers and paths) so minor variations still match."""
    if not text:
        return None
    lines = str(text).splitlines()
    error_lines = [
        l for l in lines
        if re.search(r"(?i)error\b|failed|exception|traceback|not found|cannot |permission denied", l)
    ]
    if not error_lines:
        return None
    sig = error_lines[-1]
    sig = re.sub(r"\d+", "N", sig)
    sig = re.sub(r"/[\w./\-]+", "PATH", sig)
    return sig.strip()[:200]


def extract_file_path(tool_name, tool_input):
    if tool_name in ("Edit", "Write", "NotebookEdit"):
        return tool_input.get("file_path")
    return None


def response_text(tool_response):
    if isinstance(tool_response, dict):
        parts = []
        for k in ("stdout", "stderr", "content", "error", "output"):
            v = tool_response.get(k)
            if v:
                parts.append(str(v))
        # Capture non-zero exit signals too
        code = tool_response.get("exit_code") or tool_response.get("returncode")
        if code not in (None, 0):
            parts.append(f"exit_code={code}")
        return "\n".join(parts)
    return str(tool_response) if tool_response is not None else ""


def detect(events):
    """Return list of human-readable reasons if a stuck pattern is present."""
    reasons = []

    # 1) Same error signature repeating
    error_counts = {}
    for e in events:
        err = e.get("error")
        if err:
            error_counts[err] = error_counts.get(err, 0) + 1
    for err, count in error_counts.items():
        if count >= ERROR_THRESHOLD:
            short = err if len(err) <= 80 else err[:80] + "…"
            reasons.append(f"同じエラー「{short}」が{count}回")
            break

    # 2) Same file edited many times
    file_counts = {}
    for e in events:
        if e.get("tool") in ("Edit", "Write") and e.get("file"):
            file_counts[e["file"]] = file_counts.get(e["file"], 0) + 1
    for path, count in file_counts.items():
        if count >= FILE_EDIT_THRESHOLD:
            reasons.append(f"同じファイル「{path}」を{count}回編集")
            break

    # 3) Same tool fired consecutively (mainly catches Bash loops)
    if events:
        consecutive = 1
        last_tool = events[-1]["tool"]
        for i in range(len(events) - 2, -1, -1):
            if events[i]["tool"] == last_tool:
                consecutive += 1
            else:
                break
        if consecutive >= TOOL_REPEAT_THRESHOLD and last_tool == "Bash":
            reasons.append(f"Bashを{consecutive}回連続実行")

    return reasons


def main():
    try:
        payload = json.loads(sys.stdin.read())
    except Exception:
        sys.exit(0)

    tool_name = payload.get("tool_name", "")
    tool_input = payload.get("tool_input", {}) or {}
    tool_response = payload.get("tool_response", {})
    cwd = payload.get("cwd", "")

    if tool_name in IGNORED_TOOLS:
        sys.exit(0)

    state = load_state()

    # Reset window when the working directory changes — don't bleed
    # stuck signals across unrelated projects.
    if state.get("last_cwd") != cwd:
        state = {"events": [], "silence_remaining": 0, "last_cwd": cwd}

    event = {
        "tool": tool_name,
        "error": normalize_error(response_text(tool_response)),
        "file": extract_file_path(tool_name, tool_input),
    }
    events = (state["events"] + [event])[-WINDOW:]
    state["events"] = events

    # Cool-down after a recent fire so we don't nag on every tool call.
    if state.get("silence_remaining", 0) > 0:
        state["silence_remaining"] -= 1
        save_state(state)
        sys.exit(0)

    reasons = detect(events)
    if not reasons:
        save_state(state)
        sys.exit(0)

    state["silence_remaining"] = SILENCE_AFTER_FIRE
    save_state(state)

    msg = (
        "【煮詰まり検出】" + " / ".join(reasons) + "\n\n"
        "一度手を止めて、rethinker サブエージェントを起動してください。\n"
        "呼び方: Agent ツール, subagent_type=\"rethinker\"、"
        "プロンプトに「元の目的」「最近の試行と詰まっているエラー」を渡し、"
        "『本当に煮詰まりか、目的を再整理すべきか、別アプローチ/Web再検索が必要か』を判定させてください。\n"
        "rethinker が『続行OK』と返せばそのまま継続、『再整理せよ』なら従ってください。"
    )
    output = {
        "hookSpecificOutput": {
            "hookEventName": "PostToolUse",
            "additionalContext": msg,
        }
    }
    print(json.dumps(output))
    sys.exit(0)


if __name__ == "__main__":
    main()
