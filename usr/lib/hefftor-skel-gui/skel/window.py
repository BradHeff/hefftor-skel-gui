# =================================================================
# =                  Author: Brad Heffernan                       =
# =================================================================
"""Main window: a Restore page and a Backups page."""

import os
import threading

from gi.repository import Adw, Gio, GLib, Gtk

from . import desktop, engine, presets


def esc(text):
    return GLib.markup_escape_text(text)


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Restore Defaults")
        self.set_default_size(720, 760)
        self.set_size_request(360, 420)
        self.desktop = desktop.detect()
        self.busy = False
        self.checks = []  # (CheckButton, Preset)

        self.toasts = Adw.ToastOverlay()
        self.set_content(self.toasts)
        view = Adw.ToolbarView()
        self.toasts.set_child(view)

        self.stack = Adw.ViewStack()
        restore = self.stack.add_titled(self.restore_page(), "restore", "Restore")
        restore.set_icon_name("edit-undo-symbolic")
        backups = self.stack.add_titled(self.backups_page(), "backups", "Backups")
        backups.set_icon_name("document-open-recent-symbolic")
        self.stack.connect("notify::visible-child-name", self.on_page_changed)

        header = Adw.HeaderBar()
        switcher = Adw.ViewSwitcher(stack=self.stack, policy=Adw.ViewSwitcherPolicy.WIDE)
        header.set_title_widget(switcher)
        menu = Gio.Menu()
        menu.append("Open backups folder", "app.open-backups")
        menu.append("About Restore Defaults", "app.about")
        header.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu,
                                       tooltip_text="Main menu"))
        self.spinner = Gtk.Spinner()
        header.pack_start(self.spinner)
        view.add_top_bar(header)
        view.set_content(self.stack)

        self.bottom = Gtk.ActionBar()
        self.restore_button = Gtk.Button(label="Restore selected")
        self.restore_button.add_css_class("suggested-action")
        self.restore_button.add_css_class("pill")
        self.restore_button.set_sensitive(False)
        self.restore_button.connect("clicked", self.on_restore_clicked)
        self.selected_label = Gtk.Label(label="Nothing selected")
        self.selected_label.add_css_class("dim-label")
        self.bottom.pack_start(self.selected_label)
        self.bottom.pack_end(self.restore_button)
        view.add_bottom_bar(self.bottom)
        self.connect("close-request", self.on_close_request)

    def on_close_request(self, *_):
        if self.busy:
            self.toast("Please wait until the restore has finished.")
            return True  # keep the window open: files are half copied
        return False

    # ------------------------------------------------------------ restore page
    def restore_page(self):
        page = Adw.PreferencesPage()
        self.restore_content = page
        intro = Adw.PreferencesGroup(
            title="Put HefftorLinux defaults back",
            description="Pick what to reset to how it was when you installed. "
                        "Your current files are saved first, so you can undo it "
                        "from the Backups tab.")
        page.add(intro)

        mine, others = presets.for_desktop(self.desktop)
        if mine:
            group = Adw.PreferencesGroup(title="For " + desktop.NAMES.get(self.desktop, "your desktop"))
            for p in mine:
                group.add(self.preset_row(p))
            page.add(group)
        if others:
            group = Adw.PreferencesGroup(title="Other settings")
            expander = Adw.ExpanderRow(title="Settings from other HefftorLinux editions",
                                       subtitle="Only useful if you also use those desktops")
            for p in others:
                expander.add_row(self.preset_row(p))
            group.add(expander)
            page.add(group)
        if not mine and not others:
            group = Adw.PreferencesGroup(
                title="Nothing to restore",
                description="%s has no HefftorLinux defaults on this system." % engine.SKEL)
            page.add(group)

        options = Adw.PreferencesGroup(title="Options")
        self.backup_switch = Adw.SwitchRow(title="Back up first",
                                           subtitle="Save your current files before replacing them",
                                           active=True)
        options.add(self.backup_switch)
        page.add(options)

        custom = Adw.PreferencesGroup(title="Something else")
        row = Adw.ActionRow(title="Restore one file or folder",
                            subtitle="Pick anything from %s" % engine.SKEL)
        for label, folder in (("File…", False), ("Folder…", True)):
            b = Gtk.Button(label=label, valign=Gtk.Align.CENTER)
            b.connect("clicked", lambda *_, f=folder: self.pick_custom(f))
            row.add_suffix(b)
        custom.add(row)
        page.add(custom)
        return page

    def preset_row(self, preset):
        check = Gtk.CheckButton(valign=Gtk.Align.CENTER)
        row = Adw.ActionRow(title=esc(preset.title), subtitle=esc(preset.subtitle),
                            activatable_widget=check)
        row.add_prefix(check)
        check.connect("toggled", self.update_selection)
        self.checks.append((check, preset))
        return row

    def selected(self):
        return [p for c, p in self.checks if c.get_active()]

    def update_selection(self, *_):
        n = len(self.selected())
        self.selected_label.set_label("Nothing selected" if not n else
                                      "%d selected" % n)
        self.restore_button.set_sensitive(n > 0 and not self.busy)

    def on_page_changed(self, *_):
        on_restore = self.stack.get_visible_child_name() == "restore"
        self.bottom.set_revealed(on_restore)
        if not on_restore:
            self.refresh_backups()

    def on_restore_clicked(self, *_):
        chosen = self.selected()
        if chosen:
            self.confirm_restore(chosen)

    def confirm_restore(self, chosen):
        backup = self.backup_switch.get_active()
        names = "\n".join("• " + p.title for p in chosen)
        body = names + ("\n\nYour current files will be backed up first." if backup else
                        "\n\nBack up first is off: your current files will be lost.")
        dialog = Adw.MessageDialog(transient_for=self, heading="Restore these defaults?", body=body)
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("restore", "Restore")
        dialog.set_response_appearance(
            "restore", Adw.ResponseAppearance.SUGGESTED if backup else
            Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.connect("response", lambda d, r: r == "restore" and not self.busy
                       and self.run_restore(chosen, backup))
        dialog.present()

    def pick_custom(self, folder):
        if self.refuse_if_busy():
            return
        dialog = Gtk.FileDialog(title="Choose from " + engine.SKEL, modal=True)
        dialog.set_initial_folder(Gio.File.new_for_path(engine.SKEL))
        finish = dialog.select_folder_finish if folder else dialog.open_finish
        start = dialog.select_folder if folder else dialog.open

        def done(d, res):
            try:
                gfile = finish(res)
            except GLib.Error:
                return  # dismissed
            path = os.path.realpath(gfile.get_path() or "")
            root = os.path.realpath(engine.SKEL)
            if not path.startswith(root + os.sep):
                self.message("Pick something inside %s" % engine.SKEL,
                             "%s is not part of the HefftorLinux defaults." % path)
                return
            rel = os.path.relpath(path, root)
            self.confirm_restore([presets.Preset("custom", "~/" + rel, "", [rel])])

        start(self, None, done)

    def run_restore(self, chosen, backup):
        self.set_busy(True)

        def work():
            result = engine.restore(chosen, make_backup=backup)
            GLib.idle_add(self.restore_done, result)

        threading.Thread(target=work).start()

    def restore_done(self, result):
        self.set_busy(False)
        for c, _ in self.checks:
            c.set_active(False)
        if result.ok and not result.missing:
            self.toast("Restored " + ", ".join(result.restored) +
                       (". Log out and back in to see every change." if result.restored else ""))
        else:
            self.message("Restored with problems" if result.restored else "Nothing was restored",
                         result.summary())
        self.refresh_backups()
        return False

    # ------------------------------------------------------------ backups page
    def backups_page(self):
        self.backups_box = Adw.PreferencesPage()
        self.backup_group = None
        self.refresh_backups()
        return self.backups_box

    def refresh_backups(self):
        if self.backup_group:
            self.backups_box.remove(self.backup_group)
        self.backup_group = Adw.PreferencesGroup(
            title="Backups", description="Saved in %s. Restoring a backup also backs up what "
                                         "it replaces." % engine.BACKUP_DIR.replace(engine.HOME, "~", 1))
        items = engine.list_backups()
        if not items:
            row = Adw.ActionRow(title="No backups yet",
                                subtitle="One is made every time you restore defaults.")
            self.backup_group.add(row)
        for b in items:
            n = len(b["items"] or []) + len(b.get("dconf") or [])
            count = "old format" if b["items"] is None else "%d item%s" % (n, "" if n == 1 else "s")
            row = Adw.ActionRow(title=esc(b["label"] or b["name"]),
                                subtitle=esc("%s · %s" % (b["created"].replace("T", " "), count)))
            if b["items"] or b.get("dconf"):
                row.set_tooltip_text("\n".join(["~/" + i for i in b["items"] or []] +
                                               ["Settings under " + d for d in b.get("dconf", [])]))
                undo = Gtk.Button(icon_name="edit-undo-symbolic", valign=Gtk.Align.CENTER,
                                  tooltip_text="Put these files back")
                undo.add_css_class("flat")
                undo.connect("clicked", lambda *_, b=b: self.confirm_backup_restore(b))
                row.add_suffix(undo)
            delete = Gtk.Button(icon_name="user-trash-symbolic", valign=Gtk.Align.CENTER,
                                tooltip_text="Delete this backup")
            delete.add_css_class("flat")
            delete.connect("clicked", lambda *_, b=b: self.confirm_delete(b))
            row.add_suffix(delete)
            self.backup_group.add(row)
        self.backups_box.add(self.backup_group)

    def confirm_backup_restore(self, backup):
        if self.refuse_if_busy():
            return
        dialog = Adw.MessageDialog(
            transient_for=self, heading="Put this backup back?",
            body="\n".join(["• ~/" + i for i in (backup["items"] or [])[:15]] +
                           ["• Settings under " + d for d in backup.get("dconf", [])]) +
                 "\n\nWhat's there now is backed up first.")
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("restore", "Restore")
        dialog.set_response_appearance("restore", Adw.ResponseAppearance.SUGGESTED)

        def go(d, r):
            if r != "restore" or self.busy:
                return
            self.set_busy(True)

            def work():
                GLib.idle_add(self.restore_done, engine.restore_backup(backup))
            threading.Thread(target=work).start()

        dialog.connect("response", go)
        dialog.present()

    def confirm_delete(self, backup):
        if self.refuse_if_busy():
            return
        dialog = Adw.MessageDialog(transient_for=self, heading="Delete this backup?",
                                   body="%s will be deleted for good." % backup["path"])
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("delete", "Delete")
        dialog.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)

        def go(d, r):
            if r != "delete" or self.busy:
                return
            try:
                engine.delete_backup(backup)
                self.toast("Backup deleted.")
            except OSError as e:
                self.message("Couldn't delete the backup", e.strerror or str(e))
            self.refresh_backups()

        dialog.connect("response", go)
        dialog.present()

    # ------------------------------------------------------------ helpers
    def refuse_if_busy(self):
        if self.busy:
            self.toast("Please wait until the restore has finished.")
        return self.busy

    def set_busy(self, busy):
        self.busy = busy
        self.spinner.set_spinning(busy)
        # Nothing else that touches files may start until this one is done.
        self.restore_content.set_sensitive(not busy)
        self.backups_box.set_sensitive(not busy)
        self.update_selection()

    def toast(self, text):
        self.toasts.add_toast(Adw.Toast(title=esc(text), timeout=5))

    def message(self, heading, body):
        dialog = Adw.MessageDialog(transient_for=self, heading=heading, body=body)
        dialog.add_response("ok", "OK")
        dialog.present()
