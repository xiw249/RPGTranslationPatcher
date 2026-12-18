#!/bin/bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
source scripts/common.sh
WORK="$(mktemp -d "${TMPDIR:-/tmp}/rpg-check.XXXXXXXX")"
trap 'rm -rf -- "$WORK"' EXIT
"${RPG_PYTHON:-python3}" -B -m unittest discover -s tests/python -v
compile_java "$WORK/classes" src/java tests/java
for suite in TestWorkflow TestLegacyBridge TestLegacyUI; do
  java -Djava.awt.headless=true -cp "$WORK/classes" "$PACKAGE.$suite" "$PYTHON_ROOT"
done
