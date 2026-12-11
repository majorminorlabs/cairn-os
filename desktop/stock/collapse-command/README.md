# /collapse — fold or unfold the model's thinking

What it does
Adds a `/collapse` slash command to the chat. With no argument it flips the model's thinking between
folded (under a "▸ Thinking" line) and fully visible; `/collapse on|off|hidden` sets a mode directly
and `/collapse status` reports the current one. It writes the same `display.sections.thinking`
setting the built-in `/verbose details thinking <mode>` uses, so the two always agree.

Asked for
"a slash command like '/collapse' could turn this on and off. some people will want all thinking
visible. this should all be /stock".

Hardware
None. Works on any Hermes OS machine.

What gets installed
- ~/.hermes/plugins/thinking-collapse/ — the plugin: `plugin.yaml` (manifest) and `__init__.py`, which
  registers the `collapse` command with `ctx.register_command(...)`.
- The plugin is enabled by adding "thinking-collapse" to `plugins.enabled` in ~/.hermes/config.yaml.
  That list is program state, so setup.sh writes it with the user's own `hermes plugins enable`, not
  by copying the file.

Why a plugin
Hermes' own slash commands come from a fixed built-in registry, so the supported way to add a new one
is a plugin. The handler runs in the gateway and edits the config through `hermes_cli`
(`load_config`, `write_config_key`), so it changes config.yaml in place and never restarts anything.
Enabling a plugin reloads the running gateway immediately — the command is live without a restart.

Commands
- /collapse           toggle folded ↔ all visible
- /collapse on        fold it under a ▸ Thinking line
- /collapse off       all thinking visible, always open
- /collapse hidden    no thinking at all
- /collapse status    show the current mode

How to check it works
  hermes plugins list --plain --no-bundled      shows thinking-collapse as enabled
  /collapse status                              in the chat: reports the current mode
  /collapse                                     flips it, and display.sections.thinking in
                                                ~/.hermes/config.yaml changes to match

Notes for whoever builds the installer
- setup.sh installs the two plugin files, then enables the plugin with the user's own
  `hermes plugins enable` (skipped when already enabled). It is safe to run twice.
- The `hermes` command is not on the login PATH: setup.sh globs
  ~/.hermes/installs/*/environments/*/venv/bin/hermes and falls back to /opt/hermes/env/bin/hermes.
- Pairs with the `thinking-collapsed` recipe: that one makes "folded" the default mode on a fresh
  install, this one adds the `/collapse` toggle command. Both are the thinking-display feature.

Built into the installer: the setting lives in desktop/operator/config.yaml (Hermes's plugin
command cannot run inside the image build), so this recipe has no setup.sh there.
