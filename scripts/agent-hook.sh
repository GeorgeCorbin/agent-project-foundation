#!/usr/bin/env bash
set -euo pipefail

# Universal hook wrapper for any agent (Devin, OpenCode, Cline, Kiro, custom/future agents).
# Usage:
#   scripts/agent-hook.sh pre-command "<shell command>"
#   scripts/agent-hook.sh pre-write <path> [--content-file <file>]
#   scripts/agent-hook.sh post-edit <path>
#   scripts/agent-hook.sh session-start
#   scripts/agent-hook.sh stop

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
exec python3 "$REPO_ROOT/tools/hooks/cli.py" --repo "$REPO_ROOT" "$@"
