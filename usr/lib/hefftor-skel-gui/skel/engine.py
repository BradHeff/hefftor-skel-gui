# =================================================================
# =                  Author: Brad Heffernan                       =
# =================================================================
"""Copy HefftorLinux defaults from /etc/skel into the home folder.

Pure Python with no GTK, so it can be tested on its own. Every restore
backs up exactly the paths it is about to replace (not all of ~/.config)
into ~/.skelapp_backups/<date time>/ with a manifest, so a backup can be
put back with one click. Errors are collected and reported, never hidden.
"""

import datetime
import json
import os
import shutil
import subprocess
import tempfile

SKEL = os.environ.get("HEFFTOR_SKEL_SOURCE", "/etc/skel")
HOME = os.path.expanduser("~")
BACKUP_DIR = os.path.join(HOME, ".skelapp_backups")  # same folder the 2019 app used
MANIFEST = "hefftor-backup.json"


class Result:
    def __init__(self):
        self.restored = []
        self.missing = []
        self.errors = []
        self.backup = None

    @property
    def ok(self):
        return not self.errors

    def summary(self):
        lines = []
        if self.restored:
            lines.append("Restored: " + ", ".join(self.restored))
        if self.missing:
            lines.append("Not found in %s: %s" % (SKEL, ", ".join(self.missing)))
        if self.errors:
            lines.append("Problems:\n" + "\n".join(self.errors[:12]))
        if self.backup:
            lines.append("Your old files are in " + self.backup)
        return "\n\n".join(lines) or "Nothing to do."


# ---------------------------------------------------------------- copying
def _remove(path):
    if os.path.islink(path) or os.path.isfile(path):
        os.unlink(path)
    elif os.path.isdir(path):
        shutil.rmtree(path)


def copy_item(src, dst):
    """Replace dst with a copy of src (a file, folder or symlink)."""
    parent = os.path.dirname(dst)
    if parent:
        os.makedirs(parent, exist_ok=True)
    if os.path.lexists(dst):
        _remove(dst)
    if os.path.islink(src):
        os.symlink(os.readlink(src), dst)
    elif os.path.isdir(src):
        shutil.copytree(src, dst, symlinks=True)
    else:
        shutil.copy2(src, dst)


def skel_path(rel):
    return os.path.join(SKEL, rel)


def home_path(rel):
    return os.path.join(HOME, rel)


# ---------------------------------------------------------------- backups
def new_backup_dir(now=None):
    now = now or datetime.datetime.now()
    base = os.path.join(BACKUP_DIR, now.strftime("%Y-%m-%d %H-%M-%S"))
    path, n = base, 1
    while os.path.exists(path):
        n += 1
        path = "%s (%d)" % (base, n)
    os.makedirs(path)
    return path


DCONF_FILE = "dconf-settings.json"


def dconf_dump(path):
    """The user's settings under a dconf path as keyfile text, or None."""
    if not shutil.which("dconf"):
        return None
    p = subprocess.run(["dconf", "dump", path], capture_output=True, text=True)
    return p.stdout if p.returncode == 0 else None


def back_up(rels, label, result, dconf_paths=()):
    """Copy the home versions of rels, and dconf settings, into a new backup folder."""
    existing = [r for r in rels if os.path.lexists(home_path(r))]
    dumps = {}
    for path in dconf_paths:
        text = dconf_dump(path)
        if text is None:
            result.errors.append("Couldn't save your settings under %s" % path)
        elif text.strip():
            dumps[path] = text
    if result.errors or (not existing and not dumps):
        return None
    folder = new_backup_dir()
    if dumps:
        with open(os.path.join(folder, DCONF_FILE), "w") as f:
            json.dump(dumps, f, indent=1)
    saved = []
    for rel in existing:
        try:
            copy_item(home_path(rel), os.path.join(folder, rel))
            saved.append(rel)
        except OSError as e:
            result.errors.append("Backup of ~/%s failed: %s" % (rel, e.strerror or e))
    with open(os.path.join(folder, MANIFEST), "w") as f:
        json.dump({"label": label, "created": datetime.datetime.now().isoformat(timespec="seconds"),
                   "items": saved, "dconf": sorted(dumps)}, f, indent=1)
    return folder


def list_backups():
    """[{path, name, label, items, created}] newest first. Old-style backups have no items."""
    out = []
    if not os.path.isdir(BACKUP_DIR):
        return out
    for name in os.listdir(BACKUP_DIR):
        path = os.path.join(BACKUP_DIR, name)
        if not os.path.isdir(path):
            continue
        info = {"path": path, "name": name, "label": "Backup from the old Skel App",
                "items": None, "created": name, "dconf": []}
        try:
            with open(os.path.join(path, MANIFEST)) as f:
                data = json.load(f)
            info.update(label=data.get("label", ""), items=data.get("items", []),
                        created=data.get("created", name), dconf=data.get("dconf", []))
        except (OSError, ValueError):
            pass
        info["mtime"] = os.path.getmtime(path)
        out.append(info)
    out.sort(key=lambda b: b["mtime"], reverse=True)
    return out


def restore_backup(backup, make_backup=True):
    """Put a backup's files back in the home folder."""
    result = Result()
    items = backup.get("items") or []
    dconf_paths = backup.get("dconf") or []
    if make_backup:
        result.backup = back_up(items, "Before restoring " + backup["name"], result, dconf_paths)
        if result.errors:
            return result
    if dconf_paths:
        try:
            with open(os.path.join(backup["path"], DCONF_FILE)) as f:
                dumps = json.load(f)
        except (OSError, ValueError) as e:
            dumps = {}
            result.errors.append("Couldn't read the saved settings: %s" % e)
        for path, text in dumps.items():
            err = dconf_restore(path, text)
            if err:
                result.errors.append("%s: %s" % (path, err))
            else:
                result.restored.append("settings under " + path)
    for rel in items:
        src = os.path.join(backup["path"], rel)
        if not os.path.lexists(src):
            result.missing.append(rel)
            continue
        try:
            copy_item(src, home_path(rel))
            result.restored.append(rel)
        except OSError as e:
            result.errors.append("~/%s: %s" % (rel, e.strerror or e))
    return result


def delete_backup(backup):
    shutil.rmtree(backup["path"])


# ---------------------------------------------------------------- restore
def restore(presets, make_backup=True):
    """Restore a list of presets (see presets.py). Returns a Result."""
    result = Result()
    plan = []  # (title, [(src, rel)], special)
    for p in presets:
        pairs = [(skel_path(src), dst) for src, dst in p.pairs() if os.path.lexists(skel_path(src))]
        if not pairs and not p.special:
            result.missing.append(p.title)
            continue
        plan.append((p, pairs))

    if make_backup:
        rels = [dst for _, pairs in plan for _, dst in pairs]
        dconf_paths = [p.dconf_path for p, _ in plan if getattr(p, "dconf_path", None)]
        try:
            result.backup = back_up(rels, ", ".join(p.title for p, _ in plan), result,
                                    dconf_paths)
        except OSError as e:
            result.errors.append("Couldn't create a backup: %s" % (e.strerror or e))
        if result.errors:
            return result  # never overwrite anything we failed to back up

    for p, pairs in plan:
        failed = False
        for src, rel in pairs:
            try:
                copy_item(src, home_path(rel))
            except OSError as e:
                failed = True
                result.errors.append("~/%s: %s" % (rel, e.strerror or e))
        if p.special:
            err = p.special()
            if err:
                failed = True
                result.errors.append("%s: %s" % (p.title, err))
        if not failed:
            result.restored.append(p.title)
    return result


def dconf_restore(path, text):
    """Replace the user's settings under path with a saved dump."""
    p = subprocess.run(["dconf", "reset", "-f", path], capture_output=True, text=True)
    if p.returncode != 0:
        return p.stderr.strip() or "dconf reset failed"
    p = subprocess.run(["dconf", "load", path], input=text, capture_output=True, text=True)
    if p.returncode != 0:
        return p.stderr.strip() or "dconf load failed"
    return None


# ---------------------------------------------------------------- GNOME
def gnome_reset():
    """Reset GNOME settings to the HefftorLinux defaults while logged in.

    If /etc/skel ships a dconf user database, load its contents; otherwise
    the defaults live in the system database and a reset is enough.
    """
    if not shutil.which("dconf"):
        return "dconf is not installed"
    skel_db = skel_path(".config/dconf/user")
    dump = None
    if os.path.isfile(skel_db):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "dconf"))
            shutil.copy(skel_db, os.path.join(tmp, "dconf", "user"))
            env = dict(os.environ, XDG_CONFIG_HOME=tmp)
            # Read the copy straight from its file, not through the running daemon.
            env.pop("DBUS_SESSION_BUS_ADDRESS", None)
            p = subprocess.run(["dconf", "dump", "/"], env=env, capture_output=True, text=True)
            if p.returncode != 0:
                return p.stderr.strip() or "couldn't read the default settings"
            dump = p.stdout
    for path in ("/org/gnome/",):
        p = subprocess.run(["dconf", "reset", "-f", path], capture_output=True, text=True)
        if p.returncode != 0:
            return p.stderr.strip() or "dconf reset failed"
    if dump:
        p = subprocess.run(["dconf", "load", "/"], input=dump, capture_output=True, text=True)
        if p.returncode != 0:
            return p.stderr.strip() or "dconf load failed"
    return None
