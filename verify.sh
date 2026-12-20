#!/usr/bin/env bash
# Downstream (public cut): one command that says whether it works. No API calls, no keys.
set -u
cd "$(dirname "$0")"
log="$(mktemp)"
trap 'rm -f "$log"' EXIT
fail=0
step() {
  local name="$1"; shift
  if "$@" >"$log" 2>&1; then
    echo "ok    $name"
  else
    echo "FAIL  $name"
    tail -n 15 "$log" | sed 's/^/      /'
    fail=1
  fi
}

step "tests: simulator, rules, crews, model runs, no leaks, reward bounds" uv run pytest -q
step "brief builds from the rules"                                         uv run python -m water.brief
diagram_current() {
  local tmp; tmp="$(mktemp -d)"
  python docs/diagrams/architecture.py docs/diagrams/architecture.json "$tmp" >/dev/null &&
    cmp -s "$tmp/architecture.svg" docs/media/architecture.svg &&
    cmp -s "$tmp/architecture-dark.svg" docs/media/architecture-dark.svg
  local rc=$?; rm -rf "$tmp"; return $rc
}
step "architecture diagram is current"                                     diagram_current

if [ "$fail" -eq 0 ]; then echo PASS; else echo FAIL; fi
exit "$fail"
