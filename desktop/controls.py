"""Window actions, restricted to the seat's known applications."""
import ctypes
import ctypes.util
import re
import subprocess
import sys
from pathlib import Path
from workspace import ROOT

# Reading the geometry of other clients' windows. libX11 is already loaded by the session, so
# this costs nothing and avoids spawning wmctrl several times a second.
_x11 = ctypes.CDLL(ctypes.util.find_library("X11") or "libX11.so.6")
_x11.XOpenDisplay.restype = ctypes.c_void_p
_x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
_x11.XDefaultRootWindow.restype = ctypes.c_ulong
_x11.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
_x11.XGetGeometry.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong),
                              ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int),
                              ctypes.POINTER(ctypes.c_uint), ctypes.POINTER(ctypes.c_uint),
                              ctypes.POINTER(ctypes.c_uint), ctypes.POINTER(ctypes.c_uint)]
_x11.XTranslateCoordinates.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_int,
                                       ctypes.c_int, ctypes.POINTER(ctypes.c_int),
                                       ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_ulong)]
_display = None


def geometries(ids):
    """Where the given windows are right now, {id: (x, y, width, height)} in screen pixels."""
    global _display
    if _display is None:
        _display = _x11.XOpenDisplay(None)
    if not _display:
        return {}
    root = _x11.XDefaultRootWindow(_display)
    found = {}
    for wid in ids:
        try:
            window = ctypes.c_ulong(int(wid, 16))
        except ValueError:
            continue
        x, y = ctypes.c_int(0), ctypes.c_int(0)
        width, height = ctypes.c_uint(0), ctypes.c_uint(0)
        border, depth = ctypes.c_uint(0), ctypes.c_uint(0)
        ok = _x11.XGetGeometry(_display, window, ctypes.byref(ctypes.c_ulong(0)),
                               ctypes.byref(x), ctypes.byref(y), ctypes.byref(width),
                               ctypes.byref(height), ctypes.byref(border), ctypes.byref(depth))
        if not ok:
            continue
        absolute_x, absolute_y = ctypes.c_int(0), ctypes.c_int(0)
        child = ctypes.c_ulong(0)
        _x11.XTranslateCoordinates(_display, window, root, 0, 0, ctypes.byref(absolute_x),
                                   ctypes.byref(absolute_y), ctypes.byref(child))
        found[wid] = (absolute_x.value, absolute_y.value, width.value, height.value)
    return found

# Width and side of the chat pane while apps are open. The seat updates these.
chat_width = 0
chat_side = "right"

WEB = str(Path(__file__).with_name("web.py"))
APPS = {
    "terminal": ("xfce4-terminal", ["xfce4-terminal"]),
    "files": ("thunar", ["thunar", str(ROOT)]),
    "browser": ("cairn-web", [sys.executable, WEB]),
}
# Places the launcher can open. Each opens a new window rather than reusing one.
LOCATIONS = {
    "projects": ("My Projects", ["thunar", str(ROOT)]),
    "home": ("Home folder", ["thunar", str(Path.home())]),
    "filesystem": ("File system", ["thunar", "/"]),
    "wifi": ("Wi-Fi", ["xfce4-terminal", "--title=Wi-Fi", "--hide-menubar", "-x", "nmtui-connect"]),
    "log": ("System log", [sys.executable, WEB, str(Path.home() / "My Projects" / "System Log" / "index.html")]),
}


def output(*args):
    """Output of a command, or "" when it fails (a window can close while we work on it)."""
    result = subprocess.run(args, capture_output=True, text=True)
    return result.stdout if result.returncode == 0 else ""


def place(wid, *args):
    """Move, resize or unmaximize a window; False when it is gone before we get there."""
    return subprocess.run(["wmctrl", "-ir", wid, *args], check=False).returncode == 0


def windows(toolbars=False):
    result = []
    # A new X session can have no client-list property until the first window maps.
    listing = subprocess.run(["wmctrl", "-lx"], capture_output=True, text=True)
    for line in listing.stdout.splitlines():
        fields = line.split(None, 4)
        if len(fields) >= 4 and fields[1] != "-1":
            for name, (pattern, _) in APPS.items():
                if pattern in fields[2].lower():
                    result.append((fields[0], name))
                    break
    return result


def open_app(name):
    if name not in APPS:
        raise ValueError("Choose terminal, files or browser.")
    for wid, app in windows():
        if app == name:
            subprocess.run(["wmctrl", "-ia", wid], check=True)
            return
    subprocess.Popen(APPS[name][1], start_new_session=True)


def open_location(where):
    if where in LOCATIONS:
        command = LOCATIONS[where][1]
    elif where.startswith("/") and Path(where).is_dir():
        command = ["thunar", where]
    else:
        raise ValueError("Choose " + ", ".join(LOCATIONS) + " or an existing folder path.")
    subprocess.Popen(command, start_new_session=True)


def close_app(name):
    if name not in APPS:
        raise ValueError("Choose terminal, files or browser.")
    matches = [wid for wid, app in windows() if app == name]
    if not matches:
        return f"No {name} window is open."
    if len(matches) > 1:
        return f"Multiple {name} windows are open. Select the one to close and press Alt+F4."
    subprocess.run(["wmctrl", "-ic", matches[0]], check=True)
    return f"Requested that the {name} window close."


def workarea():
    """The screen area left after component bars reserve their edges."""
    match = re.search(r'WA:\s+(-?\d+),(-?\d+)\s+(\d+)x(\d+)', next(
        line for line in output("wmctrl", "-d").splitlines() if " * " in line))
    return tuple(map(int, match.groups()))


def tile(ids, shares=None):
    """Place the app windows in the area beside chat, in the given relative shares (widths, or
    heights when the windows have to stack). Returns {id: (x, y, width, height)}, the mode and
    the length of the row or column the tiles divide up."""
    x, y, width, height = workarea()
    if chat_width:
        width -= chat_width
        if chat_side == "left":
            x += chat_width
    # Apps that cannot shrink to a side-by-side tile would spill over chat; stack them instead.
    hints = [re.search(r"minimum size: (\d+) by", output("xprop", "-id", wid, "WM_NORMAL_HINTS")) for wid in ids]
    stack = sum(int(h.group(1)) + 22 if h else 112 for h in hints) > width
    extent = height if stack else width
    weights = [max(0.001, float(share)) for share in shares] if shares and len(shares) == len(ids) else [1.0] * len(ids)
    total = sum(weights) or 1.0
    placed = {}
    edge = 0.0
    for i, wid in enumerate(ids):
        start = int(round(edge))
        edge += weights[i] / total * extent
        end = extent if i == len(ids) - 1 else int(round(edge))
        if stack:
            rect = (x, y + start, max(100, width - 12), max(100, end - start - 40))
        else:
            rect = (x + start, y, max(100, end - start - 12), max(100, height - 40))
        place(wid, "-b", "remove,maximized_vert,maximized_horz")
        if not place(wid, "-e", "0,%d,%d,%d,%d" % rect):
            continue
        placed[wid] = rect
    # Floating toolbars (an app's palettes) go to the apps' side too.
    for wid, _ in windows(toolbars=True):
        if wid not in ids:
            place(wid, "-e", f"0,{x},{y},-1,-1")
    return placed, stack, extent


def arrange(names, after=None):
    if len(names) != 2 or len(set(names)) != 2 or any(n not in APPS for n in names):
        raise ValueError("Select two different installed apps.")
    from gi.repository import GLib
    for name in names:
        open_app(name)
    attempts = 0
    def ready():
        nonlocal attempts
        attempts += 1
        current = {app: wid for wid, app in windows()}
        if all(n in current for n in names):
            ordered = [current[n] for n in names]
            ordered += [wid for wid, _ in windows() if wid not in ordered]
            tile(ordered)
            if after:
                after(tuple(ordered))
            return False
        return attempts < 80
    GLib.timeout_add(250, ready)
