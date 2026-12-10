#!/usr/bin/env bash
# Every command on made-up data: no network, no model, no tablet. It writes only in a new temporary folder.
set -euo pipefail
cd "$(dirname "$0")"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
printf 'model_command = ["python3", "fake_model.py"]\n' > "$work/demo.toml"
run() { echo "\$ term_lessons.py $*"; python3 ../src/term_lessons.py --config "$work/demo.toml" --folder "$work" "$@"; echo; }
run learn page.html
run show
run sheet demo-1 --no-pdf
run feed
