#!/usr/bin/env python3
"""Cairn Web: the small browser built into Cairn OS.

It uses WebKitGTK, the web engine the workspace already runs on, so it adds almost nothing to the
system. It covers sign-ins (Hermes /login, Wi-Fi login pages), reading docs and quick searches. A
full browser (Chromium, Google Chrome, Firefox) is downloaded only if the user asks for one.

    cairn-web [ADDRESS-OR-SEARCH ...]

A second call opens its pages in the browser that is already running.
"""
import re
import sys
import urllib.parse
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gdk, Gio, GLib, Gtk, WebKit2  # noqa: E402

APP_ID = "os.cairn.Web"
SEARCH = "https://duckduckgo.com/?q="
DATA = Path(GLib.get_user_data_dir()) / "cairn-web"
CACHE = Path(GLib.get_user_cache_dir()) / "cairn-web"
DOWNLOADS = Path(GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD) or Path.home() / "Downloads")
START = """<!doctype html><meta charset="utf-8"><title>Cairn Web</title>
<style>body{font:15px/1.5 sans-serif;color:#333;max-width:34em;margin:12vh auto;padding:0 1em}
h1{font-size:22px;margin:0 0 .4em}p{margin:.6em 0}</style>
<h1>Cairn Web</h1>
<p>The small browser built into Cairn OS. Type an address or a search above.</p>
<p>For video calls, extensions or heavy web apps, use a full browser: ask Hermes to install
Chromium, Google Chrome or Firefox.</p>"""


def address(text):
    """What the user typed, as a URL: an address as it is, otherwise a web search."""
    text = text.strip()
    if not text:
        return None
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", text) and not re.match(r"^[^/:]+:\d+(/|$)", text):
        return text  # has a scheme: https:, file:, about:
    if text.startswith("/"):
        return Path(text).as_uri()
    if " " not in text and re.match(r"^(localhost|[\w-]+(\.[\w-]+)+|\d+\.\d+\.\d+\.\d+)(:\d+)?(/.*)?$", text):
        local = text.startswith(("localhost", "127.", "192.168.", "10.")) or text.split("/")[0].endswith(".local")
        return ("http://" if local else "https://") + text
    return SEARCH + urllib.parse.quote_plus(text)


class Browser(Gtk.ApplicationWindow):
    def __init__(self, app, view=None):
        super().__init__(application=app, title="Cairn Web")
        self.set_wmclass("cairn-web", "CairnWeb")
        self.set_default_size(1100, 760)
        self.app = app
        self.view = view or WebKit2.WebView.new_with_context(app.context)
        settings = self.view.get_settings()
        settings.set_enable_developer_extras(True)
        settings.set_enable_smooth_scrolling(True)

        def button(icon, tip, action):
            b = Gtk.Button.new_from_icon_name(icon, Gtk.IconSize.BUTTON)
            b.set_tooltip_text(tip)
            b.set_relief(Gtk.ReliefStyle.NONE)
            b.connect("clicked", lambda *_: action())
            return b

        self.back = button("go-previous-symbolic", "Back (Alt+Left)", self.view.go_back)
        self.forward = button("go-next-symbolic", "Forward (Alt+Right)", self.view.go_forward)
        self.reload = button("view-refresh-symbolic", "Reload (Ctrl+R)", self.reload_or_stop)
        self.entry = Gtk.Entry(placeholder_text="Address or search")
        self.entry.connect("activate", lambda *_: self.go(self.entry.get_text()))
        self.status = Gtk.Label()
        self.status.get_style_context().add_class("dim-label")
        bar = Gtk.Box(spacing=2, margin=4)
        for widget in (self.back, self.forward, self.reload):
            bar.pack_start(widget, False, False, 0)
        bar.pack_start(self.entry, True, True, 4)
        bar.pack_start(self.status, False, False, 4)

        self.find = Gtk.SearchEntry(placeholder_text="Find on page")
        self.find.connect("search-changed", self.search)
        self.find.connect("activate", lambda *_: self.view.get_find_controller().search_next())
        self.find.connect("stop-search", lambda *_: self.close_find())
        self.finder = Gtk.Revealer(child=self.find)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.pack_start(bar, False, False, 0)
        box.pack_start(self.finder, False, False, 0)
        box.pack_start(self.view, True, True, 0)
        self.add(box)

        self.view.connect("notify::uri", self.show_uri)
        self.view.connect("notify::title", self.show_title)
        self.view.connect("notify::estimated-load-progress", self.show_progress)
        self.view.connect("load-changed", self.loaded)
        self.view.connect("create", self.new_window)
        self.view.connect("permission-request", self.permission)
        self.view.connect("decide-policy", self.policy)
        self.view.connect("close", lambda *_: self.destroy())
        self.connect("key-press-event", self.key)
        self.show_all()

    # Navigation ------------------------------------------------------------------------------
    def go(self, text):
        url = address(text)
        if url:
            self.view.load_uri(url)
            self.view.grab_focus()

    def start_page(self):
        self.view.load_html(START, "about:blank")
        self.entry.grab_focus()

    def reload_or_stop(self):
        if self.view.is_loading():
            self.view.stop_loading()
        else:
            self.view.reload()

    def show_uri(self, *_):
        uri = self.view.get_uri() or ""
        if not self.entry.has_focus():
            self.entry.set_text("" if uri == "about:blank" else uri)

    def show_title(self, *_):
        title = self.view.get_title()
        self.set_title(f"{title} - Cairn Web" if title else "Cairn Web")

    def show_progress(self, *_):
        progress = self.view.get_estimated_load_progress()
        self.entry.set_progress_fraction(0 if progress >= 1 else progress)

    def loaded(self, *_):
        self.back.set_sensitive(self.view.can_go_back())
        self.forward.set_sensitive(self.view.can_go_forward())
        loading = self.view.is_loading()
        self.reload.set_image(Gtk.Image.new_from_icon_name(
            "process-stop-symbolic" if loading else "view-refresh-symbolic", Gtk.IconSize.BUTTON))

    def new_window(self, view, _action):
        """Links that open a new window, and pop-up sign-in windows."""
        related = WebKit2.WebView.new_with_related_view(view)
        Browser(self.app, related)
        return related

    def policy(self, _view, decision, kind):
        """Save files the browser cannot show (and attachments) to Downloads instead of ignoring them."""
        if kind != WebKit2.PolicyDecisionType.RESPONSE:
            return False
        response = decision.get_response()
        headers = response.get_http_headers()
        disposition = (headers.get_one("Content-Disposition") or "") if headers else ""
        if not decision.is_mime_type_supported() or disposition.lower().startswith("attachment"):
            decision.download()
            return True
        return False

    def permission(self, _view, request):
        # No camera, microphone, location or notifications here: that is what a full browser is for.
        request.deny()
        return True

    # Find on page ----------------------------------------------------------------------------
    def search(self, *_):
        text = self.find.get_text()
        controller = self.view.get_find_controller()
        if text:
            options = WebKit2.FindOptions.CASE_INSENSITIVE | WebKit2.FindOptions.WRAP_AROUND
            controller.search(text, options, 1000)
        else:
            controller.search_finish()

    def close_find(self):
        self.view.get_find_controller().search_finish()
        self.finder.set_reveal_child(False)
        self.view.grab_focus()

    # Keys ------------------------------------------------------------------------------------
    def key(self, _window, event):
        ctrl = event.state & Gdk.ModifierType.CONTROL_MASK
        alt = event.state & Gdk.ModifierType.MOD1_MASK
        name = Gdk.keyval_name(event.keyval) or ""
        if ctrl and name in ("l", "L"):
            self.entry.grab_focus()
        elif (ctrl and name in ("r", "R")) or name == "F5":
            self.view.reload()
        elif ctrl and name in ("f", "F"):
            self.finder.set_reveal_child(True)
            self.find.grab_focus()
        elif ctrl and name in ("w", "W"):
            self.destroy()
        elif ctrl and name in ("n", "N", "t", "T"):
            Browser(self.app).start_page()
        elif ctrl and name in ("plus", "equal", "KP_Add"):
            self.view.set_zoom_level(min(self.view.get_zoom_level() + 0.1, 3))
        elif ctrl and name in ("minus", "KP_Subtract"):
            self.view.set_zoom_level(max(self.view.get_zoom_level() - 0.1, 0.3))
        elif ctrl and name == "0":
            self.view.set_zoom_level(1)
        elif alt and name == "Left":
            self.view.go_back()
        elif alt and name == "Right":
            self.view.go_forward()
        elif name == "Escape" and self.entry.has_focus():
            self.show_uri()
            self.view.grab_focus()
        else:
            return False
        return True

    def say(self, text):
        self.status.set_text(text)
        GLib.timeout_add_seconds(6, lambda: (self.status.get_text() == text and self.status.set_text(""), False)[1])


class Web(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.context = None

    def do_startup(self):
        Gtk.Application.do_startup(self)
        DATA.mkdir(parents=True, exist_ok=True)
        CACHE.mkdir(parents=True, exist_ok=True)
        manager = WebKit2.WebsiteDataManager(base_data_directory=str(DATA), base_cache_directory=str(CACHE))
        # Sign-ins stay signed in between starts.
        manager.get_cookie_manager().set_persistent_storage(
            str(DATA / "cookies.sqlite"), WebKit2.CookiePersistentStorage.SQLITE)
        self.context = WebKit2.WebContext.new_with_website_data_manager(manager)
        self.context.connect("download-started", self.download)

    def do_command_line(self, command_line):
        pages = command_line.get_arguments()[1:]
        if not pages:
            Browser(self).start_page()
        for page in pages:
            Browser(self).go(page)
        return 0

    def download(self, _context, download):
        def destination(item, suggested):
            DOWNLOADS.mkdir(parents=True, exist_ok=True)
            name = Path(suggested or "download").name
            target = DOWNLOADS / name
            stem, suffix, n = target.stem, target.suffix, 1
            while target.exists():
                n += 1
                target = DOWNLOADS / f"{stem} ({n}){suffix}"
            item.set_destination(target.as_uri())
            item.target = target
            return True

        def finished(item):
            window = self.get_active_window()
            if window and getattr(item, "target", None):
                window.say(f"Saved {item.target.name} in Downloads")

        download.connect("decide-destination", destination)
        download.connect("finished", finished)


if __name__ == "__main__":
    GLib.set_prgname("cairn-web")
    GLib.set_application_name("Cairn Web")
    sys.exit(Web().run(sys.argv))
