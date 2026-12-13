# =================================================================
# =                  Author: Brad Heffernan                       =
# =================================================================
"""Application setup for GDM Login Tool."""

import os

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from . import APP_ID, VERSION  # noqa: E402
from .window import Window  # noqa: E402

HERE = os.path.dirname(os.path.realpath(__file__))


class LoginScreenApp(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        GLib.set_application_name("Login Screen")
        GLib.set_prgname(APP_ID)
        self.window = None

    def do_startup(self):
        Adw.Application.do_startup(self)
        css = Gtk.CssProvider()
        css.load_from_path(os.path.join(HERE, "style.css"))
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        for name, cb, accels in (("quit", lambda *_: self.quit(), ["<Ctrl>q", "<Ctrl>w"]),
                                 ("about", self.on_about, None)):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", cb)
            self.add_action(action)
            if accels:
                self.set_accels_for_action("app." + name, accels)

    def do_activate(self):
        if not self.window:
            self.window = Window(self)
        self.window.present()

    def reload_window(self, keep_toast=False):
        """Re-read the settings from disk into a fresh window."""
        old = self.window
        self.window = Window(self)
        if old:
            self.window.set_default_size(old.get_width(), old.get_height())
        self.window.present()
        if keep_toast:
            self.window.toast("Saved. You'll see it next time the login screen shows.")
        if old:
            old.destroy()

    def on_about(self, *_):
        kwargs = dict(application_name="Login Screen", application_icon="gdm-login-tool",
                      developer_name="Brad Heffernan", version=VERSION,
                      website="https://hefftorlinux.com",
                      issue_url="https://github.com/BradHeff/GDM_Login_Tool/issues",
                      comments="Change how the GNOME login screen (GDM) looks and behaves.",
                      license_type=Gtk.License.GPL_3_0)
        if hasattr(Adw, "AboutDialog"):
            Adw.AboutDialog(**kwargs).present(self.window)
        else:
            Adw.AboutWindow(transient_for=self.window, **kwargs).present()


def main(argv):
    return LoginScreenApp().run(argv)
