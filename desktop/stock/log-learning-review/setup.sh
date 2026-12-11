#!/bin/sh
# Installs the weekly log review: the digest script, the manual command, and
# the cron job "Weekly log review" (Mondays 09:00, report into the Hermes inbox).
# Safe to run twice.
set -eu

USER_NAME=hermes-seat
HOME_DIR=/home/$USER_NAME
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
src="$here/files/home/$USER_NAME"

install -d -m 0755 "$HOME_DIR/.hermes/scripts" "$HOME_DIR/.local/bin" \
    "$HOME_DIR/.hermes/skills/hermes-os-log-review"

install -m 0755 "$src/.hermes/scripts/hermes-learning-review.py" \
    "$HOME_DIR/.hermes/scripts/hermes-learning-review.py"
install -m 0644 "$src/.hermes/scripts/weekly-log-review.prompt.txt" \
    "$HOME_DIR/.hermes/scripts/weekly-log-review.prompt.txt"
install -m 0755 "$src/.local/bin/hermes-learning-review" \
    "$HOME_DIR/.local/bin/hermes-learning-review"
install -m 0644 "$src/.hermes/skills/hermes-os-log-review/SKILL.md" \
    "$HOME_DIR/.hermes/skills/hermes-os-log-review/SKILL.md"
chown -R "$USER_NAME:$USER_NAME" \
    "$HOME_DIR/.hermes/scripts/hermes-learning-review.py" \
    "$HOME_DIR/.hermes/scripts/weekly-log-review.prompt.txt" \
    "$HOME_DIR/.local/bin/hermes-learning-review" \
    "$HOME_DIR/.hermes/skills/hermes-os-log-review"

# The cron job is Hermes' own state, so it is created through the installed
# hermes command, as the user, and only once.
hermes_bin=$(ls -1 "$HOME_DIR"/.hermes/installs/*/environments/*/venv/bin/hermes 2>/dev/null | head -1 || true)
[ -n "$hermes_bin" ] || { [ -x /opt/hermes/env/bin/hermes ] && hermes_bin=/opt/hermes/env/bin/hermes; } || true
if [ -z "$hermes_bin" ]; then
    echo "weekly-log-review: hermes not found; files installed, cron job skipped"
    exit 0
fi

if su - "$USER_NAME" -c "HOME=$HOME_DIR '$hermes_bin' cron list" 2>/dev/null | grep -q "Weekly log review"; then
    echo "weekly-log-review: job already present"
    exit 0
fi

hook=$(mktemp)
cat > "$hook" <<'HOOK'
#!/bin/sh
set -eu
prompt=$(cat "$HOME/.hermes/scripts/weekly-log-review.prompt.txt")
exec "$HERMES_BIN" cron create "every monday 9am" "$prompt" \
    --name "Weekly log review" \
    --deliver inbox \
    --continuity \
    --script hermes-learning-review.py
HOOK
chmod 0755 "$hook"
chown "$USER_NAME:$USER_NAME" "$hook" || true

su - "$USER_NAME" -c "HOME=$HOME_DIR HERMES_BIN='$hermes_bin' sh '$hook'"
rm -f "$hook"

echo "weekly-log-review: installed"
