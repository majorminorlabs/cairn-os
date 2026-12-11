# Dock: keep only the apps you want

What it does
The dock holds the apps the user chooses, not every app the machine has. Right-click a tile to
remove it from the dock, or to close the app; a small dot under a tile shows it is running.
Apps that are open but not kept appear on the right of the dock, past a divider, exactly like macOS:
right-click one of those to keep it in the dock or to close it. Left-click opens an app, or brings
its window to the front if it is already open.

Asked for
"i should be able ot select which apps go on my dock. it doesnt need all apps. right click the dock
apps to rmeove them. open apps show on dock like a mac. right click to add to dock or close. open
apps that arent added to the dock are on the right side of the dock. this should be a /stock
feature".

Hardware
None. The dock is a workspace component; the store it needs is part of the desktop.

What the recipe holds
- workspace/ — the workspace project as it stands, with the dock component
  (components/dock/index.html and component.json). A workspace change carries the whole workspace,
  because the components work together; the installer seeds it.
- setup.sh — adds the one thing the desktop needs: a small persistent store per component
  (hermes.store.get/set in the bridge, storeGet/storeSet in the host), which is what remembers which
  apps the user keeps. It edits /opt/hermes-desktop/components.py and bridge.js in place, so newer
  installer versions of those files are not overwritten, and it is safe to run twice. Optional
  argument: the desktop directory, for testing (`setup.sh /tmp/copy-of-desktop`).

The kept list lives in ~/.local/state/hermes-workspace/dock.json, written by the dock through that
store. With no file yet, the dock starts with Terminal, Files and Browser.

How to check it works
  cat ~/.local/state/hermes-workspace/dock.json      the apps the user keeps
  /opt/hermes-desktop/client.py components pause && /opt/hermes-desktop/client.py components resume
                                                     reload the dock after a change
Then push the pointer to the bottom middle of the screen: the dock comes out. Right-click a tile
("Remove from Dock", or "Close"), and right-click a running app on the right ("Keep in Dock").

Notes for whoever builds the installer
- COMPONENTS.md in this build documents `hermes.store` and lists the History app in the apps it can
  open; port those two lines if the installer's copy differs.
- The dock component draws its own menu instead of asking the desktop for a native popup: a native
  menu opened by a right-click on a bottom-edge component window dismisses itself instead of
  activating an item (measured on this build). Do not "simplify" it back to hermes.showMenu.
- The menu needs the component window to grow before it is drawn: the dock asks for a taller window
  (hermes.overlay) and waits for the layout before measuring, or the menu is clipped.
- The desktop has to restart once after installing, so the bridge and the host pick the store up.

Undo
  git -C "~/My Projects/Workspace" checkout <commit before the dock change>, or undo the workspace
  change; and drop the three store blocks from components.py and bridge.js (or run setup.sh on a
  clean copy of them from a snapshot).
