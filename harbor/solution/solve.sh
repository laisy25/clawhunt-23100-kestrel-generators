#!/bin/bash
# Apply the reference solution inside the task container (workspace at /app).
set -euo pipefail

APP_DIR="${APP_DIR:-/app}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

cp "$HERE"/kestrel/*.py "$APP_DIR/kestrel/"
cp "$HERE/tests/test_generators.py" "$APP_DIR/tests/test_generators.py"

cd "$APP_DIR"
python -m pytest -q
python -m ruff check kestrel tests
