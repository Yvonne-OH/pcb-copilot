#!/usr/bin/env bash
# Local desktop launcher. No public bind, no PID guessing, no duplicate backend.
set -eu
cd "$(dirname "$0")"
umask 077
export PCB_COPILOT_HOME="${PCB_COPILOT_HOME:-$HOME/.pcb-copilot}"
export PATH="$HOME/.local/bin:/opt/homebrew/bin:$PATH"
exec python3 scripts/local_service.py "$@"
