---
name: hermes-os-log-review
description: "Use when the weekly log review runs or the user asks for a log self-review."
version: 1.0.1
author: Nous Research
license: MIT
metadata:
  hermes:
    tags: [system-log, self-review, cron, learning]
    related_skills: [hermes-os]
---

# Weekly System log self-review

## When to Use

When the "Weekly log review" cron job runs (Mondays 09:00), or the user asks what
this machine has learned from its own log.

The job prompt carries the rules: a lesson needs the same evidence twice, at most
3 skill patches and 2 memory changes per run, skills and memory only, never a
secret, never a change to the machine. This skill covers the judgement calls.

## Reading the digest

`~/.hermes/scripts/hermes-learning-review.py` prints the digest; run
`~/.local/bin/hermes-learning-review` to see it by hand. It is read-only.

It filters the noise itself, so what it prints is real: the log's own pages
(`~/My Projects/System Log/`), `~/.local/state/hermes-os/`, everything under
`~/.hermes/`, and snapshots taken by cron runs are all excluded. If the digest
starts counting those as patterns again, fix the filter in the script rather than
compensating in the report.

"Files changed by more than one request" is the strongest signal: the same user
file or setting touched by two genuinely different requests. "Inventory drift" is
the second: something added to this machine has gone missing.

## Do not record the same lesson twice

A review can run twice within minutes (a test run when the job is created, then
the scheduled one). Before writing, search past sessions for the previous run and
check whether it already patched the same skill. Build on that patch or stop.

## Curated entries are usually empty

The digest's "Curated entries" and the log's "What we changed" come only from
`hermes-log add`. Ordinary requests often leave them empty; that is not a pattern,
and past requests must not be backfilled. Write an entry only for a change made
now.

## Output

Plain text, no headers: what was recorded and where, what was left alone and why,
inventory drift, and any repeated manual fix worth making stock with /stock. If
nothing meets the bar, "Nothing solid this week."
