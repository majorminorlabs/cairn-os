Hermes learns from this computer's own log

What it does
Every Monday at 9:00 the computer reads its own log — what was asked, what each
request actually changed in the system and in the home folder, which files keep
coming back, what was installed, which interface commits were made, and whether
anything it added to the machine has gone missing. Anything the log shows at
least twice becomes a lasting lesson: Hermes patches its own skills and notes,
and sends a short report saying what it recorded and what it left alone.

Asked for
"yes. this should happen once a week by default. this should also become /stock
once its done" — 2026-12-06.

Hardware
None. Uses the snapshot system already on the machine (snapper, configs root and
home) and the System log at ~/My Projects/System Log.

What gets installed
- ~/.hermes/scripts/hermes-learning-review.py — read-only digest of the last 30
  days. Never changes anything, so it is safe to run by hand.
- ~/.hermes/scripts/weekly-log-review.prompt.txt — the instructions the weekly
  review follows (evidence twice or missing inventory item; at most 3 skill
  patches and 2 memory changes; never touches the machine; never writes secrets).
- ~/.local/bin/hermes-learning-review — prints the digest now.
- ~/.hermes/skills/hermes-os-log-review/SKILL.md — how the review tells a real
  pattern from the log's own bookkeeping, and how it avoids recording a lesson
  twice.
- Cron job "Weekly log review", every Monday 09:00, report delivered into the
  Hermes inbox, each run sees the previous run's report (continuity).

How to check it works
  ~/.local/bin/hermes-learning-review      prints the digest immediately
  hermes cron list                          shows "Weekly log review" + next run
  hermes cron run <job_id>                  runs the review now
Look in ~/.hermes/cron/output/<job_id>/ for the last run's full prompt and report.

Undo
  hermes cron remove <job_id>
  rm ~/.hermes/scripts/hermes-learning-review.py \
     ~/.hermes/scripts/weekly-log-review.prompt.txt ~/.local/bin/hermes-learning-review
