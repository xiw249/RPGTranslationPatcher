#!/bin/bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
source scripts/common.sh
if ! command -v javac >/dev/null || ! command -v java >/dev/null; then echo '需要完整的 JDK 17 或以上版本。'; exit 1; fi
compile_java "$PWD/build/classes" src/java
exec java -cp "$PWD/build/classes" "$MAIN_CLASS" "$PYTHON_ROOT"
