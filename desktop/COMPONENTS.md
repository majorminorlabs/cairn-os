# Cairn OS workspace project

The user's screen is built from this project. You can change it with `apply_workspace_change`.
There is no built-in desktop, taskbar or menu bar: anything like that is a component you write.
Chat is always present and is not a component. Its placement is a setting.

## Files you may edit

- `workspace.json`: settings. Keys: `name` (display name), `theme` (`dark`|`light`), `chat_side`
  (`left`|`right`, where chat sits while apps are open), `chat_width` (25-60, percent of the screen
  width chat takes while apps are open), `chat_idle` (`full`: chat fills the screen when no app is
  open; `side`: chat keeps its side pane so components such as a desktop stay visible), `tip`
  (unused, null), `format` (always 2).
- `components/<name>/component.json` and the component's files (`.html`, `.css`, `.js`, `.json`,
  `.svg`, `.txt`, `.md`; at most 256 KiB each). `<name>` uses lowercase letters, digits and hyphens.

Nothing else is reachable: the boot path, Hermes runtime, model configuration, credentials and
recovery controls are outside this project.

## Component manifest (component.json)

```json
{"title": "Top bar", "placement": "top", "size": 30, "order": 0}
```

- `placement`: `top`, `bottom`, `left` or `right` reserve that screen edge, so chat and app windows
  tile in the remaining area. `background` fills the whole screen behind all windows (a desktop).
  `floating` places a window at `rect`.
- `size`: thickness in pixels for edge placements (8-400).
- `order`: stacking order when several components share an edge; lower is closer to the edge.
- `entry`: the page to load (default `index.html`).
- `keyboard`: `true` if the component needs typed input. Edge components do not take keyboard focus
  by default, so clicking them keeps the user's app focused.
- `appMenus`: `true` if the component shows the focused app's menus (a global menu bar). While such
  a component is running, apps hide their own in-window menu bars so the menus are not shown twice.
  They come back automatically if the component is removed, fails or is paused. Leave it out
  otherwise, or apps lose their menus.
- `rect`: for `floating` only: `{"x": 40, "y": -260, "width": 300, "height": 220}`. Negative x or y
  counts from the right or bottom edge.

The page runs in a sandboxed web view: HTML, CSS and JavaScript work, but there is no network and no
file access. Put everything the component needs in its folder (inline or as sibling files). Fonts:
use `system-ui, sans-serif`. Give `html, body` a background and `margin: 0`; the page fills its
region exactly. The `settings` event gives `theme`, so style dark and light.

## The `hermes` JavaScript API

`window.hermes` exists before your scripts run. Calls return Promises.

Events, via `hermes.on(name, callback)`. The callback also receives the current value immediately.
It returns a function that unsubscribes.

- `"focus"`: `{id, app, name, title, chatFocused}` for the application window the user last
  focused. Hermes chat and components never count as the focused app. `name` is a display name
  such as "Files"; `id` is null when no app is open.
- `"menus"`: `{id, name, available, menus, reason}`: the menu bar the focused app exports. `id`
  is the same window id as the `"focus"` event that it belongs to.
  `menus` is a list of top-level menus `{id, label, items}`. Items are `{id, label, enabled,
  shortcut?, checked?, items?}` or `{separator: true}`. When `available` is false, `reason` says
  why: many apps (Cairn Web, Terminal) export no menu. Say so in the UI rather than inventing menus.
- `"windows"`: open app windows `[{id, app, name, title, focused, minimized}]`.
- `"settings"`: workspace.json values plus `chatVisible`.
- `"status"`: `{battery: {percent, charging} | null, network: {connected, name, type}}`.

Calls:

- `hermes.showAppMenu(label, x, y)`: open the focused app's top-level menu `label` (e.g. "File") as a
  native dropdown at page coordinates (x, y), usually the bottom-left of the clicked button. When
  the user picks an item, it runs in that app. Resolves with the chosen item id or null.
- `hermes.activateMenuItem(windowId, itemId)`: run a menu item in that app's window (for custom
  dropdowns). Item ids are label paths such as `"View › Show Hidden Files"`.
- `hermes.menus(windowId?)`: fetch fresh menus (current enabled and checked states).
- `hermes.showMenu(items, x, y)`: a native popup of your own items
  (`{id, label, enabled?, checked?, items?}` or `{separator: true}`). Resolves with the chosen id.
- `hermes.apps()`: `[{id, name}]` apps and places. `hermes.openApp(id)` opens or focuses terminal,
  files, browser, history. `hermes.openLocation(id)`: projects, home,
  filesystem, wifi.
- `hermes.focusWindow(id)`, `hermes.closeWindow(id)`, `hermes.windows()`, `hermes.focusedApp()`.
- `hermes.chat("show" | "hide" | "toggle")`. Ctrl+Alt+Space always shows chat again.
- `hermes.overlay(pixels)`: temporarily extend an edge component's window by pixels (for a custom
  dropdown drawn in HTML) without moving other windows. `hermes.overlay(0)` restores it.
- `hermes.store.get(key)` / `hermes.store.set(key, value)`: a small persistent store for this
  component alone (one JSON file per component in `~/.local/state/hermes-workspace/`), for what a
  component must remember across restarts — which apps the dock keeps, for example.
- `hermes.undoWorkspaceChange()`, `hermes.settings()`, `hermes.status()`.

Use `addEventListener` and DOM APIs as usual. Do not use `alert`, `prompt`, `fetch` or external URLs.

## Example: a bottom strip listing open windows

component.json: `{"title": "Window list", "placement": "bottom", "size": 34}`

```html
<!doctype html><html><head><meta charset="utf-8"><style>
html,body{margin:0;height:100%;font:13px system-ui,sans-serif}
body{background:#1d1f24;color:#eee} body.light{background:#f2f2f2;color:#222}
#list{display:flex;align-items:center;height:100%;gap:4px;padding:0 6px}
button{background:none;border:0;color:inherit;font:inherit;padding:5px 10px;border-radius:5px}
button.on{background:#ffffff26} body.light button.on{background:#00000018}
</style></head><body><div id="list"></div>
<script>
const list = document.getElementById("list");
hermes.on("settings", (s) => document.body.classList.toggle("light", s.theme === "light"));
hermes.on("windows", (windows) => {
  list.replaceChildren(...windows.map((w) => {
    const b = document.createElement("button");
    b.textContent = w.name;
    b.title = w.title;
    b.className = w.focused ? "on" : "";
    b.onclick = () => hermes.focusWindow(w.id);
    return b;
  }));
  if (!windows.length) list.textContent = "No open windows";
});
</script></body></html>
```

## How changes work

`apply_workspace_change` builds the candidate, checks paths and manifests, loads every component off
screen with live focus and menu data, and waits for it to settle. Any JavaScript error during
loading, a missing file or a bad manifest rejects the change with file and line diagnostics, and the
running workspace stays as it was. Accepted changes are committed to Git and survive reboot.
`undo_workspace_change` restores the previous accepted workspace. If an accepted change ever stops
the workspace from starting after a reboot, the seat restores the last version that started and
tells the user. Use `workspace_status` to see what each component shows and any later errors.
Keep the launcher (☰ menu) or another way to open apps unless the user asks to remove it.
