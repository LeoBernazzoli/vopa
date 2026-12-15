#!/bin/bash
# Start VOPA on this computer without Docker. Double-click this file in Finder:
# it opens in Terminal, starts every service and opens the app in the browser.
# Close the window or press Ctrl+C to stop VOPA. Options of vopa-local, such as
# --port, can be added when it is run from a terminal.
cd "$(dirname "$0")/../.." || exit 1
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"

if ! command -v uv >/dev/null 2>&1; then
  echo "VOPA needs uv: install it with 'brew install uv' (see https://docs.astral.sh/uv/)."
  read -r -p "Press Return to close."
  exit 1
fi

uv run --extra local vopa-local "$@"
status=$?
if [ "$status" -ne 0 ]; then
  read -r -p "VOPA stopped with an error (see above). Press Return to close."
fi
exit "$status"
