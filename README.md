# GDM Login Tool

Change how the GNOME login screen (GDM) looks and behaves. Part of HefftorLinux, works on any Arch-based GNOME system with GDM 47 or newer.

Built with Python, GTK 4 and libadwaita. The window shows a live preview of the login screen while you change:

- dark or light style and the accent colour
- icon theme, cursor theme and size, text size
- the clock (24-hour, weekday, seconds)
- the logo, a welcome message, hiding the user list and the restart/shut down buttons
- automatic login
- tap to click on the touchpad

## How it works

GDM reads its settings from the system dconf database `gdm` (`/etc/dconf/profile/gdm`). This tool writes only its own keyfile, `/etc/dconf/db/gdm.d/50-gdm-login-tool`, containing just the settings that differ from the shipped defaults, then runs `dconf update`. Automatic login goes in `/etc/gdm/custom.conf` (a backup is kept next to it).

Writing those files needs root. The app asks for your password through polkit and runs one small helper, `/usr/lib/gdm-login-tool/apply-settings`. The helper checks every value against a fixed list before it writes anything. A new logo must be a PNG, JPEG or SVG file that you own, and it is copied to `/usr/share/gdm-login-tool`.

## Install

On HefftorLinux: `sudo pacman -S gdm-login-tool-git`

Depends on: python, python-gobject, gtk4, libadwaita, polkit, dconf.

## Development

    python3 usr/lib/gdm-login-tool/main.py        # run from the source tree
    python3 -m pytest tests                       # tests (the helper tests need root)

Environment variables for testing: `GDM_TOOL_DB_DIR`, `GDM_TOOL_CUSTOM_CONF`, `GDM_TOOL_LOGO_DIR`, `GDM_TOOL_HELPER`.

## License

GPL-3.0. See LICENSE.
