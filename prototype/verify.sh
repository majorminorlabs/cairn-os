#!/bin/sh
set -eu
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
app() { python3 app.py "$work/app.git" "$@"; }
head_commit() { git --git-dir="$work/app.git" rev-parse HEAD; }
app init
app apply checklist.c
night=$(app run)
case "$night" in 'Night Shift'*) ;; *) exit 1 ;; esac
sed 's/Night Shift/Day Shift/' checklist.c > "$work/day.c"
app apply "$work/day.c"
day=$(app run)
case "$day" in 'Day Shift'*) ;; *) exit 1 ;; esac
before=$(head_commit)
echo 'invalid C' > "$work/invalid.c"
if app apply "$work/invalid.c" > /dev/null 2>&1; then exit 1; fi
test "$(head_commit)" = "$before"
app undo
test "$(app run)" = "$night"
app undo
test "$(app run)" = 'Empty workspace'
echo 'PASS: apply, reopen, reject invalid edit, undo twice'
