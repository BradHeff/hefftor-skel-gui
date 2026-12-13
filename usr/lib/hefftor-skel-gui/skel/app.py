# =================================================================
# =                  Author: Brad Heffernan                       =
# =================================================================
"""Application setup for Restore Defaults."""

import os

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from . import APP_ID, VERSION, desktop, engine  # noqa: E402
from .window import Window  # noqa: E402

HERE = os.path.dirname(os.path.realpath(__file__))


class SkelApp(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        GLib.set_application_name("Restore Defaults")
        GLib.set_prgname(APP_ID)
        self.window = None

    def do_startup(self):
        Adw.Application.do_startup(self)
        if desktop.detect() != "gnome":
            Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.PREFER_DARK)
        css = Gtk.CssProvider()
        css.load_from_path(os.path.join(HERE, "style.css"))
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        for name, cb, accels in (("quit", self.on_quit, ["<Ctrl>q", "<Ctrl>w"]),
                                 ("about", self.on_about, None),
                                 ("open-backups", self.on_open_backups, None)):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", cb)
            self.add_action(action)
            if accels:
                self.set_accels_for_action("app." + name, accels)

    def do_activate(self):
        if not self.window:
            self.window = Window(self)
        self.window.present()

    def on_quit(self, *_):
        if self.window and self.window.refuse_if_busy():
            return
        self.quit()

    def on_open_backups(self, *_):
        os.makedirs(engine.BACKUP_DIR, exist_ok=True)
        Gio.AppInfo.launch_default_for_uri(Gio.File.new_for_path(engine.BACKUP_DIR).get_uri(), None)

    def on_about(self, *_):
        kwargs = dict(application_name="Restore Defaults", application_icon="hefftorlinux",
                      developer_name="Brad Heffernan", version=VERSION,
                      website="https://hefftorlinux.com",
                      comments="Put HefftorLinux settings back the way they were.",
                      license_type=Gtk.License.CUSTOM,
                      license="Creative Commons Attribution-NonCommercial-ShareAlike 4.0")
        if hasattr(Adw, "AboutDialog"):
            Adw.AboutDialog(**kwargs).present(self.window)
        else:
            Adw.AboutWindow(transient_for=self.window, **kwargs).present()


def main(argv):
    return SkelApp().run(argv)
