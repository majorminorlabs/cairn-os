"""Read and invoke the menus that applications export for a global menu bar.

GTK applications loaded with appmenu-gtk-module (the module the XFCE app-menu plugin
relies on) publish their menu bar as a GMenuModel over D-Bus and advertise it in X11
window properties. Qt and other toolkits register a com.canonical.dbusmenu object with
appmenu-registrar. Both paths are read here so workspace components see one format.
"""
import subprocess

from gi.repository import Gio, GLib

GTK_PROPS = ("_GTK_UNIQUE_BUS_NAME", "_GTK_MENUBAR_OBJECT_PATH", "_GTK_APPLICATION_OBJECT_PATH",
             "_GTK_WINDOW_OBJECT_PATH", "_UNITY_OBJECT_PATH")
REGISTRAR = ("com.canonical.AppMenu.Registrar", "/com/canonical/AppMenu/Registrar",
             "com.canonical.AppMenu.Registrar")
MAX_ITEMS = 600


class NoMenu(Exception):
    """The window exports no menu."""


def _bus():
    return Gio.bus_get_sync(Gio.BusType.SESSION, None)


def _call(name, path, iface, method, args, reply, timeout=1500):
    return _bus().call_sync(name, path, iface, method, args,
                            GLib.VariantType(reply) if reply else None,
                            # Never start a bus service: the seat owns the registrar only while
                            # a component shows app menus.
                            Gio.DBusCallFlags.NO_AUTO_START, timeout, None)


def window_properties(xid):
    """Return the GTK menu export properties of an X11 window."""
    result = subprocess.run(["xprop", "-id", str(xid), *GTK_PROPS],
                            capture_output=True, text=True, timeout=3)
    props = {}
    for line in result.stdout.splitlines():
        name, _, rest = line.partition("=")
        name = name.split("(")[0].strip()
        if name in GTK_PROPS and rest.strip().startswith('"'):
            props[name] = rest.strip().strip('"')
    return props


def _label(text):
    # GTK mnemonics: "_File" -> "File", "__" -> "_".
    return text.replace("__", "\0").replace("_", "").replace("\0", "_")


def _accel(text):
    if not text:
        return ""
    parts = text.replace("<Primary>", "Ctrl+").replace("<Control>", "Ctrl+").replace(
        "<Shift>", "Shift+").replace("<Alt>", "Alt+").replace("<Super>", "Super+")
    return parts[:-1] + parts[-1].upper() if len(parts) > 1 and parts[-2] == "+" else parts


class GtkMenus:
    """A menu bar exported through org.gtk.Menus and org.gtk.Actions."""

    source = "gtk"

    def __init__(self, props):
        self.bus_name = props["_GTK_UNIQUE_BUS_NAME"]
        self.path = props["_GTK_MENUBAR_OBJECT_PATH"]
        self.groups = {"unity": props.get("_UNITY_OBJECT_PATH"),
                       "app": props.get("_GTK_APPLICATION_OBJECT_PATH"),
                       "win": props.get("_GTK_WINDOW_OBJECT_PATH")}
        self.actions = {}

    def _describe(self):
        self.actions = {}
        for prefix, path in self.groups.items():
            if not path:
                continue
            try:
                reply = _call(self.bus_name, path, "org.gtk.Actions", "DescribeAll", None, "(a{s(bgav)})")
            except GLib.Error:
                continue
            described = reply.get_child_value(0)
            for i in range(described.n_children()):
                entry = described.get_child_value(i)
                name = entry.get_child_value(0).get_string()
                info = entry.get_child_value(1)
                if info.is_of_type(GLib.VariantType("v")):
                    info = info.get_variant()
                enabled = info.get_child_value(0).get_boolean()
                states = info.get_child_value(2)
                state = states.get_child_value(0).get_variant() if states.n_children() else None
                self.actions[f"{prefix}.{name}"] = (enabled, state)

    def _start(self):
        menus, todo, seen = {}, [0], set()
        while todo:
            group = todo.pop()
            if group in seen:
                continue
            seen.add(group)
            reply = _call(self.bus_name, self.path, "org.gtk.Menus", "Start",
                          GLib.Variant("(au)", ([group],)), "(a(uuaa{sv}))")
            entries = reply.get_child_value(0)
            for i in range(entries.n_children()):
                entry = entries.get_child_value(i)
                g, m = entry.get_child_value(0).get_uint32(), entry.get_child_value(1).get_uint32()
                items = entry.get_child_value(2)
                menus[(g, m)] = [items.get_child_value(j) for j in range(items.n_children())]
                for item in menus[(g, m)]:
                    for link in (":section", ":submenu"):
                        value = item.lookup_value(link, None)
                        if value is not None:
                            todo.append(value.get_child_value(0).get_uint32())
        try:
            _call(self.bus_name, self.path, "org.gtk.Menus", "End",
                  GLib.Variant("(au)", (sorted(seen),)), None)
        except GLib.Error:
            pass
        return menus

    def _open_submenus(self, menus):
        """appmenu-gtk-module fills some submenus only after their submenu-action opens."""
        opened = False
        for items in menus.values():
            for item in items:
                action = item.lookup_value("submenu-action", GLib.VariantType("s"))
                if action is None:
                    continue
                prefix, _, name = action.get_string().partition(".")
                path = self.groups.get(prefix)
                if path:
                    try:
                        _call(self.bus_name, path, "org.gtk.Actions", "SetState",
                              GLib.Variant("(sva{sv})", (name, GLib.Variant("b", True), {})), None)
                        opened = True
                    except GLib.Error:
                        pass
        return opened

    def tree(self):
        menus = self._start()
        if self._open_submenus(menus):
            menus = self._start()
        self._describe()
        self.targets = {}
        count = [0]

        def build(key, prefix):
            out = []
            for item in menus.get(key, []):
                if count[0] > MAX_ITEMS:
                    break
                section = item.lookup_value(":section", None)
                if section is not None:
                    inner = build((section.get_child_value(0).get_uint32(),
                                   section.get_child_value(1).get_uint32()), prefix)
                    if inner:
                        if out and not out[-1].get("separator"):
                            out.append({"separator": True})
                        out.extend(inner)
                    continue
                label = item.lookup_value("label", GLib.VariantType("s"))
                if label is None:
                    continue
                if item.lookup_value("hidden-when", None) is not None and item.lookup_value(
                        "action", None) is None:
                    continue
                count[0] += 1
                text = _label(label.get_string())
                path = prefix + [text]
                entry = {"id": " › ".join(path), "label": text, "enabled": True}
                accel = item.lookup_value("accel", GLib.VariantType("s"))
                if accel is not None:
                    entry["shortcut"] = _accel(accel.get_string())
                submenu = item.lookup_value(":submenu", None)
                action = item.lookup_value("action", GLib.VariantType("s"))
                if submenu is not None:
                    entry["items"] = build((submenu.get_child_value(0).get_uint32(),
                                            submenu.get_child_value(1).get_uint32()), path)
                elif action is not None:
                    name = action.get_string()
                    enabled, state = self.actions.get(name, (True, None))
                    target = item.lookup_value("target", None)
                    entry["enabled"] = bool(enabled)
                    if state is not None and state.get_type_string() == "b":
                        entry["checked"] = state.get_boolean()
                    elif state is not None and target is not None and state.equal(target):
                        entry["checked"] = True
                    self.targets[entry["id"]] = (name, target)
                else:
                    entry["enabled"] = False
                out.append(entry)
            while out and out[-1].get("separator"):
                out.pop()
            return out

        return build((0, 0), [])

    def activate(self, item_id):
        self.tree()
        if item_id not in self.targets:
            raise KeyError(item_id)
        name, target = self.targets[item_id]
        prefix, _, action = name.partition(".")
        path = self.groups.get(prefix)
        if not path:
            raise KeyError(item_id)
        params = [target] if target is not None else []
        _call(self.bus_name, path, "org.gtk.Actions", "Activate",
              GLib.Variant("(sava{sv})", (action, params, {})), None)


class DBusMenus:
    """A menu registered with appmenu-registrar as com.canonical.dbusmenu."""

    source = "dbusmenu"

    def __init__(self, xid):
        try:
            reply = _call(*REGISTRAR, "GetMenuForWindow", GLib.Variant("(u)", (int(xid),)), "(so)")
        except GLib.Error as exc:
            raise NoMenu() from exc
        self.service, self.path = reply.unpack()
        if not self.service or self.path in ("", "/"):
            raise NoMenu()
        self.ids = {}

    def _layout(self):
        reply = _call(self.service, self.path, "com.canonical.dbusmenu", "GetLayout",
                      GLib.Variant("(iias)", (0, -1, [])), "(u(ia{sv}av))")
        return reply.unpack()[1]

    def tree(self):
        root = self._layout()
        for child in root[2]:
            try:
                _call(self.service, self.path, "com.canonical.dbusmenu", "AboutToShow",
                      GLib.Variant("(i)", (child[0],)), "(b)")
            except GLib.Error:
                pass
        root = self._layout()
        self.ids = {}

        def build(node, prefix):
            out = []
            for number, props, children in node[2]:
                if props.get("visible", True) is False:
                    continue
                if props.get("type") == "separator":
                    if out and not out[-1].get("separator"):
                        out.append({"separator": True})
                    continue
                text = _label(props.get("label", ""))
                path = prefix + [text]
                entry = {"id": " › ".join(path), "label": text, "enabled": props.get("enabled", True)}
                if props.get("toggle-type") in ("checkmark", "radio"):
                    entry["checked"] = props.get("toggle-state", 0) == 1
                shortcut = props.get("shortcut")
                if shortcut:
                    entry["shortcut"] = "+".join(shortcut[0])
                if children or props.get("children-display") == "submenu":
                    entry["items"] = build((number, props, children), path)
                else:
                    self.ids[entry["id"]] = number
                out.append(entry)
            while out and out[-1].get("separator"):
                out.pop()
            return out

        return build(root, [])

    def activate(self, item_id):
        self.tree()
        if item_id not in self.ids:
            raise KeyError(item_id)
        _call(self.service, self.path, "com.canonical.dbusmenu", "Event",
              GLib.Variant("(isvu)", (self.ids[item_id], "clicked", GLib.Variant("i", 0), 0)), None)


def for_window(xid):
    """Return a menu reader for the window, or raise NoMenu."""
    props = window_properties(xid)
    if "_GTK_UNIQUE_BUS_NAME" in props and "_GTK_MENUBAR_OBJECT_PATH" in props:
        return GtkMenus(props)
    return DBusMenus(xid)


def describe(xid):
    """Return {"available": bool, "source": ..., "menus": [...]} for an X11 window."""
    try:
        reader = for_window(xid)
        menus = reader.tree()
    except NoMenu:
        return {"available": False, "menus": [], "reason": "This window does not export a menu bar."}
    except GLib.Error as exc:
        return {"available": False, "menus": [],
                "reason": "The application's exported menu could not be read: " + exc.message[:200]}
    if not menus:
        return {"available": False, "menus": [], "reason": "The application's exported menu is empty."}
    return {"available": True, "source": reader.source, "menus": menus}


def activate(xid, item_id):
    """Invoke a menu item on the window that exported it. Returns the item id."""
    try:
        for_window(xid).activate(item_id)
    except NoMenu:
        raise ValueError("This window does not export a menu bar.") from None
    except KeyError:
        raise ValueError(f"No menu item {item_id!r} in this window's exported menu.") from None
    return item_id
