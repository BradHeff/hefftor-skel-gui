# =================================================================
# =                  Author: Brad Heffernan                       =
# =================================================================
"""Which HefftorLinux edition is running (same rules as the welcome app)."""

import os
import re
import subprocess

NAMES = {"gnome": "GNOME", "xfce": "XFCE", "bspwm": "bspwm", "herbstluftwm": "herbstluftwm",
         "other": "your desktop"}


def detect():
    forced = os.environ.get("HEFFTOR_SKEL_DESKTOP")
    if forced:
        return forced
    values = []
    for var in ("XDG_CURRENT_DESKTOP", "XDG_SESSION_DESKTOP", "DESKTOP_SESSION"):
        values += [v.strip().lower() for v in re.split(r"[:;]", os.environ.get(var, "")) if v.strip()]
    for value in values:
        for name in ("herbstluftwm", "bspwm", "xfce", "gnome"):
            if name in value:
                return name
    for name, proc in (("bspwm", "bspwm"), ("herbstluftwm", "herbstluftwm"),
                       ("xfce", "xfce4-session"), ("gnome", "gnome-shell")):
        try:
            if subprocess.run(["pgrep", "-x", proc], stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL).returncode == 0:
                return name
        except OSError:
            break
    return "other"
