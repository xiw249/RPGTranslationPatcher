#!/bin/bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
if [[ "$(uname -s)" != Darwin ]]; then echo 'This script must run on macOS.' >&2; exit 1; fi
source scripts/common.sh
for tool in javac jar jpackage; do
  if ! command -v "$tool" >/dev/null; then echo "Missing JDK tool: $tool (JDK 17+ required)." >&2; exit 1; fi
done
mkdir -p "$PWD/dist"
if [[ -e "$PWD/dist/RPGTranslationPatcher.app" ]]; then
  echo 'dist/RPGTranslationPatcher.app already exists. Move or rename it before rebuilding.' >&2; exit 1
fi
WORK="$(mktemp -d "${TMPDIR:-/tmp}/rpgpatcher.XXXXXXXX")"
trap 'rm -rf -- "$WORK"' EXIT
prepare_app_input "$WORK"
jpackage --type app-image --name RPGTranslationPatcher --app-version 1.0.7 --input "$WORK/input" --main-jar RPGTranslationPatcher.jar --main-class "$MAIN_CLASS" --dest "$PWD/dist" --add-modules java.desktop,jdk.localedata --mac-package-identifier com.rpgtranslationpatcher.desktop
test -f "$PWD/dist/RPGTranslationPatcher.app/Contents/app/python/rgss/rgss_patch.py"
test -f "$PWD/dist/RPGTranslationPatcher.app/Contents/app/python/mv_mz/translate_safe_v3.py"
printf '\nBuilt: %s\n' "$PWD/dist/RPGTranslationPatcher.app"
open "$PWD/dist"
