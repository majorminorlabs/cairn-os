#!/usr/bin/python3
"""The Hermes seat: terminal-style chat, the control socket and the authored workspace.

Chat lives in this process. Workspace components run in a separate host process
(components.py), so a broken or crashing component cannot take chat down with it.
"""
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import threading
import time

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Vte", "2.91")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango, Vte
import controls
import firststart
from client import SOCKET
import workspace
from workspace import Rejected, STATE

HERE = Path(__file__).resolve().parent
# Written by the start-up rollback (initramfs) when the system was restored from a snapshot.
ROLLED_BACK = Path("/var/lib/hermes-os/rolled-back")
# Speech files, downloaded once by get-voice.sh the first time the microphone key is pressed.
VOICE_FILES = (Path("/opt/hermes/models/faster-whisper-base/model.bin"),
               Path("/opt/hermes/voices/en_US-lessac-medium.onnx"))
ROLLBACK_SEEN = Path.home() / ".local/state/hermes-os/rollback-seen"
GUIDE = HERE / "COMPONENTS.md"
TIP_PROMPT = "Build a focus mode that hides everything but the chat for 25 minutes."
# First builds offered once setup is done and Hermes is signed in. Each button sends its request.
STARTERS = (
    ("Focus mode", "Build me a focus mode: when I press F8, hide everything except this chat and the "
                   "browser, mute the sound, and show a 25-minute countdown in the top bar. F8 again "
                   "brings everything back."),
    ("New dock style", "Give me a new dock style: a frosted-glass dock floating a little above the bottom "
                       "of the screen, with large icons that grow when I point at them. Build the dock "
                       "if I don't have one."),
    ("Agent monitor", "Build me an activity monitor for development: a panel on the right that shows CPU, "
                      "memory, the busiest processes, and any running coding agents, dev servers and "
                      "builds, refreshed every few seconds."),
)
SAFE_MODE = os.environ.get("HERMES_SAFE_MODE") == "1"
MAX_REQUEST = 4 << 20
# Requests that touch Git or wait for the component host run off the GTK thread.
SLOW = {"workspace_overview", "read_workspace_file", "apply_workspace_change", "undo",
        "workspace_status", "workspace_history", "set_layout", *workspace.FIELDS}
SHORTCUTS = {"<Primary><Alt>z": "undo", "<Primary><Alt>space": "chat show", "Super_L": "chat toggle",
             "<Primary><Alt>Escape": "components pause", "XF86AudioMicMute": "voice"}


class HostProcess:
    """The component host, spoken to with JSON lines."""

    def __init__(self, on_event, on_exit):
        log = STATE / "components.log"
        if log.exists() and log.stat().st_size > 1 << 20:
            log.replace(STATE / "components.log.1")
        self.log = open(log, "ab")
        self.proc = subprocess.Popen([sys.executable, str(HERE / "components.py")], cwd=HERE,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log)
        self.on_event, self.on_exit = on_event, on_exit
        self.lock = threading.Lock()
        self.pending = {}
        self.counter = 0
        self.alive = True
        threading.Thread(target=self.read, daemon=True).start()

    def read(self):
        for line in self.proc.stdout:
            try:
                message = json.loads(line)
            except ValueError:
                continue
            waiter = self.pending.get(message.get("id"))
            if waiter:
                waiter[1] = message
                waiter[0].set()
            elif "event" in message:
                GLib.idle_add(self.on_event, message)
        self.alive = False
        for waiter in list(self.pending.values()):
            waiter[1] = {"ok": False, "host_failed": True, "problems": ["The component host stopped."]}
            waiter[0].set()
        self.proc.wait()
        self.log.close()
        GLib.idle_add(self.on_exit, self)

    def send(self, message):
        if not self.alive:
            return
        try:
            with self.lock:
                self.proc.stdin.write((json.dumps(message) + "\n").encode())
                self.proc.stdin.flush()
        except (BrokenPipeError, ValueError):
            self.alive = False

    def request(self, message, timeout=120):
        with self.lock:
            self.counter += 1
            message = dict(message, id=self.counter)
            waiter = self.pending[self.counter] = [threading.Event(), None]
        self.send(message)
        if not self.alive and not waiter[0].is_set():
            waiter[1] = {"ok": False, "host_failed": True, "problems": ["The component host is not running."]}
        elif not waiter[0].wait(timeout):
            waiter[1] = {"ok": False, "host_failed": True,
                         "problems": [f"The component host did not answer within {timeout} seconds."]}
        self.pending.pop(message["id"], None)
        return waiter[1]

    def stop(self):
        self.alive = False
        try:
            self.proc.stdin.close()
        except OSError:
            pass
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.proc.kill()


REGISTRAR_XML = """<node><interface name="com.canonical.AppMenu.Registrar">
<method name="RegisterWindow"><arg type="u" direction="in"/><arg type="o" direction="in"/></method>
<method name="UnregisterWindow"><arg type="u" direction="in"/></method>
<method name="GetMenuForWindow"><arg type="u" direction="in"/><arg type="s" direction="out"/>
<arg type="o" direction="out"/></method>
<method name="GetMenus"><arg type="a(uso)" direction="out"/></method>
<signal name="WindowRegistered"><arg type="u"/><arg type="s"/><arg type="o"/></signal>
<signal name="WindowUnregistered"><arg type="u"/></signal>
</interface></node>"""


class Registrar:
    """A minimal com.canonical.AppMenu.Registrar. While it is on the bus, apps hand their menus to
    the global menu bar (and hide their own when Gtk/ShellShowsMenubar is on)."""
    NAME, PATH = "com.canonical.AppMenu.Registrar", "/com/canonical/AppMenu/Registrar"

    def __init__(self):
        self.windows = {}  # window id -> (bus name, menu object path)
        self.owner = self.registration = None

    def set_active(self, active):
        if active and self.owner is None:
            bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            info = Gio.DBusNodeInfo.new_for_xml(REGISTRAR_XML).interfaces[0]
            self.registration = bus.register_object(self.PATH, info, self.call, None, None)
            self.owner = Gio.bus_own_name_on_connection(bus, self.NAME, Gio.BusNameOwnerFlags.NONE,
                                                        None, None)
        elif not active and self.owner is not None:
            Gio.bus_unown_name(self.owner)
            Gio.bus_get_sync(Gio.BusType.SESSION, None).unregister_object(self.registration)
            self.owner = self.registration = None
            self.windows.clear()

    def call(self, bus, sender, _path, _interface, method, params, invocation):
        args = params.unpack()
        if method == "RegisterWindow":
            self.windows[args[0]] = (sender, args[1])
            bus.emit_signal(None, self.PATH, self.NAME, "WindowRegistered",
                            GLib.Variant("(uso)", (args[0], sender, args[1])))
            invocation.return_value(None)
        elif method == "UnregisterWindow":
            self.windows.pop(args[0], None)
            bus.emit_signal(None, self.PATH, self.NAME, "WindowUnregistered", GLib.Variant("(u)", (args[0],)))
            invocation.return_value(None)
        elif method == "GetMenuForWindow":
            service, path = self.windows.get(args[0], ("", "/"))
            invocation.return_value(GLib.Variant("(so)", (service, path)))
        elif method == "GetMenus":
            invocation.return_value(GLib.Variant("(a(uso))", ([(w, s, o) for w, (s, o) in self.windows.items()],)))
        else:
            invocation.return_dbus_error("org.freedesktop.DBus.Error.UnknownMethod", method)


class Seat:
    def __init__(self):
        workspace.initialize()
        STATE.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.host = None
        self.host_crashes = []
        self.paused = SAFE_MODE
        self.chat_visible = True
        # Apps keep their own menu bars until a running component shows them instead. The value
        # persists in xfconf, so reset it in case the last session ended with it on.
        self.app_menus_shown = None
        self.registrar = Registrar()
        self.show_app_menus_in_bar(False)
        self.seen = None
        self.order = []
        self.shares = {}      # window id -> its slice of the app area
        self.placed = {}      # window id -> the geometry the seat last asked for
        self.stack = False    # tiles stacked vertically instead of side by side
        self.extent = 0
        self.settled = None
        self.window = Gtk.Window(title="Hermes")
        self.window.set_wmclass("hermes-chat", "HermesChat")
        self.window.set_skip_taskbar_hint(True)
        self.window.set_decorated(False)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.window.add(box)
        header = Gtk.Box(spacing=10)
        header.set_border_width(6)
        # Ellipsized, so the header never makes chat wider than its share of the screen.
        self.name = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
        header.pack_start(self.name, True, True, 0)
        self.insert = Gtk.Button(label="Insert first request")
        self.insert.set_no_show_all(True)
        self.insert.connect("clicked", self.insert_request)
        header.pack_end(self.insert, False, False, 0)
        self.insert.set_visible((STATE / "draft").exists())
        box.pack_start(header, False, False, 0)
        self.notice = Gtk.InfoBar()
        self.notice.set_no_show_all(True)
        self.notice.set_message_type(Gtk.MessageType.WARNING)
        self.notice_text = Gtk.Label(xalign=0)
        self.notice_text.set_line_wrap(True)
        self.notice.get_content_area().add(self.notice_text)
        self.notice_text.show()
        self.resume = self.notice.add_button("Resume components", 1)
        self.wifi = self.notice.add_button("Connect to Wi-Fi", 2)
        self.notice.add_button("Dismiss", Gtk.ResponseType.CLOSE)
        self.notice.connect("response", self.notice_response)
        box.pack_start(self.notice, False, False, 0)
        box.pack_start(self.starter_bar(), False, False, 0)
        self.term = Vte.Terminal()
        self.term.set_scrollback_lines(5000)
        box.pack_start(self.term, True, True, 0)
        self.window.connect("delete-event", lambda *_: True)
        self.window.connect("key-press-event", self.key)
        box.show_all()
        self.window.realize()
        self.term.spawn_sync(Vte.PtyFlags.DEFAULT, None, [str(HERE / "chat-attach")], None,
                             GLib.SpawnFlags.DEFAULT, None, None, None)
        self.apply_settings()
        self.listen()
        self.shortcuts()
        self.window.show_all()
        self.window.present()
        self.term.grab_focus()
        GLib.timeout_add(800, self.tick)
        GLib.timeout_add(150, self.watch)
        self.offline_since = time.monotonic()
        self.offline_shown = False
        GLib.timeout_add_seconds(10, self.check_network)
        self.voice_pid = None
        self.voice_download = None
        if not (STATE / "set-up").exists() and not (STATE / "welcomed").exists():
            GLib.timeout_add(600, self.first_start)
        if (STATE / "starters").exists():
            GLib.timeout_add_seconds(2, self.offer_starters)
        elif firststart.BROWSER_WISH.exists():
            # The browser chosen in setup has not arrived yet (the session restarted first): resume.
            firststart.get_browser(firststart.BROWSER_WISH.read_text().strip())
        if self.paused:
            # The session restarted the seat several times. If the newest workspace never started,
            # it is the likely cause: return to the last one that did and run it.
            rolled_back = workspace.rollback_unproven()
            if rolled_back:
                self.paused = False
                self.start_host(rolled_back, startup=True)
            else:
                self.show_notice("Safe mode: workspace components are paused after repeated start-up "
                                 "failures. Chat and apps still work.", resume=True)
        else:
            commit, _ = workspace.begin_start()
            self.start_host(commit, startup=True)
        self.refresh_notice()

    # Control socket ---------------------------------------------------------------------
    def listen(self):
        path = Path(SOCKET)
        path.unlink(missing_ok=True)
        server = socket.socket(socket.AF_UNIX)
        server.bind(str(path))
        os.chmod(path, 0o660)
        server.listen(8)
        def receive():
            while True:
                conn, _ = server.accept()
                try:
                    conn.settimeout(10)
                    data = json.loads(conn.makefile("rb").readline(MAX_REQUEST))
                    action, value = data["action"], data.get("value")
                except Exception:
                    conn.close()
                    continue
                if action in SLOW:
                    threading.Thread(target=self.handle_slow, args=(conn, action, value), daemon=True).start()
                else:
                    GLib.idle_add(self.handle, conn, action, value)
        threading.Thread(target=receive, daemon=True).start()

    @staticmethod
    def answer(conn, answer):
        try:
            conn.settimeout(10)
            conn.sendall(json.dumps(answer).encode() + b"\n")
        except OSError:
            pass
        conn.close()

    def handle(self, conn, action, value):
        try:
            if action == "chat":
                result = self.chat(value or "toggle")
            elif action == "voice":
                result = self.voice()
            elif action == "welcome":
                self.welcome()
                result = "Welcome opened."
            elif action == "open":
                controls.open_app(value)
                result = f"Opened {value}."
            elif action == "open_location":
                controls.open_location(value)
                result = f"Opened {value}."
            elif action == "close":
                result = controls.close_app(value)
            elif action == "arrange":
                controls.arrange(value, after=self.arranged)
                result = "Requested side-by-side windows."
            elif action == "settings":
                result = workspace.settings()
            elif action == "components":
                result = self.components(value)
            elif action in ("set_mode", "set_taskbar"):
                raise ValueError("Cairn OS has no built-in desktop or taskbar. Build the interface the user "
                                 "wants as workspace components: call workspace_overview first.")
            else:
                raise ValueError("Unknown workspace action.")
            answer = {"result": result}
        except Exception as exc:
            answer = {"error": str(exc)}
        self.answer(conn, answer)
        return False

    def handle_slow(self, conn, action, value):
        try:
            if action == "apply_workspace_change":
                value = value if isinstance(value, dict) else {}
                result = self.change(value.get("summary"), value.get("files") or {},
                                     value.get("replacements") or [], value.get("delete") or [],
                                     bool(value.get("check_only")))
            elif action in workspace.FIELDS:
                content, message = workspace.setting_change(action, value)
                result = self.change(message, {"workspace.json": content}, [], [])
            elif action == "set_layout":
                writes, delete, message = workspace.layout_change(value)
                result = self.change(message, writes, [], delete)
            elif action == "undo":
                result = self.undo()
            elif action == "workspace_overview":
                result = self.overview()
            elif action == "read_workspace_file":
                result = workspace.read(str(value))
            elif action == "workspace_history":
                result = "\n".join(f"{c}  {d}  {s}" for c, d, s in workspace.history(int(value or 12)))
            else:
                result = self.status()
            answer = {"result": result}
        except Rejected as exc:
            answer = {"error": "Not applied. The previous workspace is still running and unchanged.\n"
                               + "\n".join("- " + p for p in exc.problems)}
        except Exception as exc:
            answer = {"error": str(exc)[:2000]}
        self.answer(conn, answer)

    # Workspace changes ------------------------------------------------------------------
    def public_settings(self, values):
        values = {k: v for k, v in values.items() if k != "format"}
        values["chatVisible"] = self.chat_visible
        return values

    def load(self, commit_or_tree, check=False):
        """Ask the host to load a commit (or candidate directory) off screen, then swap it in."""
        if self.host is None or not self.host.alive:
            return {"ok": False, "host_failed": True, "problems": ["Workspace components are paused."]}
        tree = commit_or_tree if isinstance(commit_or_tree, Path) else workspace.stage(commit_or_tree)
        try:
            return self.host.request({"op": "check" if check else "load", "tree": str(tree),
                                      "settings": self.public_settings(workspace.tree_settings(tree))})
        finally:
            if not isinstance(commit_or_tree, Path):
                shutil.rmtree(tree, ignore_errors=True)

    def change(self, summary, writes, replacements, delete, check_only=False):
        if not isinstance(writes, dict) or not isinstance(replacements, list) or not isinstance(delete, list):
            raise ValueError("files must map paths to text; replacements and delete must be lists.")
        message = " ".join(str(summary or "Workspace change").split())[:120] or "Workspace change"
        with self.lock:
            tree = workspace.stage()
            try:
                workspace.edit(tree, writes, replacements, delete)
                problems = workspace.validate(tree)
                if problems:
                    raise Rejected(problems)
                if workspace.unchanged(tree):
                    return "No change: the active workspace already has this content."
                if self.paused or self.host is None:
                    raise Rejected(["Workspace components are paused, so a change cannot be checked live. "
                                    "Resume them first (Resume components in the chat header)."])
                result = self.load(tree, check=check_only)
                if not result.get("ok"):
                    raise Rejected(result.get("problems") or ["The candidate did not load."])
                if check_only:
                    return "Check passed. Nothing changed.\n" + self.describe(result.get("components", []))
                try:
                    commit = workspace.commit(tree, message)
                except Exception:
                    self.load(workspace.rev("HEAD"))
                    raise
            finally:
                shutil.rmtree(tree, ignore_errors=True)
        GLib.idle_add(self.applied)
        return (f"Accepted and live as commit {commit[:7]}: {message}\n"
                + self.describe(result.get("components", []))
                + "\nIf the user says “undo that”, call undo_workspace_change.")

    def undo(self):
        with self.lock:
            target = workspace.undo_target()
            if target is None:
                return "Nothing to undo: this is the starting workspace."
            commit_to, title = target
            tree = workspace.stage(commit_to)
            try:
                live = not self.paused and self.host is not None
                if live:
                    result = self.load(tree)
                    if not result.get("ok") and not result.get("host_failed"):
                        raise Rejected(result.get("problems") or ["The earlier workspace did not load."])
                new = workspace.commit(tree, f"Restore {commit_to}: undo “{title}”")
            finally:
                shutil.rmtree(tree, ignore_errors=True)
        GLib.idle_add(self.applied)
        return (f"Undid “{title}”. The workspace from {commit_to[:7]} is live again as commit "
                f"{(new or workspace.rev('HEAD'))[:7]}.")

    def applied(self):
        self.apply_settings()
        self.refresh_notice()
        return False

    @staticmethod
    def describe(components):
        lines = []
        for c in components:
            g = c.get("geometry") or {}
            lines.append(f"- {c['name']}: {c['placement']} at {g.get('x')},{g.get('y')} "
                         f"{g.get('w')}x{g.get('h')}, {c['state']}. Shows: “{c.get('rendered_text', '')[:300]}”")
            for e in c.get("errors", []):
                lines.append(f"    error: {e.get('message')} {e.get('source', '')}:{e.get('line', '')}")
            for m in c.get("console", [])[-4:]:
                lines.append(f"    console.{m['level']}: {m['text'][:200]}")
        return "Components:\n" + ("\n".join(lines) if lines else "- none")

    def overview(self):
        head = workspace.rev("HEAD")
        listing = "\n".join(f"- {path} ({size} bytes)" for path, size in workspace.files())
        recent = "\n".join(f"- {c} {s}" for c, _, s in workspace.history(6))
        text = [GUIDE.read_text(), "## Current workspace",
                f"Active commit {head[:7]}: {workspace.subject(head)}",
                "Settings (workspace.json): " + json.dumps(workspace.settings()), "Files:", listing,
                "Recent changes:", recent]
        if workspace.notice():
            text.append("Notice shown to the user: " + workspace.notice())
        if self.paused:
            text.append("Components are paused (safe mode).")
        return "\n".join(text)

    def status(self):
        lines = [f"Active commit {workspace.rev('HEAD')[:7]}: {workspace.subject('HEAD')}",
                 f"Chat: {'visible' if self.chat_visible else 'hidden'}, side {workspace.settings()['chat_side']}"]
        if self.paused or self.host is None or not self.host.alive:
            lines.append("Workspace components are not running (paused or stopped).")
        else:
            report = self.host.request({"op": "report"}, timeout=30)
            focus = report.get("focus") or {}
            lines.append(f"Focused app: {focus.get('name')} “{focus.get('title')}” (window {focus.get('id')})"
                         if focus.get("id") else "Focused app: none")
            menus = report.get("menus") or {}
            if focus.get("id"):
                lines.append("Its exported menus: " + (", ".join(m["label"] for m in menus.get("menus", []))
                                                      if menus.get("available") else menus.get("reason", "unknown")))
            for w in report.get("windows", []):
                lines.append(f"Window {w['id']}: {w['name']} “{w['title']}”" + (" (focused)" if w.get("focused") else ""))
            lines.append(self.describe(report.get("components", [])))
            lines.append("Apps' own menu bars: " + ("hidden, because a component with \"appMenus\": true shows them"
                                                   if self.app_menus_shown else "shown inside each app"))
        if workspace.notice():
            lines.append("Notice shown to the user: " + workspace.notice())
        return "\n".join(lines)

    # Component host supervision ---------------------------------------------------------
    def start_host(self, commit, startup=False):
        self.host = HostProcess(self.host_event, self.host_exited)
        def work():
            with self.lock:
                result = self.load(commit)
                if result.get("ok"):
                    if startup:
                        workspace.confirm_start(commit)
                elif startup and not result.get("host_failed"):
                    new = workspace.failed_start(commit, result.get("problems") or [])
                    if new and self.load(new).get("ok"):
                        workspace.confirm_start(new)
            GLib.idle_add(self.applied)
        threading.Thread(target=work, daemon=True).start()

    def show_app_menus_in_bar(self, shown):
        """appmenu-gtk-module hides each app's own menu bar while Gtk/ShellShowsMenubar is on."""
        shown = bool(shown)
        if shown == self.app_menus_shown:
            return
        # The module hides menu bars only while a global-menu registrar is on the bus. The packaged
        # registrar exits when idle, so the seat provides it, and only while menus are shown.
        try:
            self.registrar.set_active(shown)
        except GLib.Error as error:
            print(f"global menu registrar: {error.message}", file=sys.stderr)
            shown = False
        self.app_menus_shown = shown
        subprocess.run(["xfconf-query", "-c", "xsettings", "-p", "/Gtk/ShellShowsMenubar",
                        "-n", "-t", "bool", "-s", "true" if shown else "false"], check=False)

    def host_event(self, message):
        if message.get("event") == "app-menus":
            self.show_app_menus_in_bar(message.get("shown"))
        elif message.get("event") in ("layout", "component-failed"):
            self.seen = None
        elif message.get("event") == "fatal":
            self.fatal = message.get("text", "")
        return False

    def host_exited(self, host):
        if host is not self.host:
            return False
        self.host = None
        self.show_app_menus_in_bar(False)
        if getattr(self, "fatal", None):
            self.paused = True
            self.chat("show")
            self.show_notice("Workspace components cannot run: " + self.fatal + " Chat and apps still work.",
                             resume=True)
            self.fatal = None
            return False
        now = time.monotonic()
        self.host_crashes = [t for t in self.host_crashes if now - t < 120] + [now]
        self.seen = None
        if len(self.host_crashes) >= 3:
            self.paused = True
            self.chat("show")
            self.show_notice("Workspace components stopped after repeated crashes. Chat and apps "
                             "still work. Ask Hermes to undo the last change, then resume.", resume=True)
        else:
            GLib.timeout_add_seconds(2, lambda: self.start_host(workspace.rev("HEAD")) and False)
        return False

    def components(self, value):
        if value == "pause":
            self.paused = True
            self.show_app_menus_in_bar(False)
            host, self.host = self.host, None
            if host:
                threading.Thread(target=host.stop, daemon=True).start()
            self.chat("show")
            self.show_notice("Workspace components are paused. Chat and apps still work.", resume=True)
            return "Components paused."
        if value == "resume":
            self.paused = False
            self.host_crashes = []
            self.notice.hide()
            if self.host is None:
                self.start_host(workspace.rev("HEAD"))
            self.refresh_notice()
            return "Components resumed."
        raise ValueError("Use pause or resume.")

    # Layout -----------------------------------------------------------------------------
    def apply_settings(self):
        pref = workspace.settings()
        self.name.set_text(f'{pref["name"]}   ·   Open apps from the bar, or ask Hermes to redesign this workspace')
        theme = "Adwaita-dark" if pref["theme"] == "dark" else "Adwaita"
        subprocess.run(["xfconf-query", "-c", "xsettings", "-p", "/Net/ThemeName",
                        "-n", "-t", "string", "-s", theme], check=False)
        if self.host is not None:
            self.host.send({"op": "settings", "settings": self.public_settings(pref)})
        self.seen = None
        self.tick()

    def arranged(self, ids):
        self.order = list(ids)
        self.shares = {wid: 1.0 for wid in ids}
        self.seen = None

    def tick(self):
        try:
            self.layout()
        except Exception as error:
            # A window can close between listing it and placing it; never let that stop the timer.
            print(f"layout: {error}", file=sys.stderr)
            self.seen = None
        return True

    def layout(self):
        ids = tuple(wid for wid, _ in controls.windows())
        try:
            area = controls.workarea()
        except (StopIteration, AttributeError, subprocess.CalledProcessError):
            screen = self.window.get_screen()
            area = (0, 0, screen.get_width(), screen.get_height())
        key = (ids, len(controls.windows(toolbars=True)), area, self.chat_visible, json.dumps(workspace.settings(), sort_keys=True))
        if key != self.seen:
            self.seen = key
            self.geometry(bool(ids), area)
            self.order = [i for i in self.order if i in ids] + [i for i in ids if i not in self.order]
            average = sum(self.shares.values()) / len(self.shares) if self.shares else 1.0
            self.shares = {wid: self.shares.get(wid, average) for wid in self.order}
            if ids:
                self.retile()
            else:
                self.placed = {}

    def retile(self):
        """Lay the app windows out again, each in its share of the space beside chat."""
        self.placed, self.stack, self.extent = controls.tile(
            self.order, [self.shares[wid] for wid in self.order])
        self.settled = None

    def watch(self):
        """Follow a tile the user resizes by hand: once they let go, the other tiles reflow
        around its new size instead of leaving a gap or being overlapped."""
        try:
            self.follow()
        except Exception as error:
            print(f"tiles: {error}", file=sys.stderr)
            self.settled = None
        return True

    def follow(self):
        if not self.placed:
            return True
        ids = [wid for wid in self.order if wid in self.placed]
        found = controls.geometries(ids)
        dragged = [wid for wid in ids if wid in found and
                   any(abs(found[wid][i] - self.placed[wid][i]) > 6 for i in (2, 3))]
        if dragged and os.path.exists("/tmp/seat-tiler.debug"):
            with open("/tmp/seat-tiler.log", "a") as log:
                log.write("dragged=%s found=%s placed=%s stack=%s extent=%s settled=%s\n"
                          % (dragged, found, self.placed, self.stack, self.extent, self.settled))
        if not dragged:
            self.settled = None
            return True
        if found != self.settled:
            self.settled = found  # the pointer is still moving; wait for the window to come to rest
            return True
        self.settled = None
        self.reflow(found, dragged)
        return True

    def reflow(self, found, dragged=()):
        """Keep the tile the user resized at the size they gave it and give the space that is
        left to the other tiles, so nothing overlaps and no gap is left beside chat."""
        ids = [wid for wid in self.order if wid in found]
        if not ids or len(ids) != len(self.order):
            return
        gap = 40 if self.stack else 12
        axis = 3 if self.stack else 2
        extent = self.extent or 1
        pinned = [wid for wid in dragged if wid in ids] or ids[:1]
        shares = {}
        used = 0.0
        for wid in pinned:
            share = max(0.05, min(0.9 / len(pinned), (found[wid][axis] + gap) / extent))
            shares[wid] = share
            used += share
        rest = max(0.05, 1.0 - used)
        others = [wid for wid in ids if wid not in shares]
        weight = {wid: max(1.0, found[wid][axis] + gap) for wid in others}
        total = sum(weight.values()) or 1.0
        for wid in others:
            shares[wid] = rest * weight[wid] / total
        if os.path.exists("/tmp/seat-tiler.debug"):
            with open("/tmp/seat-tiler.log", "a") as log:
                log.write("reflow pinned=%s shares=%s found=%s\n" % (pinned, shares, found))
        self.shares = shares
        self.retile()

    def geometry(self, has_apps, area):
        x, y, width, height = area
        pref = workspace.settings()
        controls.chat_side = pref["chat_side"]
        if not self.chat_visible:
            controls.chat_width = 0
            return
        if has_apps or pref["chat_idle"] == "side":
            pane = max(320, min(width - 320, width * pref["chat_width"] // 100))
            left = x if pref["chat_side"] == "left" else x + width - pane
            rect = (left, y, pane, height)
            controls.chat_width = pane
        else:
            rect = (x, y, width, height)
            controls.chat_width = 0
        self.window.resize(rect[2], rect[3])
        self.window.move(rect[0], rect[1])
        gdk = self.window.get_window()
        if gdk is not None:
            gdk.move_resize(*rect)

    def chat(self, action):
        if action not in ("show", "hide", "toggle"):
            raise ValueError("Use show, hide or toggle.")
        visible = {"show": True, "hide": False, "toggle": not self.chat_visible}[action]
        if not visible and (self.paused or self.host is None):
            visible = True
        self.chat_visible = visible
        if visible:
            self.window.show()
            self.window.present()
            self.term.grab_focus()
        else:
            self.window.hide()
        self.seen = None
        if self.host is not None:
            self.host.send({"op": "settings", "settings": self.public_settings(workspace.settings())})
        self.tick()
        return "Chat shown." if visible else "Chat hidden. Press the Windows key (or Ctrl+Alt+Space) to show it again."

    def voice(self):
        """The microphone key (F4 on a ThinkPad), from anywhere: show the chat and start or stop a
        voice recording. Voice mode is turned on once for each start of Hermes; Ctrl+B is its record
        key."""
        self.chat("show")
        if not all(path.exists() for path in VOICE_FILES):
            return self.get_voice()
        found = subprocess.run(["pgrep", "-n", "-u", str(os.getuid()), "-f", "bin/hermes chat"],
                               capture_output=True, text=True)
        pid = found.stdout.strip()
        if pid and pid != self.voice_pid:
            self.voice_pid = pid
            self.term.feed_child(b"/voice on\r")
            GLib.timeout_add(1500, lambda: self.term.feed_child(b"\x02") and False)
        else:
            self.term.feed_child(b"\x02")
        return "Voice recording started or stopped."

    def get_voice(self):
        """First press of the microphone key: download the speech files once (about 200 MB)."""
        if self.voice_download is not None:
            self.show_notice("Still getting voice ready (a one-time download of about 200 MB).")
            return "The voice files are still downloading."
        if not firststart.online():
            self.show_notice("Voice needs a one-time download of about 200 MB. Connect to the internet, "
                             "then press the microphone key again.", wifi=True)
            return "Voice needs a one-time download; the computer is offline."
        self.show_notice("Getting voice ready: a one-time download of about 200 MB. After this, voice "
                         "works offline.")
        self.voice_download = subprocess.Popen(["sh", str(HERE / "get-voice.sh")], start_new_session=True,
                                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                               stderr=subprocess.DEVNULL)
        threading.Thread(target=lambda: GLib.idle_add(self.voice_ready, self.voice_download.wait()),
                         daemon=True).start()
        return "Downloading the voice files (one time)."

    def voice_ready(self, code):
        self.voice_download = None
        if code == 0 and all(path.exists() for path in VOICE_FILES):
            self.show_notice("Voice is ready. Press the microphone key to talk.")
        else:
            self.show_notice("Could not download the voice files. Check the internet connection, then "
                             "press the microphone key to try again.", wifi=not firststart.online())
        return False

    # Notices, shortcuts and first use ---------------------------------------------------
    def show_notice(self, text, resume=False, wifi=False):
        self.notice_text.set_text(text)
        self.resume.set_visible(resume)
        self.wifi.set_visible(wifi)
        self.offline_shown = wifi
        self.notice.show()

    def system_rollback(self):
        """The start-up snapshot number the system was restored from, if the user has not seen it yet."""
        try:
            restored = ROLLED_BACK.read_text().strip()
            return None if ROLLBACK_SEEN.read_text().strip() == restored else restored
        except FileNotFoundError:
            return ROLLED_BACK.exists() and ROLLED_BACK.read_text().strip() or None

    def refresh_notice(self):
        if self.system_rollback():
            self.show_notice("The computer did not finish starting last time, so Cairn OS restored the "
                             "system as it was when it last started normally. Your files were not changed. "
                             "Ask Hermes what was undone.")
            return False
        text = workspace.notice()
        if text and not self.paused:
            self.show_notice(text)
        return False

    def check_network(self):
        """Ask about Wi-Fi only when there is no connection, and without blocking anything."""
        online = subprocess.run(["ip", "route", "show", "default"], capture_output=True,
                                text=True).stdout.strip() != ""
        if online:
            self.offline_since = None
            if self.offline_shown:
                self.notice.hide()
                self.offline_shown = False
        elif self.offline_since is None:
            self.offline_since = time.monotonic()
        elif (time.monotonic() - self.offline_since > 30 and not self.offline_shown
              and not self.notice.get_visible()):
            self.show_notice("This computer is not connected to the internet, so Hermes cannot answer yet.",
                             wifi=True)
        return True

    def notice_response(self, _bar, response):
        if response == 1:
            self.components("resume")
            return
        if response == 2:
            controls.open_location("wifi")
            return
        restored = self.system_rollback()
        if restored:
            ROLLBACK_SEEN.parent.mkdir(parents=True, exist_ok=True)
            ROLLBACK_SEEN.write_text(restored)
        elif self.offline_shown:
            self.offline_since = float("inf")  # not again until the computer has been online
        else:
            workspace.clear_notice()
        self.offline_shown = False
        self.notice.hide()
        self.refresh_notice()

    def shortcuts(self):
        channel = ["xfconf-query", "-c", "xfce4-keyboard-shortcuts"]
        for keys, command in SHORTCUTS.items():
            subprocess.run(channel + ["-p", f"/commands/custom/{keys}", "-n", "-t", "string",
                                      "-s", f"{HERE / 'client.py'} {command}"], check=False)
        subprocess.run(channel + ["-p", "/commands/custom/override", "-n", "-t", "bool", "-s", "true"],
                       check=False)

    def insert_request(self, *_):
        path = STATE / "draft"
        if path.exists():
            self.term.feed_child(path.read_bytes())
            path.unlink()
        self.insert.hide()
        self.term.grab_focus()

    def key(self, _, event):
        if event.keyval in (Gdk.KEY_v, Gdk.KEY_V) and event.state & Gdk.ModifierType.CONTROL_MASK and event.state & Gdk.ModifierType.SHIFT_MASK:
            self.term.paste_clipboard()
            return True
        return False

    def starter_bar(self):
        """First-build suggestions, shown once after setup (see offer_starters)."""
        self.starters = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.starters.set_border_width(8)
        self.starters.set_no_show_all(True)
        title = Gtk.Label(xalign=0)
        title.set_markup("<b>Try your first build</b>")
        hint = Gtk.Label(xalign=0, label="Pick one and watch Hermes build it, or type your own idea below. "
                                         "Don't like the result? Say “undo that”.")
        hint.set_line_wrap(True)
        buttons = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=4,
                              column_spacing=6, row_spacing=6, homogeneous=False)
        for label, request in STARTERS:
            button = Gtk.Button(label=label)
            button.set_tooltip_text(request)
            button.connect("clicked", self.start_build, request)
            buttons.add(button)
        own = Gtk.Button(label="My own idea")
        own.connect("clicked", self.start_build, None)
        buttons.add(own)
        close = Gtk.Button(label="Not now")
        close.set_relief(Gtk.ReliefStyle.NONE)
        close.connect("clicked", self.start_build, None)
        buttons.add(close)
        for child in (title, hint, buttons):
            self.starters.pack_start(child, False, False, 0)
            child.show_all()
        return self.starters

    def signed_in(self):
        """Hermes has a model to talk to: a sign-in, or an API key in its .env (never read out)."""
        home = Path.home() / ".hermes"
        if (home / "auth.json").exists():
            return True
        try:
            lines = (home / ".env").read_text().splitlines()
        except OSError:
            return False
        return any(line.split("=", 1)[0].strip().endswith("API_KEY") and line.split("=", 1)[1].strip()
                   for line in lines if "=" in line and not line.lstrip().startswith("#"))

    def offer_starters(self):
        """Wait for the sign-in, then offer the first builds once."""
        if not (STATE / "starters").exists():
            return False
        if not self.signed_in():
            return True
        self.starters.show()
        self.chat("show")
        return False

    def start_build(self, _, request):
        (STATE / "starters").unlink(missing_ok=True)
        self.starters.hide()
        if request:
            self.term.feed_child((request + "\r").encode())
        self.term.grab_focus()

    def welcome(self):
        dialog = Gtk.Dialog(title="Welcome to Cairn OS")
        dialog.set_keep_above(True)
        dialog.set_border_width(18)
        content = dialog.get_content_area()
        content.set_spacing(12)
        name = Gtk.Entry()
        name.set_max_length(48)
        name.set_placeholder_text("Name this computer (optional)")
        content.pack_start(name, False, False, 0)
        label = Gtk.Label(label="Tell Hermes how you want this computer to work. Try “Open Files and the browser "
                                "side by side”, “Build a top bar that shows the focused app’s menus” or:")
        label.set_line_wrap(True)
        label.set_xalign(0)
        content.pack_start(label, False, False, 0)
        example = Gtk.Entry()
        example.set_text(TIP_PROMPT)
        content.pack_start(example, False, False, 0)
        dialog.add_button("Skip", Gtk.ResponseType.CANCEL)
        dialog.add_button("Try it", Gtk.ResponseType.OK)
        dialog.show_all()
        answer = dialog.run()
        text = example.get_text()
        entered = name.get_text().strip()
        dialog.destroy()
        (STATE / "welcomed").touch()
        if answer == Gtk.ResponseType.OK:
            (STATE / "draft").write_text(text)
            self.insert.show()
            self.chat("show")
        if entered:
            threading.Thread(target=self.rename, args=(entered,), daemon=True).start()
        return False

    def first_start(self):
        """Cairn OS setup on the first start (firststart.py), then Hermes's sign-in in the chat."""
        firststart.Setup(self.set_up)
        return False

    def set_up(self, name, layout=None):
        (STATE / "set-up").touch()
        (STATE / "welcomed").touch()
        (STATE / "starters").touch()
        GLib.timeout_add_seconds(2, self.offer_starters)
        # One thread, in order: each change reads the settings the previous one wrote.
        threading.Thread(target=self.first_changes, args=(name, layout), daemon=True).start()
        self.chat("show")
        if not (Path.home() / ".hermes" / "auth.json").exists():
            self.term.feed_child(b"/login\r")
        self.term.grab_focus()

    def first_changes(self, name, layout):
        if name:
            self.rename(name)
        if layout:
            try:
                writes, delete, message = workspace.layout_change(layout)
                self.change(message, writes, [], delete)
            except Exception as exc:
                print(f"layout {layout}: {exc}", file=sys.stderr)

    def rename(self, entered):
        try:
            content, message = workspace.setting_change("name_machine", entered)
            self.change(message, {"workspace.json": content}, [], [])
        except Exception:
            pass


if __name__ == "__main__":
    seat = Seat()
    Gtk.main()
