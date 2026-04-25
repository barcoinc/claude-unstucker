#!/usr/bin/env bash
# claude-unstucker installer
# - Copies hook and agent into ~/.claude/
# - Merges PostToolUse hook into ~/.claude/settings.json (idempotent)
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CLAUDE_DIR="$HOME/.claude"

if ! command -v python3 >/dev/null 2>&1; then
  echo "Error: python3 is required but not found." >&2
  exit 1
fi

mkdir -p "$CLAUDE_DIR/hooks" "$CLAUDE_DIR/agents" "$CLAUDE_DIR/state"

# If run via `curl | bash`, SCRIPT_DIR won't contain the files.
# In that case, download them from the raw GitHub URL set in $UNSTUCKER_RAW_URL.
HOOK_SRC="$SCRIPT_DIR/hooks/stuck-detector.py"
AGENT_SRC="$SCRIPT_DIR/agents/rethinker.md"

if [[ ! -f "$HOOK_SRC" || ! -f "$AGENT_SRC" ]]; then
  RAW="${UNSTUCKER_RAW_URL:-https://raw.githubusercontent.com/barcoinc/claude-unstucker/main}"
  echo "Fetching files from $RAW ..."
  curl -fsSL "$RAW/hooks/stuck-detector.py" -o "$CLAUDE_DIR/hooks/stuck-detector.py"
  curl -fsSL "$RAW/agents/rethinker.md"     -o "$CLAUDE_DIR/agents/rethinker.md"
else
  cp "$HOOK_SRC"  "$CLAUDE_DIR/hooks/stuck-detector.py"
  cp "$AGENT_SRC" "$CLAUDE_DIR/agents/rethinker.md"
fi

chmod +x "$CLAUDE_DIR/hooks/stuck-detector.py"

# Merge hook into settings.json (idempotent).
python3 - <<'PY'
import json, pathlib, sys
p = pathlib.Path.home() / ".claude" / "settings.json"
s = json.loads(p.read_text()) if p.exists() and p.read_text().strip() else {}
cmd = "python3 ~/.claude/hooks/stuck-detector.py"
hooks = s.setdefault("hooks", {}).setdefault("PostToolUse", [])
for group in hooks:
    for h in group.get("hooks", []):
        if h.get("command") == cmd:
            print("settings.json: already installed")
            sys.exit(0)
hooks.append({
    "matcher": "",
    "hooks": [{"type": "command", "command": cmd, "timeout": 5}],
})
p.parent.mkdir(parents=True, exist_ok=True)
p.write_text(json.dumps(s, indent=2) + "\n")
print("settings.json: hook added")
PY

echo ""
echo "✅ claude-unstucker installed."
echo "   Restart Claude Code (or /clear) to load the rethinker subagent."
