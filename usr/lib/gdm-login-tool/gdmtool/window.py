# =================================================================
# =                  Author: Brad Heffernan                       =
# =================================================================
"""Main window: a live preview of the login screen and its settings."""

import json
import os
import shutil
import tempfile
import time

from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, Gtk

from . import settings

HELPER = os.environ.get("GDM_TOOL_HELPER", "/usr/lib/gdm-login-tool/apply-settings")

ACCENT_HEX = {"blue": "#3584e4", "teal": "#2190a4", "green": "#3a944a", "yellow": "#c88800",
              "orange": "#ed5b00", "red": "#e62d42", "pink": "#d56199", "purple": "#9141ac",
              "slate": "#6f8396"}
SCHEME_LABELS = [("prefer-dark", "Dark"), ("prefer-light", "Light"), ("default", "Default")]
CURSOR_SIZES = [24, 32, 48, 64, 96]


def esc(text):
    return GLib.markup_escape_text(text)


def set_scaled(picture, path, height):
    """Show an image file in picture, scaled to the given height."""
    try:
        pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, height * 6, height, True)
        picture.set_paintable(Gdk.Texture.new_for_pixbuf(pb))
        picture.set_size_request(pb.get_width(), pb.get_height())
        return True
    except GLib.Error:
        return False


def string_list(items):
    model = Gtk.StringList()
    for i in items:
        model.append(i)
    return model


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Login Screen")
        self.set_default_size(760, 860)
        self.set_size_request(360, 420)
        self.values = settings.read_current()
        self.saved = dict(self.values)
        self.auto_enable, self.auto_user = settings.read_autologin()
        self.saved_auto = (self.auto_enable, self.auto_user)
        self.users = settings.login_users()
        self.new_logo = None      # a path chosen this session, not yet applied
        self.clear_logo = False
        self.busy = False
        self.loading = True

        self.toasts = Adw.ToastOverlay()
        self.set_content(self.toasts)
        view = Adw.ToolbarView()
        self.toasts.set_child(view)
        header = Adw.HeaderBar()
        header.set_title_widget(Adw.WindowTitle(title="Login Screen",
                                                subtitle="What people see before they sign in"))
        menu = Gio.Menu()
        menu.append("About Login Screen", "app.about")
        header.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu,
                                       tooltip_text="Main menu"))
        view.add_top_bar(header)

        page = Adw.PreferencesPage()
        page.add(self.preview_group())
        page.add(self.look_group())
        page.add(self.clock_group())
        page.add(self.login_group())
        page.add(self.autologin_group())
        page.add(self.touchpad_group())
        view.set_content(page)

        bar = Gtk.ActionBar()
        self.state_label = Gtk.Label(label="No changes")
        self.state_label.add_css_class("dim-label")
        self.revert_button = Gtk.Button(label="Undo changes")
        self.revert_button.connect("clicked", self.on_revert)
        self.apply_button = Gtk.Button(label="Apply")
        self.apply_button.add_css_class("suggested-action")
        self.apply_button.add_css_class("pill")
        self.apply_button.connect("clicked", self.on_apply)
        self.spinner = Gtk.Spinner()
        bar.pack_start(self.state_label)
        bar.pack_end(self.apply_button)
        bar.pack_end(self.revert_button)
        bar.pack_end(self.spinner)
        view.add_bottom_bar(bar)

        self.loading = False
        self.refresh()

    # ------------------------------------------------------------ preview
    def preview_group(self):
        group = Adw.PreferencesGroup()
        frame = Gtk.Overlay()
        frame.add_css_class("gdm-preview")
        frame.set_size_request(-1, 260)
        self.preview_bg = Gtk.Box()
        frame.set_child(self.preview_bg)

        top = Gtk.CenterBox(valign=Gtk.Align.START, margin_top=8, margin_start=12, margin_end=12)
        self.preview_clock = Gtk.Label()
        self.preview_clock.add_css_class("preview-clock")
        top.set_center_widget(self.preview_clock)
        icons = Gtk.Box(spacing=8)
        for name in ("network-wireless-symbolic", "audio-volume-high-symbolic",
                     "system-shutdown-symbolic"):
            img = Gtk.Image.new_from_icon_name(name)
            img.add_css_class("preview-icon")
            icons.append(img)
        self.preview_power = icons
        top.set_end_widget(icons)
        frame.add_overlay(top)

        middle = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10,
                         halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        self.preview_banner = Gtk.Label(wrap=True, max_width_chars=40, justify=Gtk.Justification.CENTER)
        self.preview_banner.add_css_class("preview-banner")
        middle.append(self.preview_banner)
        self.preview_user = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        login = os.environ.get("USER", "")
        login = login if login in self.users else (self.users[0] if self.users else "")
        shown = settings.full_name(login) if login else "user"
        avatar = Adw.Avatar(size=56, text=shown,
                            show_initials=True)
        avatar.add_css_class("preview-avatar")
        self.preview_user.append(avatar)
        name = Gtk.Label(label=shown)
        name.add_css_class("preview-text")
        self.preview_user.append(name)
        middle.append(self.preview_user)
        self.preview_entry = Gtk.Label(label="Username")
        self.preview_entry.add_css_class("preview-entry")
        middle.append(self.preview_entry)
        frame.add_overlay(middle)

        self.preview_logo = Gtk.Picture(valign=Gtk.Align.END, halign=Gtk.Align.CENTER,
                                        margin_bottom=14, can_shrink=False)
        frame.add_overlay(self.preview_logo)

        clamp = Gtk.Box()
        clamp.append(frame)
        frame.set_hexpand(True)
        group.add(clamp)
        return group

    def update_preview(self):
        v = self.values
        dark = v["color-scheme"] != "prefer-light"
        for c in ("preview-dark", "preview-light"):
            self.preview_bg.get_parent().remove_css_class(c)
        self.preview_bg.get_parent().add_css_class("preview-dark" if dark else "preview-light")
        self.set_accent_css(v["accent-color"])
        now = time.localtime()
        clock = time.strftime("%H:%M" if v["clock-format"] == "24h" else "%I:%M", now)
        if v["clock-format"] != "24h":
            clock = clock.lstrip("0")
        if v["clock-show-seconds"]:
            clock += time.strftime(":%S", now)
        if v["clock-format"] != "24h":
            clock += time.strftime(" %p", now)
        if v["clock-show-weekday"]:
            clock = time.strftime("%a ", now) + clock
        self.preview_clock.set_label(clock)
        text = v["banner-message-text"].strip()
        self.preview_banner.set_visible(v["banner-message-enable"] and bool(text))
        self.preview_banner.set_label(text)
        self.preview_user.set_visible(not v["disable-user-list"])
        self.preview_entry.set_visible(v["disable-user-list"])
        self.preview_power.get_last_child().set_visible(not v["disable-restart-buttons"])
        logo = self.logo_path()
        self.preview_logo.set_visible(bool(logo) and os.path.isfile(logo)
                                      and set_scaled(self.preview_logo, logo, 40))

    def set_accent_css(self, accent):
        if not hasattr(self, "accent_css"):
            self.accent_css = Gtk.CssProvider()
            Gtk.StyleContext.add_provider_for_display(
                Gdk.Display.get_default(), self.accent_css,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
        color = ACCENT_HEX.get(accent, "#9141ac")
        css = (".preview-entry { box-shadow: inset 0 0 0 2px %s; }\n"
               ".preview-avatar > avatar { background: %s; color: #ffffff; }" % (color, color))
        if hasattr(self.accent_css, "load_from_string"):
            self.accent_css.load_from_string(css)
        else:
            self.accent_css.load_from_data(css.encode(), -1)

    # ------------------------------------------------------------ groups
    def look_group(self):
        group = Adw.PreferencesGroup(title="Look")
        self.scheme_row = Adw.ComboRow(title="Style", model=string_list([l for _, l in SCHEME_LABELS]))
        self.scheme_row.set_selected([k for k, _ in SCHEME_LABELS].index(self.values["color-scheme"]))
        self.scheme_row.connect("notify::selected", lambda r, _: self.set_value(
            "color-scheme", SCHEME_LABELS[r.get_selected()][0]))
        group.add(self.scheme_row)

        accent = Adw.ActionRow(title="Accent colour",
                               subtitle="Buttons and highlights (GNOME 47 and later)")
        box = Gtk.Box(spacing=6, valign=Gtk.Align.CENTER)
        self.accent_buttons = {}
        first = None
        for name in settings.ACCENTS:
            b = Gtk.ToggleButton(tooltip_text=name.capitalize(), valign=Gtk.Align.CENTER)
            b.add_css_class("accent-swatch")
            b.add_css_class("accent-" + name)
            if first:
                b.set_group(first)
            first = first or b
            b.connect("toggled", lambda btn, n=name: btn.get_active() and self.set_value("accent-color", n))
            self.accent_buttons[name] = b
            box.append(b)
        accent.add_suffix(box)
        group.add(accent)

        self.icon_row = self.theme_row("Icons", "icon-theme", settings.icon_themes())
        group.add(self.icon_row)
        self.cursor_row = self.theme_row("Cursor", "cursor-theme", settings.cursor_themes())
        group.add(self.cursor_row)

        sizes = CURSOR_SIZES if self.values["cursor-size"] in CURSOR_SIZES else \
            sorted(CURSOR_SIZES + [self.values["cursor-size"]])
        self.size_row = Adw.ComboRow(title="Cursor size", model=string_list([str(s) for s in sizes]))
        self.size_row.set_selected(sizes.index(self.values["cursor-size"]))
        self.size_row.connect("notify::selected", lambda r, _: self.set_value(
            "cursor-size", sizes[r.get_selected()]))
        group.add(self.size_row)

        adj = Gtk.Adjustment(lower=0.75, upper=2.0, step_increment=0.05, page_increment=0.25,
                             value=self.values["text-scaling-factor"])
        self.text_row = Adw.SpinRow(title="Text size", subtitle="1.00 is normal", adjustment=adj,
                                    digits=2)
        self.text_row.connect("notify::value", lambda r, _: self.set_value(
            "text-scaling-factor", round(r.get_value(), 2)))
        group.add(self.text_row)
        return group

    def theme_row(self, title, key, themes):
        current = self.values[key]
        if current not in themes:
            themes = sorted(themes + [current], key=str.lower)
        row = Adw.ComboRow(title=title, model=string_list(themes), enable_search=True)
        row.set_selected(themes.index(current))
        row.connect("notify::selected", lambda r, _: self.set_value(key, themes[r.get_selected()]))
        row.themes = themes
        return row

    def switch(self, title, subtitle, key):
        row = Adw.SwitchRow(title=title, subtitle=subtitle, active=self.values[key])
        row.connect("notify::active", lambda r, _: self.set_value(key, r.get_active()))
        return row

    def clock_group(self):
        group = Adw.PreferencesGroup(title="Clock")
        self.h24_row = Adw.SwitchRow(title="24-hour clock",
                                     active=self.values["clock-format"] == "24h")
        self.h24_row.connect("notify::active", lambda r, _: self.set_value(
            "clock-format", "24h" if r.get_active() else "12h"))
        group.add(self.h24_row)
        self.weekday_row = self.switch("Show the weekday", None, "clock-show-weekday")
        self.seconds_row = self.switch("Show seconds", None, "clock-show-seconds")
        group.add(self.weekday_row)
        group.add(self.seconds_row)
        return group

    def login_group(self):
        group = Adw.PreferencesGroup(title="Login screen")
        self.logo_row = Adw.ActionRow(title="Logo", subtitle="Shown at the bottom of the screen")
        self.logo_thumb = Gtk.Picture(can_shrink=False, valign=Gtk.Align.CENTER)
        choose = Gtk.Button(label="Choose…", valign=Gtk.Align.CENTER)
        choose.connect("clicked", self.on_choose_logo)
        self.remove_logo = Gtk.Button(icon_name="user-trash-symbolic", valign=Gtk.Align.CENTER,
                                      tooltip_text="No logo")
        self.remove_logo.add_css_class("flat")
        self.remove_logo.connect("clicked", self.on_remove_logo)
        self.logo_row.add_suffix(self.logo_thumb)
        self.logo_row.add_suffix(choose)
        self.logo_row.add_suffix(self.remove_logo)
        group.add(self.logo_row)

        self.banner_row = self.switch("Welcome message", "A note above the login box",
                                      "banner-message-enable")
        group.add(self.banner_row)
        self.banner_text = Adw.EntryRow(title="Message text")
        self.banner_text.set_text(self.values["banner-message-text"])
        self.banner_text.connect("changed", lambda e: self.set_value(
            "banner-message-text", e.get_text()))
        group.add(self.banner_text)
        self.userlist_row = self.switch("Hide the user list",
                                        "People type their user name instead of picking it",
                                        "disable-user-list")
        group.add(self.userlist_row)
        self.restart_row = self.switch("Hide restart and shut down",
                                       "Only people who sign in can turn the computer off",
                                       "disable-restart-buttons")
        group.add(self.restart_row)
        return group

    def autologin_group(self):
        group = Adw.PreferencesGroup(title="Automatic login",
                                     description="Skip the login screen and go straight to "
                                                 "the desktop. Anyone at the computer gets in.")
        self.auto_row = Adw.SwitchRow(title="Log in automatically", active=self.auto_enable)
        self.auto_row.set_sensitive(bool(self.users))
        self.auto_row.connect("notify::active", self.on_auto_changed)
        group.add(self.auto_row)
        users = self.users or ["(no users)"]
        self.user_row = Adw.ComboRow(title="As", model=string_list(users))
        if self.auto_user in users:
            self.user_row.set_selected(users.index(self.auto_user))
        self.user_row.connect("notify::selected", self.on_auto_changed)
        group.add(self.user_row)
        return group

    def touchpad_group(self):
        group = Adw.PreferencesGroup(title="Touchpad")
        self.tap_row = self.switch("Tap to click", "On the login screen", "tap-to-click")
        group.add(self.tap_row)
        return group

    # ------------------------------------------------------------ state
    def set_value(self, key, value):
        if self.loading:
            return
        self.values[key] = value
        self.refresh()

    def on_auto_changed(self, *_):
        if self.loading:
            return
        self.auto_enable = self.auto_row.get_active()
        self.auto_user = self.users[self.user_row.get_selected()] if self.users else ""
        self.refresh()

    def logo_path(self):
        if self.clear_logo:
            return ""
        return self.new_logo or self.values.get("logo", "")

    def changed(self):
        return (self.values != self.saved or self.new_logo is not None or self.clear_logo
                or (self.auto_enable, self.auto_user if self.auto_enable else "") !=
                (self.saved_auto[0], self.saved_auto[1] if self.saved_auto[0] else ""))

    def refresh(self):
        b = self.accent_buttons.get(self.values["accent-color"])
        if b and not b.get_active():
            self.loading, was = True, self.loading
            b.set_active(True)
            self.loading = was
        self.banner_text.set_sensitive(self.values["banner-message-enable"])
        self.user_row.set_sensitive(self.auto_enable and bool(self.users))
        logo = self.logo_path()
        self.logo_thumb.set_visible(bool(logo) and os.path.isfile(logo)
                                    and set_scaled(self.logo_thumb, logo, 32))
        self.logo_row.set_subtitle(esc(os.path.basename(logo)) if logo else "No logo")
        self.remove_logo.set_sensitive(bool(logo))
        dirty = self.changed()
        self.state_label.set_label("Unsaved changes" if dirty else "No changes")
        self.apply_button.set_sensitive(dirty and not self.busy)
        self.revert_button.set_visible(dirty and not self.busy)
        self.update_preview()

    def on_choose_logo(self, *_):
        dialog = Gtk.FileDialog(title="Choose a logo", modal=True)
        filt = Gtk.FileFilter(name="Images (PNG, JPEG, SVG)")
        for mime in ("image/png", "image/jpeg", "image/svg+xml"):
            filt.add_mime_type(mime)
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(filt)
        dialog.set_filters(filters)

        def done(d, res):
            try:
                f = d.open_finish(res)
            except GLib.Error:
                return
            self.new_logo = f.get_path()
            self.clear_logo = False
            self.refresh()

        dialog.open(self, None, done)

    def on_remove_logo(self, *_):
        self.new_logo = None
        self.clear_logo = True
        self.refresh()

    def on_revert(self, *_):
        self.get_application().reload_window()

    # ------------------------------------------------------------ apply
    def request(self, folder):
        # Only write what differs from the shipped defaults, so later
        # HefftorLinux updates to the other settings still come through.
        base = settings.read_current(include_own=False)
        req = {"values": {k: v for k, v in self.values.items() if k != "logo" and v != base[k]},
               "logo": {"action": "keep"}}
        if (self.auto_enable, self.auto_user) != self.saved_auto:
            req["autologin"] = {"enable": self.auto_enable, "user": self.auto_user}
        if self.clear_logo:
            req["logo"] = {"action": "clear"}
        elif self.new_logo:
            staged = os.path.join(folder, "logo")
            shutil.copyfile(self.new_logo, staged)
            req["logo"] = {"action": "set", "file": staged}
        for k, v in req["values"].items():
            settings.validate(k, v)  # catch mistakes before asking for a password
        return req

    def on_apply(self, *_):
        if self.busy:
            return
        try:
            folder = tempfile.mkdtemp(prefix="gdm-login-tool-")
            path = os.path.join(folder, "request.json")
            with open(path, "w") as f:
                json.dump(self.request(folder), f)
        except (OSError, settings.Invalid) as e:
            self.message("Couldn't apply the settings", str(e))
            return
        self.set_busy(True)
        try:
            proc = Gio.Subprocess.new(["pkexec", HELPER, path],
                                      Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE)
        except GLib.Error as e:
            self.set_busy(False)
            shutil.rmtree(folder, ignore_errors=True)
            self.message("Couldn't apply the settings", e.message)
            return
        proc.communicate_utf8_async(None, None, self.on_applied, folder)

    def on_applied(self, proc, res, folder):
        shutil.rmtree(folder, ignore_errors=True)
        self.set_busy(False)
        try:
            _, out, err = proc.communicate_utf8_finish(res)
        except GLib.Error as e:
            out, err = "", e.message
        code = proc.get_exit_status()
        if code == 0:
            self.get_application().reload_window(keep_toast=True)
        elif code in (126, 127):
            self.toast("Cancelled. Nothing was changed.")
        else:
            self.message("Couldn't apply the settings", (err or out or "").strip()[-1500:]
                         or "The helper exited with code %d." % code)

    # ------------------------------------------------------------ helpers
    def set_busy(self, busy):
        self.busy = busy
        self.spinner.set_spinning(busy)
        self.refresh()

    def toast(self, text):
        self.toasts.add_toast(Adw.Toast(title=esc(text), timeout=5))

    def message(self, heading, body):
        dialog = Adw.MessageDialog(transient_for=self, heading=heading, body=body)
        dialog.add_response("ok", "OK")
        dialog.present()
