#!/bin/sh
# Creates .venv and installs everything the parser needs.
set -e
cd "$(dirname "$0")"

PYTHON="${PYTHON:-python3}"
if ! "$PYTHON" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
    echo "Python 3.11 or newer is needed."
    echo "If it is installed under another name, run: PYTHON=python3.12 ./install.sh"
    exit 1
fi

"$PYTHON" -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m playwright install chromium
[ -f .env ] || cp .env.example .env

echo
echo "Done. Start the parser with ./run.sh"
if [ "$(uname)" = "Linux" ]; then
    echo "If Chromium does not start, install its system libraries:"
    echo "  sudo .venv/bin/python -m playwright install-deps chromium"
fi
