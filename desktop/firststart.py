"""Cairn OS setup, shown once on the first start: name the computer, choose its one password, pick
the time zone, connect to Wi-Fi, choose whether to add a full browser, and sign Hermes in. The
installer asks for none of this.

The password is set for the user's account and the administrator (root) with chpasswd through the
seat's passwordless sudo; it is never written anywhere else, logged, or shown to Hermes.
"""
import re
import subprocess
from pathlib import Path
import threading
import zoneinfo

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk

import controls

USER = "hermes-seat"
MIN_PASSWORD = 4
DEFAULT_ZONE = "America/New_York"
# A full browser chosen in setup. get-browser.sh installs it once online and then removes this file;
# the seat starts it again at the next start if it was interrupted.
BROWSER_WISH = Path.home() / ".local/state/hermes-workspace/browser-wanted"
GET_BROWSER = Path(__file__).with_name("get-browser.sh")
LAYOUTS = (
    ("familiar", "Familiar", "A dock with your apps along the bottom, a top bar with the clock, Wi-Fi "
     "and battery. The chat sits at the side; the Windows key opens and closes it."),
    ("minimal", "Minimal", "Just the chat, full screen, and a slim top bar. Everything else, you build "
     "by asking Hermes."),
)
BROWSERS = (
    ("none", "No, the built-in browser is enough", "Cairn Web handles sign-ins, docs and searches."),
    ("chromium", "Chromium", "The open-source browser Chrome is built from. Chrome extensions work."),
    ("chrome", "Google Chrome", "Downloaded from Google, and kept up to date by Google."),
    ("firefox", "Firefox", "Mozilla's browser."),
)


def get_browser(choice):
    """Install a full browser in the background (waits until the computer is online)."""
    BROWSER_WISH.parent.mkdir(parents=True, exist_ok=True)
    BROWSER_WISH.write_text(choice + "\n")
    subprocess.Popen(["sh", str(GET_BROWSER), choice, str(BROWSER_WISH)], start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def time_zones():
    """{region: [city, ...]} from the system's time zone data, e.g. America -> [Chicago, New_York]."""
    zones = {}
    for name in zoneinfo.available_timezones():
        if "/" in name and not name.startswith(("Etc/", "SystemV/", "posix/", "right/")):
            region, city = name.split("/", 1)
            zones.setdefault(region, []).append(city)
    return {region: sorted(cities) for region, cities in sorted(zones.items())}


def set_time_zone(zone):
    subprocess.run(["sudo", "-n", "timedatectl", "set-timezone", zone], capture_output=True)


def has_password(user=USER):
    """True when the account already has a usable password (passwd -S status P)."""
    done = subprocess.run(["sudo", "-n", "passwd", "-S", user], capture_output=True, text=True)
    fields = done.stdout.split()
    return len(fields) > 1 and fields[1] == "P"


def set_password(password):
    """The one password, for the user's account and for root. Returns an error text or None."""
    if "\n" in password:
        return "The password cannot contain a line break."
    lines = f"{USER}:{password}\nroot:{password}\n"
    done = subprocess.run(["sudo", "-n", "chpasswd"], input=lines, capture_output=True, text=True)
    return None if done.returncode == 0 else "The password could not be set. Try again."


def host_name(name):
    """A valid host name from what the user typed: 'Alex's Laptop' -> 'alexs-laptop'."""
    slug = re.sub(r"[^a-z0-9-]+", "-", name.lower().replace("'", "")).strip("-")[:63].strip("-")
    return slug or "cairn"


def set_host_name(slug):
    subprocess.run(["sudo", "-n", "hostnamectl", "set-hostname", slug], capture_output=True)
    subprocess.run(["sudo", "-n", "sed", "-i", rf"s/^127\.0\.1\.1\s.*/127.0.1.1\t{slug}/", "/etc/hosts"],
                   capture_output=True)


def online():
    return subprocess.run(["ip", "route", "show", "default"], capture_output=True,
                          text=True).stdout.strip() != ""


def text(markup):
    label = Gtk.Label(xalign=0)
    label.set_markup(markup)
    label.set_line_wrap(True)
    label.set_max_width_chars(60)
    return label


def page(*widgets):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
    box.set_border_width(24)
    for widget in widgets:
        box.pack_start(widget, False, False, 0)
    return box


class Setup:
    """The setup window. on_done(name, layout) runs once it is finished, with the name the user gave
    and the layout they chose."""

    def __init__(self, on_done):
        self.on_done = on_done
        self.done = False
        self.needs_password = not has_password()
        self.window = Gtk.Assistant(title="Set up Cairn OS")
        self.window.set_keep_above(True)
        self.window.set_position(Gtk.WindowPosition.CENTER_ALWAYS)
        self.window.set_default_size(620, 440)
        self.window.connect("delete-event", lambda *_: True)  # finished, not closed halfway
        self.window.connect("cancel", self.cancel)
        self.window.connect("close", self.finish)
        self.window.connect("prepare", self.prepare)

        # 1. Welcome and name
        self.name = Gtk.Entry(placeholder_text="For example: Alex's laptop")
        self.name.set_max_length(48)
        welcome = page(text("<big><b>Welcome to Cairn OS</b></big>"),
                       text("Hermes, the assistant built into this computer, does what you ask: open "
                            "apps, change settings, install software or redesign the screen. A few "
                            "questions first."),
                       text("<b>What should this computer be called?</b>"), self.name)
        self.add(welcome, "Welcome", Gtk.AssistantPageType.INTRO, True)

        # 2. The one password
        if self.needs_password:
            self.first = Gtk.Entry(visibility=False, placeholder_text="Password")
            self.second = Gtk.Entry(visibility=False, placeholder_text="The same password again")
            self.problem = text("")
            for entry in (self.first, self.second):
                entry.connect("changed", self.check_password)
            self.password_page = page(
                text("<big><b>Choose a password</b></big>"),
                text("One password for this computer. You need it only for the text screen "
                     "(Ctrl+Alt+F2) and administrator commands. Hermes never sees it."),
                self.first, self.second, self.problem)
            self.add(self.password_page, "Password", Gtk.AssistantPageType.CONTENT, False)

        # 3. Time zone
        self.zones = time_zones()
        self.region = Gtk.ComboBoxText()
        self.city = Gtk.ComboBoxText()
        for region in self.zones:
            self.region.append(region, region)
        self.region.connect("changed", self.fill_cities)
        region, city = DEFAULT_ZONE.split("/", 1)
        self.region.set_active_id(region if region in self.zones else next(iter(self.zones)))
        self.city.set_active_id(city)
        chooser = Gtk.Box(spacing=10)
        chooser.pack_start(self.region, False, False, 0)
        chooser.pack_start(self.city, True, True, 0)
        self.add(page(text("<big><b>Time zone</b></big>"),
                      text("Pick the region and the city nearest to you, for the clock."), chooser),
                 "Time zone", Gtk.AssistantPageType.CONTENT, True)

        # 4. Wi-Fi
        self.network = text("")
        choose = Gtk.Button(label="Choose a Wi-Fi network")
        choose.set_halign(Gtk.Align.START)
        choose.connect("clicked", lambda *_: controls.open_location("wifi"))
        self.add(page(text("<big><b>Connect to the internet</b></big>"),
                      text("Hermes needs the internet to answer."), self.network, choose),
                 "Wi-Fi", Gtk.AssistantPageType.CONTENT, True)

        # 5. Layout
        self.layout_buttons = {}
        group = None
        options = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        for key, label, detail in LAYOUTS:
            group = Gtk.RadioButton.new_with_label_from_widget(group, label)
            self.layout_buttons[key] = group
            row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            row.pack_start(group, False, False, 0)
            hint = text(f"<small>{detail}</small>")
            hint.set_margin_start(26)
            row.pack_start(hint, False, False, 0)
            options.pack_start(row, False, False, 0)
        self.add(page(text("<big><b>How should your screen look?</b></big>"), options,
                      text("You can switch any time: ask Hermes to \u201cswitch to the Minimal layout\u201d "
                           "or \u201cswitch to the Familiar layout\u201d.")),
                 "Layout", Gtk.AssistantPageType.CONTENT, True)

        # 6. A full browser
        self.browser_buttons = {}
        group = None
        choices = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for key, label, detail in BROWSERS:
            group = Gtk.RadioButton.new_with_label_from_widget(group, label)
            group.set_tooltip_text(detail)
            self.browser_buttons[key] = group
            row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            row.pack_start(group, False, False, 0)
            hint = text(f"<small>{detail}</small>")
            hint.set_margin_start(26)
            row.pack_start(hint, False, False, 0)
            choices.pack_start(row, False, False, 0)
        self.add(page(text("<big><b>A full browser?</b></big>"),
                      text("Cairn OS has a small built-in browser, Cairn Web. For video calls, "
                           "extensions or heavy web apps, add a full browser. It downloads in the "
                           "background once you are online (about 100 MB). You can also ask Hermes "
                           "for one later."), choices),
                 "Browser", Gtk.AssistantPageType.CONTENT, True)

        # 7. Good to know
        self.add(page(text("<big><b>Good to know</b></big>"),
                      text("<b>You can't break it.</b> Every change Hermes makes can be undone: ask "
                           "Hermes, or use History. If a change ever stops this computer from "
                           "starting, Cairn OS puts back the last start that worked, on its own."),
                      text("<b>Keep what you like with stock.</b> Changes stay on this computer, but "
                           "only changes saved to stock go into future installs and saved builds. "
                           "Hermes asks after it builds something new, or you can type <b>/stock</b>. "
                           "<b>/save-build</b> copies your whole setup to a USB stick."),
                      text("<b>Hermes is only as good as its model.</b> Building apps and changing the "
                           "system takes a capable model. Cheap or free models often build things that "
                           "don't work or don't follow instructions. You pick the model when you sign "
                           "in, and can change it later with <b>/model</b>.")),
                 "Good to know", Gtk.AssistantPageType.CONTENT, True)

        # 8. Ready
        ready = page(text("<big><b>Ready</b></big>"),
                     text("Next, the chat asks you to sign Hermes in. After that, just ask for what you "
                          "want."),
                     text("• The <b>Windows key</b> opens and closes the chat from anywhere.\n"
                          "• Press the <b>microphone key (F4)</b> to talk; press it again to stop. "
                          "Hermes answers out loud. The first press downloads the voice files once "
                          "(about 200 MB).\n"
                          "• Every change can be undone: ask Hermes, or use History."))
        self.add(ready, "Ready", Gtk.AssistantPageType.SUMMARY, True)

        GLib.timeout_add_seconds(2, self.refresh_network)
        self.refresh_network()
        self.window.show_all()
        self.window.present()

    def add(self, widget, title, kind, complete):
        self.window.append_page(widget)
        self.window.set_page_title(widget, title)
        self.window.set_page_type(widget, kind)
        self.window.set_page_complete(widget, complete)

    def fill_cities(self, *_):
        self.city.remove_all()
        for city in self.zones.get(self.region.get_active_id(), []):
            self.city.append(city, city.replace("_", " "))
        self.city.set_active(0)

    def zone(self):
        region, city = self.region.get_active_id(), self.city.get_active_id()
        return f"{region}/{city}" if region and city else None

    def check_password(self, *_):
        first, second = self.first.get_text(), self.second.get_text()
        if len(first) < MIN_PASSWORD:
            problem = f"At least {MIN_PASSWORD} characters." if first else ""
        elif second and first != second:
            problem = "The two passwords are different."
        else:
            problem = ""
        self.problem.set_text(problem)
        self.window.set_page_complete(self.password_page,
                                      len(first) >= MIN_PASSWORD and first == second)

    def cancel(self, *_):
        """Everything but the password can be skipped."""
        if self.needs_password:
            self.window.set_current_page(self.page_number(self.password_page))
            self.problem.set_text("Choose a password first; everything else can be skipped.")
            return
        self.finish()

    def page_number(self, widget):
        return next(n for n in range(self.window.get_n_pages()) if self.window.get_nth_page(n) is widget)

    def prepare(self, _assistant, current):
        if not self.needs_password or current is self.password_page:
            return
        if not self.first.get_text():
            # Never past the password page without one (the Finish button jumps ahead).
            if self.page_number(current) > self.page_number(self.password_page):
                GLib.idle_add(self.window.set_current_page, self.page_number(self.password_page))
            return
        # Leaving the password page: set it now, so a later crash cannot leave the computer without one.
        error = set_password(self.first.get_text())
        if error:
            self.problem.set_text(error)
            GLib.idle_add(self.window.set_current_page, self.page_number(self.password_page))
            return
        self.needs_password = False
        for entry in (self.first, self.second):
            entry.set_text("")

    def layout(self):
        return next(key for key, button in self.layout_buttons.items() if button.get_active())

    def browser(self):
        return next(key for key, button in self.browser_buttons.items() if button.get_active())

    def refresh_network(self):
        if self.done:
            return False
        self.network.set_markup("<b>Connected.</b>" if online() else
                                "Not connected yet. Choose a network, or skip this and connect later.")
        return True

    def finish(self, *_):
        if self.done:
            return
        self.done = True
        name = self.name.get_text().strip()
        zone = self.zone()
        browser = self.browser()
        layout = self.layout()
        self.window.destroy()
        if browser != "none":
            get_browser(browser)
        if zone:
            threading.Thread(target=set_time_zone, args=(zone,), daemon=True).start()
        if name:
            threading.Thread(target=set_host_name, args=(host_name(name),), daemon=True).start()
        self.on_done(name, layout)
