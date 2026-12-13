# =================================================================
# =                  Author: Brad Heffernan                       =
# =================================================================
"""What can be restored. A preset only shows when /etc/skel has it."""

import os
from dataclasses import dataclass, field

from . import engine

GNOME, XFCE, BSPWM, HLWM = "gnome", "xfce", "bspwm", "herbstluftwm"
ANY = (GNOME, XFCE, BSPWM, HLWM, "other")
WMS = (BSPWM, HLWM)

APP_CONFIGS = [".config/" + n for n in (
    "dunst", "fontconfig", "galculator", "gtk-3.0", "gtk-4.0", "htop", "nano", "nomacs",
    "qt5ct", "qt6ct", "ranger", "volumeicon", "mimeapps.list", "Trolltech.conf", "yad.conf")]


@dataclass
class Preset:
    key: str
    title: str
    subtitle: str
    paths: list = field(default_factory=list)  # relative to /etc/skel and ~
    desktops: tuple = ANY
    special: object = None  # a function run after copying; returns an error or None
    rename: dict = field(default_factory=dict)  # skel name -> home name
    dconf_path: str = None  # dconf settings this preset resets (saved in the backup)

    def pairs(self):
        """(source relative to skel, destination relative to home)"""
        out = []
        for rel in self.paths:
            src = rel
            for skel_name, home_name in self.rename.items():
                if rel == home_name and os.path.lexists(engine.skel_path(skel_name)):
                    src = skel_name
            out.append((src, rel))
        return out

    def available(self):
        if self.special and self.key == "gnome-settings":
            return True
        return any(os.path.lexists(engine.skel_path(s)) for s, _ in self.pairs())


def _local_paths():
    """~/.local/bin scripts and ~/.local/share folders from skel (not xfce4)."""
    out = []
    for sub in ("bin", "share"):
        folder = engine.skel_path(".local/" + sub)
        if os.path.isdir(folder):
            out += [".local/%s/%s" % (sub, n) for n in sorted(os.listdir(folder))
                    if n != "xfce4"]
    return out


def _home_dotfiles():
    """Plain files at the top of /etc/skel (.Xresources, .xinitrc, ...)."""
    skip = {".bashrc", ".bashrc-latest", ".zshrc", ".inputrc", ".inputrc-latest"}
    try:
        return sorted(n for n in os.listdir(engine.SKEL)
                      if os.path.isfile(engine.skel_path(n)) and n not in skip)
    except OSError:
        return []


def all_presets():
    return [
        Preset("gnome-settings", "GNOME settings",
               "Theme, dark style, wallpaper, dock favourites, extensions and keyboard shortcuts",
               desktops=(GNOME,), special=engine.gnome_reset, dconf_path="/org/gnome/"),
        Preset("bspwm", "bspwm", "Window manager settings, keyboard shortcuts (sxhkd) and scripts",
               [".config/bspwm"], WMS),
        Preset("herbstluftwm", "herbstluftwm", "Window manager settings and keyboard shortcuts",
               [".config/herbstluftwm"], WMS),
        Preset("polybar", "Polybar", "The bar at the top of the screen",
               [".config/polybar"], WMS),
        Preset("rofi", "Rofi", "The application launcher", [".config/rofi"], WMS + (XFCE,)),
        Preset("lockscreen", "Lock screen image", "The cached betterlockscreen picture",
               [".cache/i3lock", ".cache/betterlockscreen"], WMS),
        Preset("conky", "Conky", "The system monitor on the desktop", [".lua", ".conkyrc"],
               WMS + (XFCE,)),
        Preset("xfce", "XFCE", "Panels, desktop, Thunar and autostart",
               [".config/xfce4", ".config/Thunar", ".config/autostart"], (XFCE,)),
        Preset("variety", "Variety", "Wallpaper changer settings", [".config/variety"]),
        Preset("apps", "App settings", "GTK and Qt look, fonts, default apps, htop and nano",
               APP_CONFIGS + [".gtkrc-2.0", ".vimrc", ".tmux.conf"]),
        Preset("local", "Scripts and local files", "~/.local/bin scripts and ~/.local/share data",
               _local_paths()),
        Preset("bash", "Bash", "The HefftorLinux .bashrc (aliases and prompt)",
               [".bashrc", ".inputrc"], rename={".bashrc-latest": ".bashrc",
                                                ".inputrc-latest": ".inputrc"}),
        Preset("zsh", "Zsh", "The HefftorLinux .zshrc", [".zshrc"]),
        Preset("dotfiles", "Home folder dotfiles", ".Xresources, .xinitrc and similar files",
               _home_dotfiles(), WMS + ("other",)),
    ]


def for_desktop(desktop):
    """(presets for this desktop, presets for other desktops), both only if available."""
    mine, others = [], []
    for p in all_presets():
        if not p.available() or (p.special and desktop not in p.desktops):
            continue
        (mine if desktop in p.desktops else others).append(p)
    return mine, others
