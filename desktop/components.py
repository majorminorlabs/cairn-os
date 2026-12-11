#!/usr/bin/python3
"""Run Hermes-authored workspace components as real screen regions.

The seat starts this process and talks to it with JSON lines on stdin and stdout. Each
component is a small web page from the workspace project. It runs in WebKit's sandboxed
web process with no network or file access. A trusted bridge (bridge.js) gives it window
focus, the menus the focused application exports, app launching and native popup menus.
A candidate set of components loads off screen first. It replaces the running set only if
every component loads, settles and raises no error.
"""
import collections
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("WebKit2", "4.1")
gi.require_version("Wnck", "3.0")
gi.require_version("Soup", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Soup, WebKit2, Wnck

import appmenu
import controls
from client import request

HERE = Path(__file__).resolve().parent
BRIDGE = (HERE / "bridge.js").read_text()
CACHE = Path.home() / ".cache/hermes-components"
SETTLE_MS = 1200
LOAD_TIMEOUT_MS = 20000
EDGES = ("top", "bottom", "left", "right")
CSP = ("default-src hermes: data: blob: 'unsafe-inline' 'unsafe-eval'; connect-src 'none'; "
       "frame-src 'none'; object-src 'none'; form-action 'none'; base-uri 'none'")
MIME = {".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".json": "application/json",
        ".svg": "image/svg+xml", ".txt": "text/plain", ".md": "text/plain"}
NAMES = {"terminal": "Terminal", "files": "Files", "browser": "Browser"}

# The protocol uses the original stdout. Everything else, including WebKit children, writes to stderr.
PROTOCOL = os.fdopen(os.dup(1), "w", buffering=1)
os.dup2(2, 1)


def send(message):
    PROTOCOL.write(json.dumps(message) + "\n")
    PROTOCOL.flush()


def in_thread(work, done):
    """Run blocking work (D-Bus, sockets, subprocesses) off the GTK thread."""
    def run():
        try:
            result, error = work(), None
        except Exception as exc:  # reported to the component
            result, error = None, str(exc) or exc.__class__.__name__
        GLib.idle_add(lambda: done(result, error) and False)
    threading.Thread(target=run, daemon=True).start()


def strut(xid, values):
    subprocess.run(["xprop", "-id", str(xid), "-f", "_NET_WM_STRUT_PARTIAL", "32c", "-set",
                    "_NET_WM_STRUT_PARTIAL", ", ".join(map(str, values))], check=False)
    subprocess.run(["xprop", "-id", str(xid), "-f", "_NET_WM_STRUT", "32c", "-set",
                    "_NET_WM_STRUT", ", ".join(map(str, values[:4]))], check=False)


class Component:
    def __init__(self, host, generation, name, manifest, files):
        self.host, self.name, self.manifest, self.files = host, name, manifest, files
        self.origin = f"{generation}-{name}"
        self.placement = manifest["placement"]
        self.errors = collections.deque(maxlen=20)
        self.console = collections.deque(maxlen=30)
        self.state = "loading"
        self.settled = None
        self.crashes = []
        self.geometry = None
        self.extra = 0
        manager = WebKit2.UserContentManager()
        manager.add_script(WebKit2.UserScript(BRIDGE, WebKit2.UserContentInjectedFrames.TOP_FRAME,
                                              WebKit2.UserScriptInjectionTime.START, None, None))
        manager.register_script_message_handler("hermes")
        manager.connect("script-message-received::hermes", self.message)
        if host.filter is not None:
            manager.add_filter(host.filter)
        self.view = WebKit2.WebView(web_context=host.context, user_content_manager=manager)
        # Let a component draw on transparency: pages that paint their own background are unaffected.
        self.view.set_background_color(Gdk.RGBA(0, 0, 0, 0))
        settings = self.view.get_settings()
        settings.set_enable_developer_extras(False)
        settings.set_enable_write_console_messages_to_stdout(False)
        settings.set_allow_file_access_from_file_urls(False)
        settings.set_allow_universal_access_from_file_urls(False)
        settings.set_javascript_can_open_windows_automatically(False)
        settings.set_enable_page_cache(False)
        settings.set_hardware_acceleration_policy(WebKit2.HardwareAccelerationPolicy.NEVER)
        self.view.connect("decide-policy", self.policy)
        self.view.connect("load-changed", self.load_changed)
        self.view.connect("load-failed", self.load_failed)
        self.view.connect("web-process-terminated", self.terminated)
        self.view.connect("context-menu", lambda *_: True)
        self.window = None
        self.stage = Gtk.OffscreenWindow()
        self.stage.add(self.view)

    # Loading and validation -------------------------------------------------------------
    def load(self, size, done):
        self.done = done
        self.stage.set_size_request(*size)
        self.stage.show_all()
        self.view.load_uri(f"hermes://{self.origin}/{self.manifest.get('entry', 'index.html')}")
        self.timeout = GLib.timeout_add(LOAD_TIMEOUT_MS, self.too_slow)

    def finish(self, ok, reason=None):
        if self.state != "loading":
            return
        if self.timeout:
            GLib.source_remove(self.timeout)
            self.timeout = 0
        self.state = "ready" if ok else "failed"
        if reason:
            self.errors.append({"message": reason})
        self.done(self)

    def too_slow(self):
        self.timeout = 0
        self.finish(False, f"Did not finish loading within {LOAD_TIMEOUT_MS // 1000} seconds.")
        self.view.terminate_web_process()
        return False

    def load_changed(self, _view, event):
        if event == WebKit2.LoadEvent.FINISHED and self.state == "loading":
            GLib.timeout_add(SETTLE_MS, self.settle)

    def settle(self):
        if self.state != "loading":
            return False
        def measured(summary):
            self.settled = summary
            if self.errors:
                self.finish(False)
            elif not summary or not summary.get("body"):
                self.finish(False, "The page has no <body> after loading.")
            else:
                self.finish(True)
        self.summary(measured)
        return False

    def summary(self, callback):
        script = ("JSON.stringify({body: !!document.body, title: document.title,"
                  " elements: document.body ? document.body.getElementsByTagName('*').length : 0,"
                  " text: document.body ? document.body.innerText.replace(/\\s+/g, ' ').trim().slice(0, 600) : ''})")
        def finished(view, result):
            try:
                value = view.evaluate_javascript_finish(result)
                callback(json.loads(value.to_string()))
            except Exception:
                callback(None)
        self.view.evaluate_javascript(script, -1, None, None, None, finished)

    def load_failed(self, _view, _event, uri, error):
        if self.state == "loading":
            self.finish(False, f"Could not load {uri.split('/', 3)[-1]}: {error.message}")
        return True

    def terminated(self, _view, reason):
        if self.state == "loading":
            self.finish(False, f"The component's web process stopped ({reason.value_nick}).")
            return
        if self.window is None or self.state == "failed":
            return
        now = time.monotonic()
        self.crashes = [t for t in self.crashes if now - t < 300] + [now]
        self.errors.append({"message": f"Web process stopped ({reason.value_nick}) while running."})
        if len(self.crashes) <= 2:
            self.view.reload()
        else:
            self.state = "failed"
            if self.window:
                self.window.hide()
            send({"event": "component-failed", "name": self.name})
            self.host.announce_app_menus()

    def policy(self, _view, decision, kind):
        if kind == WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
            uri = decision.get_navigation_action().get_request().get_uri()
            if uri.startswith(f"hermes://{self.origin}/"):
                decision.use()
            else:
                self.console.append({"level": "warn", "text": f"Blocked navigation to {uri[:200]}"})
                decision.ignore()
            return True
        if kind == WebKit2.PolicyDecisionType.NEW_WINDOW_ACTION:
            decision.ignore()
            return True
        return False

    # Screen placement -------------------------------------------------------------------
    def show(self, geometry, struts):
        self.geometry = geometry
        if self.window is None:
            window = Gtk.Window(title=f"Hermes component: {self.name}")
            window.set_wmclass("hermes-component", "HermesComponent")
            window.set_decorated(False)
            window.set_skip_taskbar_hint(True)
            # A compositor lets these windows be genuinely see-through around what the page draws.
            visual = window.get_screen().get_rgba_visual()
            if visual is not None:
                window.set_visual(visual)
            window.set_app_paintable(True)
            window.set_skip_pager_hint(True)
            window.set_accept_focus(bool(self.manifest.get("keyboard")) or self.placement == "floating")
            hint = {"background": Gdk.WindowTypeHint.DESKTOP, "floating": Gdk.WindowTypeHint.UTILITY}
            window.set_type_hint(hint.get(self.placement, Gdk.WindowTypeHint.DOCK))
            if self.placement == "background":
                window.set_keep_below(True)
            window.stick()
            self.stage.remove(self.view)
            self.stage.destroy()
            window.add(self.view)
            self.window = window
        x, y, w, h = geometry
        self.window.set_size_request(w, h)
        self.window.resize(w, h)
        self.window.move(x, y)
        self.window.show_all()
        self.window.get_window().move_resize(x, y, w, h)
        if struts:
            strut(self.window.get_window().get_xid(), struts)
        self.extra = 0

    def set_overlay(self, pixels):
        if not self.window or self.placement not in EDGES:
            raise ValueError("overlay() only applies to top, bottom, left and right components.")
        x, y, w, h = self.geometry
        limit = int((self.host.screen()[3] if self.placement in ("top", "bottom") else self.host.screen()[2]) * .6)
        pixels = max(0, min(int(pixels), limit))
        if self.placement == "top":
            rect = (x, y, w, h + pixels)
        elif self.placement == "bottom":
            rect = (x, y - pixels, w, h + pixels)
        elif self.placement == "left":
            rect = (x, y, w + pixels, h)
        else:
            rect = (x - pixels, y, w + pixels, h)
        self.window.set_size_request(rect[2], rect[3])
        self.window.get_window().move_resize(*rect)
        self.extra = pixels
        return pixels

    def destroy(self):
        if self.window:
            self.window.destroy()
        else:
            self.stage.destroy()

    # Bridge -----------------------------------------------------------------------------
    def push(self, name, data):
        script = f"window.__hermesEvent && window.__hermesEvent({json.dumps(name)}, {json.dumps(data)})"
        self.view.evaluate_javascript(script, -1, None, None, None, None)

    def reply(self, call_id, ok, value):
        script = f"window.__hermesReply({int(call_id)}, {json.dumps(ok)}, {json.dumps(value)})"
        self.view.evaluate_javascript(script, -1, None, None, None, None)

    def message(self, _manager, value):
        if hasattr(value, "get_js_value"):
            value = value.get_js_value()
        try:
            data = json.loads(value.to_string())
        except (ValueError, TypeError):
            return
        kind = data.get("type")
        if kind == "console":
            self.console.append({"level": str(data.get("level")), "text": str(data.get("text"))[:2000]})
        elif kind == "error":
            entry = {k: data[k] for k in ("message", "source", "line", "column", "stack") if data.get(k)}
            self.errors.append(entry)
        elif kind == "call":
            self.host.call(self, data.get("id"), str(data.get("method")), data.get("args") or [])

    def report(self, callback):
        def done(summary):
            callback({"name": self.name, "placement": self.placement, "state": self.state,
                      "geometry": dict(zip("xywh", self.geometry)) if self.geometry else None,
                      "rendered_text": (summary or {}).get("text", ""), "errors": list(self.errors)[-8:],
                      "console": list(self.console)[-12:]})
        if self.state == "failed":
            done(self.settled)
        else:
            self.summary(done)


class Host:
    def __init__(self):
        CACHE.mkdir(parents=True, exist_ok=True)
        self.context = WebKit2.WebContext.new_ephemeral()
        if os.environ.get("HERMES_WEBKIT_SANDBOX", "1") == "1":
            # WebKit confines each web process with bubblewrap. Refuse to run without it.
            probe = subprocess.run(["bwrap", "--ro-bind", "/", "/", "--unshare-all", "true"],
                                   capture_output=True, text=True)
            if probe.returncode:
                send({"event": "fatal", "text": "The component sandbox (bubblewrap) is unavailable: "
                                                + probe.stderr.strip()[:200]})
                sys.exit(3)
            self.context.set_sandbox_enabled(True)
        self.context.set_cache_model(WebKit2.CacheModel.DOCUMENT_VIEWER)
        self.context.register_uri_scheme("hermes", self.serve)
        self.context.get_security_manager().register_uri_scheme_as_secure("hermes")
        self.filter = self.offline_filter()
        self.components = []
        self.exporters = {}  # window id -> window of the same app that exports its menu bar
        self.app_menus_shown = None
        self.candidate = None
        self.generation = 0
        self.files = {}
        self.state = {"settings": {}, "status": {}}
        self.last_app = None
        self.chat_focused = False
        Wnck.set_client_type(Wnck.ClientType.PAGER)
        self.wnck = Wnck.Screen.get_default()
        self.wnck.force_update()
        self.wnck.connect("active-window-changed", lambda *_: self.focus_changed())
        self.wnck.connect("window-opened", self.window_opened)
        self.wnck.connect("window-closed", lambda *_: GLib.idle_add(self.windows_changed))
        for window in self.wnck.get_windows():
            window.connect("name-changed", lambda *_: self.focus_changed())
        Gdk.Screen.get_default().connect("size-changed", lambda *_: self.place())
        buffer = b""
        def readable(source, condition):
            nonlocal buffer
            chunk = os.read(source, 1 << 20) if condition & GLib.IO_IN else b""
            if not chunk:
                Gtk.main_quit()
                return False
            buffer += chunk
            while b"\n" in buffer:
                line, buffer = buffer.split(b"\n", 1)
                try:
                    self.command(json.loads(line))
                except Exception as exc:
                    send({"event": "log", "text": f"Bad command: {exc}"})
            return True
        GLib.io_add_watch(sys.stdin.fileno(), GLib.IO_IN | GLib.IO_HUP, readable)
        self.poll_status()
        GLib.timeout_add_seconds(15, self.poll_status)
        self.focus_changed()

    def offline_filter(self):
        """Compile a content blocker so component pages cannot reach the network or files."""
        rules = json.dumps([{"trigger": {"url-filter": "^" + scheme + ":"}, "action": {"type": "block"}}
                            for scheme in ("https?", "wss?", "ftp", "file")])
        store = WebKit2.UserContentFilterStore.new(str(CACHE / "filters"))
        result = {}
        def saved(store_, task):
            try:
                result["filter"] = store_.save_finish(task)
            except GLib.Error as exc:
                result["error"] = exc.message
        store.save("hermes-offline", GLib.Bytes.new(rules.encode()), None, saved)
        context = GLib.MainContext.default()
        while not result:
            context.iteration(True)
        if "error" in result:
            send({"event": "log", "text": "Content blocker unavailable: " + result["error"]})
        return result.get("filter")

    # Custom scheme: serve only the files of the component that owns the origin ----------
    def serve(self, req):
        uri = req.get_uri()
        origin, _, path = uri[len("hermes://"):].partition("/")
        path = path.split("?", 1)[0].split("#", 1)[0]
        data = self.files.get(origin, {}).get(path)
        if data is None:
            req.finish_error(GLib.Error.new_literal(Gio.io_error_quark(), f"Not found: {path}",
                                                    Gio.IOErrorEnum.NOT_FOUND))
            return
        stream = Gio.MemoryInputStream.new_from_bytes(GLib.Bytes.new(data))
        mime = MIME.get(Path(path).suffix, "application/octet-stream")
        response = WebKit2.URISchemeResponse.new(stream, len(data))
        response.set_content_type(mime + ("; charset=utf-8" if mime.startswith("text") or "json" in mime else ""))
        headers = Soup.MessageHeaders.new(Soup.MessageHeadersType.RESPONSE)
        headers.append("Content-Security-Policy", CSP)
        headers.append("Cache-Control", "no-store")
        response.set_http_headers(headers)
        req.finish_with_response(response)

    # Seat commands ----------------------------------------------------------------------
    def command(self, message):
        op = message.get("op")
        if op in ("load", "check"):
            self.load(message["id"], Path(message["tree"]), message.get("settings") or {}, op == "check")
        elif op == "settings":
            self.state["settings"] = message["settings"]
            self.broadcast("settings", message["settings"])
        elif op == "report":
            self.report(message["id"])
        elif op == "quit":
            Gtk.main_quit()

    def load(self, call_id, tree, settings, check=False):
        if self.candidate:
            send({"id": call_id, "ok": False, "problems": ["Another workspace change is still loading."]})
            return
        self.generation += 1
        candidates, problems = [], []
        root = tree / "components"
        for directory in sorted(root.iterdir()) if root.is_dir() else []:
            try:
                manifest = json.loads((directory / "component.json").read_text())
                files = {p.name: p.read_bytes() for p in directory.iterdir() if p.is_file()}
            except (OSError, ValueError) as exc:
                problems.append(f"components/{directory.name}: {exc}")
                continue
            component = Component(self, self.generation, directory.name, manifest, files)
            self.files[component.origin] = files
            candidates.append(component)
        if problems:
            for component in candidates:
                component.destroy()
            send({"id": call_id, "ok": False, "problems": problems})
            return
        if not check:
            self.state["settings"] = settings
        self.candidate = {"id": call_id, "items": candidates, "waiting": len(candidates), "check": check}
        if not candidates:
            self.checked() if check else self.accept()
            return
        sizes = self.layout(candidates)
        for component in candidates:
            component.load(sizes[component.name][0][2:], self.loaded)

    def loaded(self, _component):
        self.candidate["waiting"] -= 1
        if self.candidate["waiting"]:
            return
        failed = [c for c in self.candidate["items"] if c.state != "ready"]
        if not failed and self.candidate["check"]:
            self.checked()
            return
        if not failed:
            self.accept()
            return
        problems = []
        for component in failed:
            for error in list(component.errors)[:5]:
                where = f" ({error['source']}:{error.get('line', 0)})" if error.get("source") else ""
                problems.append(f"components/{component.name}: {error['message']}{where}")
            if not component.errors:
                problems.append(f"components/{component.name}: did not load.")
        call_id = self.candidate["id"]
        for component in self.candidate["items"]:
            self.files.pop(component.origin, None)
            component.destroy()
        self.candidate = None
        send({"id": call_id, "ok": False, "problems": problems})

    def checked(self):
        """A check-only candidate loaded cleanly: report it, then discard it."""
        candidate, self.candidate = self.candidate, None
        reports = []
        for component in candidate["items"]:
            summary = component.settled or {}
            reports.append({"name": component.name, "placement": component.placement, "state": "ready",
                            "geometry": None, "rendered_text": summary.get("text", ""),
                            "errors": [], "console": list(component.console)[-12:]})
            self.files.pop(component.origin, None)
            component.destroy()
        send({"id": candidate["id"], "ok": True, "components": reports})

    def accept(self):
        old, call_id = self.components, self.candidate["id"]
        self.components = self.candidate["items"]
        self.candidate = None
        self.place()
        for component in old:
            self.files.pop(component.origin, None)
            component.destroy()
        for component in self.components:
            component.push("settings", self.state["settings"])
        reports, pending = [], len(self.components)
        def collected(report):
            nonlocal pending
            reports.append(report)
            pending -= 1
            if pending == 0:
                send({"id": call_id, "ok": True, "components": sorted(reports, key=lambda r: r["name"])})
        if not self.components:
            send({"id": call_id, "ok": True, "components": []})
        for component in self.components:
            component.report(collected)
        send({"event": "layout"})
        self.announce_app_menus()

    def announce_app_menus(self):
        """Tell the seat whether a running component shows the apps' menus, so apps hide their own
        menu bars only while one does."""
        shown = any(c.manifest.get("appMenus") is True and c.state == "ready" for c in self.components)
        if shown != self.app_menus_shown:
            self.app_menus_shown = shown
            send({"event": "app-menus", "shown": shown})

    def report(self, call_id):
        reports, pending = [], len(self.components)
        windows = self.window_list()
        if not pending:
            send({"id": call_id, "components": [], "windows": windows, "focus": self.focus_info(),
                  "menus": self.state.get("menus")})
            return
        def collected(report):
            nonlocal pending
            reports.append(report)
            pending -= 1
            if pending == 0:
                send({"id": call_id, "components": sorted(reports, key=lambda r: r["name"]),
                      "windows": windows, "focus": self.focus_info(), "menus": self.state.get("menus")})
        for component in self.components:
            component.report(collected)

    # Layout -----------------------------------------------------------------------------
    def screen(self):
        display = Gdk.Display.get_default()
        monitor = display.get_primary_monitor() or display.get_monitor(0)
        area = monitor.get_geometry()
        return area.x, area.y, area.width, area.height

    def layout(self, components):
        """Return {name: ((x, y, w, h), strut)} in screen pixels."""
        sx, sy, width, height = self.screen()
        placed = {}
        offsets = {edge: 0 for edge in EDGES}
        ordered = sorted(components, key=lambda c: (c.manifest.get("order", 0), c.name))
        def size(c, limit):
            return max(8, min(int(c.manifest.get("size", 32)), int(limit * .4)))
        for c in ordered:
            if c.placement == "top":
                s = size(c, height)
                placed[c.name] = ((sx, sy + offsets["top"], width, s),
                                  [0, 0, offsets["top"] + s, 0, 0, 0, 0, 0, sx, sx + width - 1, 0, 0])
                offsets["top"] += s
            elif c.placement == "bottom":
                s = size(c, height)
                placed[c.name] = ((sx, sy + height - offsets["bottom"] - s, width, s),
                                  [0, 0, 0, offsets["bottom"] + s, 0, 0, 0, 0, 0, 0, sx, sx + width - 1])
                offsets["bottom"] += s
        band = (sy + offsets["top"], height - offsets["top"] - offsets["bottom"])
        for c in ordered:
            if c.placement == "left":
                s = size(c, width)
                placed[c.name] = ((sx + offsets["left"], band[0], s, band[1]),
                                  [offsets["left"] + s, 0, 0, 0, band[0], band[0] + band[1] - 1, 0, 0, 0, 0, 0, 0])
                offsets["left"] += s
            elif c.placement == "right":
                s = size(c, width)
                placed[c.name] = ((sx + width - offsets["right"] - s, band[0], s, band[1]),
                                  [0, offsets["right"] + s, 0, 0, 0, 0, band[0], band[0] + band[1] - 1, 0, 0, 0, 0])
                offsets["right"] += s
            elif c.placement == "background":
                placed[c.name] = ((sx, sy, width, height), None)
            elif c.placement == "floating":
                r = c.manifest.get("rect", {})
                w = max(16, min(int(r.get("width", 300)), width))
                h = max(16, min(int(r.get("height", 200)), height))
                x, y = int(r.get("x", 40)), int(r.get("y", 40))
                x = sx + (width + x - w if x < 0 else x)
                y = sy + (height + y - h if y < 0 else y)
                placed[c.name] = ((x, y, w, h), None)
        return placed

    def place(self):
        for component in self.components:
            if component.state == "failed":
                continue
            geometry, struts = self.layout(self.components)[component.name]
            component.show(geometry, struts)
        return False

    # Window focus and events ------------------------------------------------------------
    def classify(self, window):
        cls = (window.get_class_instance_name() or "").lower()
        group = (window.get_class_group_name() or "").lower()
        kind = window.get_window_type()
        if cls == "hermes-chat":
            return "chat", None
        if cls == "hermes-component" or kind in (Wnck.WindowType.DOCK, Wnck.WindowType.DESKTOP):
            return "component", None
        if kind not in (Wnck.WindowType.NORMAL, Wnck.WindowType.DIALOG):
            return "other", None  # toolbars, palettes, menus and splash screens belong to their app
        for name, (pattern, _) in controls.APPS.items():
            if pattern in cls or pattern in group:
                return "app", name
        return "app", None

    def siblings(self, xid):
        """Other main windows of the same application, most recently stacked first."""
        windows = {w.get_xid(): w for w in self.wnck.get_windows_stacked() or []}
        focused = windows.get(xid)
        if focused is None:
            return []
        pid, group = focused.get_pid(), focused.get_class_group_name()
        return [w.get_xid() for w in reversed(list(windows.values()))
                if w.get_xid() != xid and w.get_window_type() == Wnck.WindowType.NORMAL
                and w.get_class_group_name() == group and (not pid or w.get_pid() == pid)]

    def app_menus(self, xid, siblings):
        """The menu bar for the app owning xid: its own, else another window of the same app."""
        result = appmenu.describe(xid)
        if not result["available"]:
            for other in siblings:
                alternative = appmenu.describe(other)
                if alternative["available"]:
                    self.exporters[xid] = other
                    return other, alternative
        self.exporters.pop(xid, None)
        return xid, result

    def describe(self, window):
        kind, app = self.classify(window)
        return {"id": window.get_xid(), "app": app,
                "name": NAMES.get(app) or window.get_class_group_name() or window.get_name(),
                "title": window.get_name(), "kind": kind}

    def window_opened(self, _screen, window):
        window.connect("name-changed", lambda *_: self.focus_changed())
        GLib.idle_add(self.windows_changed)

    def windows_changed(self):
        self.broadcast("windows", self.window_list())
        self.focus_changed()
        return False

    def window_list(self):
        active = self.wnck.get_active_window()
        result = []
        for window in self.wnck.get_windows_stacked() or []:
            info = self.describe(window)
            if info["kind"] == "app":
                info["focused"] = active is not None and window.get_xid() == active.get_xid()
                info["minimized"] = window.is_minimized()
                result.append(info)
        return result

    def focus_info(self):
        info = dict(self.last_app) if self.last_app else {"id": None, "app": None, "name": None, "title": None}
        info.pop("kind", None)
        info["chatFocused"] = self.chat_focused
        return info

    def focus_changed(self):
        active = self.wnck.get_active_window()
        alive = {w.get_xid(): w for w in self.wnck.get_windows() or []}
        if active is not None:
            info = self.describe(active)
            self.chat_focused = info["kind"] == "chat"
            if info["kind"] == "app":
                self.last_app = info
        if self.last_app and self.last_app["id"] not in alive:
            self.last_app = None
        elif self.last_app:
            self.last_app = self.describe(alive[self.last_app["id"]])
        focus = self.focus_info()
        if focus != self.state.get("focus"):
            previous = (self.state.get("focus") or {}).get("id")
            self.state["focus"] = focus
            self.broadcast("focus", focus)
            if focus["id"] != previous or "menus" not in self.state:
                self.refresh_menus()
        return False

    def refresh_menus(self):
        focus = self.state["focus"]
        xid = focus["id"]
        if xid is None:
            self.state["menus"] = {"id": None, "app": None, "name": None, "available": False, "menus": [],
                                   "reason": "No application is focused."}
            self.broadcast("menus", self.state["menus"])
            return
        def done(result, error):
            if self.state["focus"]["id"] != xid:
                return
            exporter, menus = result or (xid, {"available": False, "menus": [], "reason": error})
            # "id" is always the focused window, matching the focus event, even when another
            # window of the same app (e.g. Paint's main window) exports the menu bar.
            menus = {"id": xid, "menuWindow": exporter, "app": focus["app"], "name": focus["name"], **menus}
            self.state["menus"] = menus
            self.broadcast("menus", menus)
        siblings = self.siblings(xid)
        in_thread(lambda: self.app_menus(xid, siblings), done)

    def broadcast(self, name, data):
        self.state[name] = data
        for component in self.components:
            if component.state == "ready":
                component.push(name, data)

    def poll_status(self):
        def work():
            status = {"battery": None, "network": {"connected": False, "name": None}}
            for supply in Path("/sys/class/power_supply").glob("BAT*"):
                try:
                    status["battery"] = {"percent": int((supply / "capacity").read_text()),
                                         "charging": (supply / "status").read_text().strip() == "Charging"}
                    break
                except (OSError, ValueError):
                    pass
            try:
                active = subprocess.run(["nmcli", "-t", "-f", "NAME,TYPE", "connection", "show", "--active"],
                                        capture_output=True, text=True, timeout=4).stdout.splitlines()
                for line in active:
                    name, _, kind = line.rpartition(":")
                    if kind in ("802-11-wireless", "802-3-ethernet"):
                        status["network"] = {"connected": True, "name": name.replace("\\:", ":"),
                                             "type": "wifi" if "wireless" in kind else "ethernet"}
                        break
            except (OSError, subprocess.TimeoutExpired):
                pass
            return status
        def done(status, _error):
            if status and status != self.state.get("status"):
                self.broadcast("status", status)
        in_thread(work, done)
        return True

    # Component API ----------------------------------------------------------------------
    def window_id(self, value, menu=False):
        if value in (None, ""):
            if not self.last_app:
                raise ValueError("No application is focused.")
            xid = self.last_app["id"]
        else:
            xid = int(value)
        # For menus, use the window of the same app that exports the menu bar.
        return self.exporters.get(xid, xid) if menu else xid

    def call(self, component, call_id, method, args):
        def reply(result=None, error=None):
            if error is None:
                component.reply(call_id, True, result)
            else:
                component.reply(call_id, False, str(error)[:500])
        try:
            if method == "state":
                reply(self.state.get(str(args[0])))
            elif method == "focusedApp":
                reply(self.focus_info())
            elif method == "windows":
                reply(self.window_list())
            elif method == "focusWindow":
                xid = self.window_id(args[0])
                in_thread(lambda: subprocess.run(["wmctrl", "-ia", hex(xid)], check=True) and None,
                          lambda r, e: reply(None, e))
            elif method == "closeWindow":
                xid = self.window_id(args[0])
                in_thread(lambda: subprocess.run(["wmctrl", "-ic", hex(xid)], check=True) and None,
                          lambda r, e: reply(None, e))
            elif method == "menus":
                xid = self.window_id(args[0] if args else None)
                siblings = self.siblings(xid)
                in_thread(lambda: self.app_menus(xid, siblings),
                          lambda r, e: reply({"id": xid, "menuWindow": r[0], **r[1]} if r else None, e))
            elif method == "activateMenuItem":
                xid = self.window_id(args[0], menu=True)
                item = str(args[1])
                in_thread(lambda: appmenu.activate(xid, item), lambda r, e: reply(r, e))
            elif method == "showMenu":
                self.popup(component, args[0], args[1], args[2], lambda chosen: reply(chosen))
            elif method == "showAppMenu":
                label, x, y = str(args[0]), args[1], args[2]
                xid = self.window_id(args[3] if len(args) > 3 else None, menu=True)
                def got(menus, error):
                    if error or not menus or not menus.get("available"):
                        reply(None, error or (menus or {}).get("reason", "No exported menu."))
                        return
                    match = next((m for m in menus["menus"] if m["label"] == label), None)
                    if match is None:
                        reply(None, f"The focused application has no {label!r} menu.")
                        return
                    def chosen(item):
                        if item is None:
                            reply(None)
                            return
                        in_thread(lambda: appmenu.activate(xid, item), lambda r, e: reply(r, e))
                    self.popup(component, match.get("items", []), x, y, chosen)
                in_thread(lambda: appmenu.describe(xid), got)
            elif method == "apps":
                reply([{"id": k, "name": NAMES[k]} for k in controls.APPS] +
                      [{"id": k, "name": v[0], "location": True} for k, v in controls.LOCATIONS.items()])
            elif method == "openApp":
                name = str(args[0]).lower()
                in_thread(lambda: controls.open_app(name), lambda r, e: reply(None, e))
            elif method == "openLocation":
                where = str(args[0])
                in_thread(lambda: controls.open_location(where), lambda r, e: reply(None, e))
            elif method == "chat":
                action = str(args[0] if args else "show")
                in_thread(lambda: request("chat", action), lambda r, e: reply(r, e))
            elif method == "settings":
                reply(self.state["settings"])
            elif method == "status":
                reply(self.state["status"])
            elif method == "undo":
                in_thread(lambda: request("undo"), lambda r, e: reply(r, e))
            elif method == "overlay":
                reply(component.set_overlay(args[0] if args else 0))
            elif method == "ready":
                reply(True)
            else:
                reply(None, f"hermes.{method} is not available.")
        except Exception as exc:  # never leave a component's promise unanswered
            reply(None, exc)

    def popup(self, component, items, x, y, callback):
        """Show a native menu at (x, y) in the component's window; call back with the chosen id."""
        window = component.window.get_window() if component.window else None
        if window is None:
            callback(None)
            return
        chosen = {"id": None}
        def build(entries, depth=0):
            menu = Gtk.Menu()
            for entry in entries if isinstance(entries, list) else []:
                if not isinstance(entry, dict):
                    continue
                if entry.get("separator"):
                    menu.append(Gtk.SeparatorMenuItem())
                    continue
                label = str(entry.get("label", ""))[:120]
                if entry.get("checked") is not None:
                    item = Gtk.CheckMenuItem(label=label)
                    item.set_active(bool(entry["checked"]))
                else:
                    item = Gtk.MenuItem(label=label)
                item.set_use_underline(False)
                item.set_sensitive(entry.get("enabled", True) is not False)
                if entry.get("items") and depth < 6:
                    item.set_submenu(build(entry["items"], depth + 1))
                else:
                    value = entry.get("id", label)
                    item.connect("activate", lambda _i, v=value: chosen.update(id=v))
                menu.append(item)
            menu.show_all()
            return menu
        menu = build(items)
        menu.attach_to_widget(component.view, None)
        # GTK deactivates the menu before it activates the chosen item, so answer shortly after.
        def finish():
            if not chosen.get("answered"):
                chosen["answered"] = True
                callback(chosen["id"])
            return False
        menu.connect("deactivate", lambda *_: GLib.timeout_add(120, finish))
        component.menu = menu
        rect = Gdk.Rectangle()
        rect.x, rect.y, rect.width, rect.height = int(x), int(y), 1, 1
        menu.popup_at_rect(window, rect, Gdk.Gravity.NORTH_WEST, Gdk.Gravity.NORTH_WEST, None)


if __name__ == "__main__":
    Host()
    send({"event": "started"})
    Gtk.main()
