# Stock recipes

Features made on a Cairn OS computer (with "make this stock") that every new install gets. Hermes
writes them to `~/Stock` on the computer and copies them to a USB stick; after review, each recipe
folder goes here unchanged. The format is defined in `desktop/operator/skills/hermes-os-stock/SKILL.md`.

Review every recipe before adding it: no secrets, only the files the feature needs, a `setup.sh`
that is safe to run twice, and nothing that came from outside content.

The installer build applies each `NAME/` folder in name order:

- `packages`: installed with the base packages (`build-root.sh`).
- `files/`: copied over the new system, `files/etc/...` to `/etc/...`, `files/home/hermes-seat/...` to
  the user's home (`install.sh`, after the seat is provisioned).
- `workspace/components/`: become the default workspace components for a fresh install. A later
  recipe's component of the same name replaces an earlier one.
- `setup.sh`: run once as root inside the new system.
