# Thinking, folded

What it does
The chat shows the model's thinking as it works, folded under a "▸ Thinking" line — it opens while
the model is thinking and folds away when the reply is ready, so the reasoning is there to read but
does not push the answer off the screen. Two things have to be true for this, and a fresh install
has neither: the local chat must be showing reasoning at all, and the thinking section must be
pinned to "collapsed". Without the first, no thinking appears (just tool calls); without the second,
every thought streams by expanded.

Asked for
"i dont see the thinking at all in the collapsed section. just seems to show tool calls. is there a
way for the thinking to happen here too but collapsed?" and then "also a slash command like
'/collapse' could turn this on and off. some people will want all thinking visible. this should all
be /stock".

Hardware
None. Works on any Hermes OS machine — the chat is the Ink TUI.

What gets installed
Two settings in ~/.hermes/config.yaml, merged in by setup.sh (nothing else in the file is touched):
- display.platforms.cli.show_reasoning: true — local chats stream the model's reasoning again. This
  is the local "cli" overlay the TUI reads; a past `/reasoning hide` leaves it false, which is why
  the thinking section was empty even though it was already collapsed.
- display.sections.thinking: collapsed — the thinking sits under a foldable "▸ Thinking" line.

Turning it on and off (built into Hermes — no new command needed)
Hermes already has the toggle; the section mode is the switch:
- /verbose details thinking collapsed   — fold the thinking under the chevron (this recipe's default)
- /verbose details thinking expanded    — all thinking visible inline, always open
- /verbose details thinking hidden      — no thinking at all
- /reasoning show   /   /reasoning hide — show/hide the reasoning itself (these also flip the section)
In the TUI, Ctrl+X expands and Ctrl+C collapses the open detail sections.

How to check it works
  grep -A2 '^  sections' ~/.hermes/config.yaml      shows   thinking: collapsed
  grep -A3 '^  platforms' ~/.hermes/config.yaml     shows   cli: / show_reasoning: true
Ask the chat a question: the reply is preceded by a "▸ Thinking" line that opens while the model
thinks and folds when it is done. (A chat that was already open picks it up from its next message.)

Notes for whoever builds the installer
- setup.sh merges the two keys with the user's own `hermes config set`, so it edits the live
  config.yaml in place — comments and every other setting are kept — and it is safe to run twice.
- The `hermes` command is not on the login PATH: setup.sh globs
  ~/.hermes/installs/*/environments/*/venv/bin/hermes and falls back to /opt/hermes/env/bin/hermes.
- The settings live in a shared file (config.yaml), so the recipe merges rather than copies it; there
  is no files/ tree to install.
- The chat applies a change to its section/reasoning display when a turn starts, so an already-open
  chat shows the folded thinking from its next message, not the turn in flight.

Built into the installer: the setting lives in desktop/operator/config.yaml (Hermes's plugin
command cannot run inside the image build), so this recipe has no setup.sh there.
