"""Run with: python3 -m pytest tests"""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "usr", "lib", "hefftor-skel-gui"))

from skel import engine, presets  # noqa: E402


@pytest.fixture
def dirs(tmp_path, monkeypatch):
    skel, home = tmp_path / "skel", tmp_path / "home"
    (skel / ".config/polybar").mkdir(parents=True)
    (skel / ".config/polybar/config.ini").write_text("default")
    (skel / ".config/polybar/launch.sh").write_text("launch")
    (skel / ".bashrc-latest").write_text("hefftor bashrc")
    (home / ".config/polybar").mkdir(parents=True)
    (home / ".config/polybar/config.ini").write_text("mine")
    (home / ".config/polybar/extra.ini").write_text("my extra")
    (home / ".bashrc").write_text("my bashrc")
    monkeypatch.setattr(engine, "SKEL", str(skel))
    monkeypatch.setattr(engine, "HOME", str(home))
    monkeypatch.setattr(engine, "BACKUP_DIR", str(home / ".skelapp_backups"))
    return skel, home


def preset(key):
    return next(p for p in presets.all_presets() if p.key == key)


def test_restore_backs_up_then_replaces(dirs):
    skel, home = dirs
    result = engine.restore([preset("polybar")])
    assert result.ok and result.restored == ["Polybar"]
    assert (home / ".config/polybar/config.ini").read_text() == "default"
    assert not (home / ".config/polybar/extra.ini").exists()
    backup = engine.list_backups()[0]
    assert backup["items"] == [".config/polybar"]
    assert (os.path.join(backup["path"], ".config/polybar/extra.ini"))
    # and undo it
    undo = engine.restore_backup(backup)
    assert undo.ok
    assert (home / ".config/polybar/config.ini").read_text() == "mine"
    assert (home / ".config/polybar/extra.ini").read_text() == "my extra"


def test_bash_uses_bashrc_latest(dirs):
    skel, home = dirs
    result = engine.restore([preset("bash")])
    assert result.ok
    assert (home / ".bashrc").read_text() == "hefftor bashrc"


def test_missing_preset_is_reported_not_success(dirs):
    result = engine.restore([preset("rofi")])
    assert result.restored == [] and result.missing == ["Rofi"]


def test_only_available_presets_listed(dirs):
    mine, others = presets.for_desktop("bspwm")
    keys = {p.key for p in mine + others}
    assert "polybar" in keys and "bash" in keys
    assert "rofi" not in keys and "gnome-settings" not in keys
    mine, _ = presets.for_desktop("gnome")
    assert mine[0].key == "gnome-settings"


def test_no_backup_without_existing_files(dirs):
    skel, home = dirs
    (home / ".config/polybar/config.ini").unlink()
    (home / ".config/polybar/extra.ini").unlink()
    (home / ".config/polybar").rmdir()
    result = engine.restore([preset("polybar")])
    assert result.ok and result.backup is None


@pytest.fixture
def fake_dconf(tmp_path, monkeypatch):
    """A dconf stand-in that keeps /org/gnome/ settings in one file."""
    state = tmp_path / "dconf-state"
    state.write_text("[desktop/interface]\ncolor-scheme='prefer-light'\n")
    bindir = tmp_path / "bin"
    bindir.mkdir()
    script = bindir / "dconf"
    script.write_text("#!/bin/sh\nS=%s\ncase \"$1\" in\n"
                      " dump) cat \"$S\" ;;\n reset) : > \"$S\" ;;\n load) cat > \"$S\" ;;\n"
                      "esac\n" % state)
    script.chmod(0o755)
    monkeypatch.setenv("PATH", "%s:%s" % (bindir, os.environ["PATH"]))
    return state


def test_gnome_reset_is_backed_up_and_undoable(dirs, fake_dconf):
    result = engine.restore([preset("gnome-settings")])
    assert result.ok and result.backup, result.summary()
    assert fake_dconf.read_text() == ""  # reset to system defaults
    backup = engine.list_backups()[0]
    assert backup["dconf"] == ["/org/gnome/"]
    undo = engine.restore_backup(backup)
    assert undo.ok, undo.summary()
    assert "prefer-light" in fake_dconf.read_text()
