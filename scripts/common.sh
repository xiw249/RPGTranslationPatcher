# Shared by the root .command entry points. Bash 3.2 compatible.
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
if ! locale charmap 2>/dev/null | grep -Eqi 'UTF-?8'; then
  if [[ "$(uname -s)" == Darwin ]]; then export LC_ALL=en_US.UTF-8; else export LC_ALL=C.UTF-8; fi
fi
MAIN_CLASS=com.rpgtranslationpatcher.ui.Main
PACKAGE=com.rpgtranslationpatcher.ui
PYTHON_ROOT="$PWD/src/python"

compile_java() {
  local output="$1" dir file
  local -a sources
  sources=()
  shift
  for dir in "$@"; do
    [[ -d "$dir" ]] || { echo "Source directory missing: $dir" >&2; return 1; }
    while IFS= read -r -d '' file; do
      sources+=("$file")
    done < <(find "$dir" -type f -name '*.java' ! -name '._*' -print0)
  done
  mkdir -p "$output"
  javac -encoding UTF-8 --release 17 -d "$output" "${sources[@]}"
}

prepare_app_input() {
  local work="$1" file relative
  compile_java "$work/classes" src/java
  mkdir -p "$work/input/python"
  jar --create --file "$work/input/RPGTranslationPatcher.jar" --main-class "$MAIN_CLASS" -C "$work/classes" .
  while IFS= read -r -d '' file; do
    relative="${file#"$PYTHON_ROOT"/}"
    mkdir -p "$work/input/python/$(dirname -- "$relative")"
    cp "$file" "$work/input/python/$relative"
  done < <(find "$PYTHON_ROOT" -type f -name '*.py' ! -name '._*' ! -name '.translate_safe_v3_*.py' -print0)
  cp LICENSE "$work/input/LICENSE"
  test -f "$work/input/python/mv_mz/translate_safe_v3.py"
  test -f "$work/input/python/rgss/rgss_patch.py"
}
