# =================================================================
# =                  Author: Brad Heffernan                       =
# =================================================================
"""The login screen settings this tool manages, and how they are stored.

GDM reads its look from the system dconf database "gdm"
(/etc/dconf/profile/gdm). HefftorLinux ships its defaults in
/etc/dconf/db/gdm.d/00-hefftor; this tool writes only its own keyfile,
50-gdm-login-tool, so the two never fight. Automatic login lives in
/etc/gdm/custom.conf.

Used by the app (to read) and by the root helper (to validate and write),
so it needs only the standard library plus GLib for value formatting.
"""

import configparser
import glob
import os
import pwd

DB_DIR = os.environ.get("GDM_TOOL_DB_DIR", "/etc/dconf/db/gdm.d")
KEYFILE = "50-gdm-login-tool"
CUSTOM_CONF = os.environ.get("GDM_TOOL_CUSTOM_CONF", "/etc/gdm/custom.conf")
LOGO_DIR = os.environ.get("GDM_TOOL_LOGO_DIR", "/usr/share/gdm-login-tool")

ACCENTS = ["blue", "teal", "green", "yellow", "orange", "red", "pink", "purple", "slate"]
SCHEMES = ["default", "prefer-dark", "prefer-light"]
CLOCKS = ["24h", "12h"]

# key -> (dconf group, key, type, choices or limit)
KEYS = {
    "color-scheme": ("org/gnome/desktop/interface", "color-scheme", "enum", SCHEMES),
    "accent-color": ("org/gnome/desktop/interface", "accent-color", "enum", ACCENTS),
    "icon-theme": ("org/gnome/desktop/interface", "icon-theme", "name", 64),
    "cursor-theme": ("org/gnome/desktop/interface", "cursor-theme", "name", 64),
    "cursor-size": ("org/gnome/desktop/interface", "cursor-size", "int", (16, 96)),
    "text-scaling-factor": ("org/gnome/desktop/interface", "text-scaling-factor", "double",
                            (0.75, 2.0)),
    "clock-format": ("org/gnome/desktop/interface", "clock-format", "enum", CLOCKS),
    "clock-show-seconds": ("org/gnome/desktop/interface", "clock-show-seconds", "bool", None),
    "clock-show-weekday": ("org/gnome/desktop/interface", "clock-show-weekday", "bool", None),
    "logo": ("org/gnome/login-screen", "logo", "path", 255),
    "banner-message-enable": ("org/gnome/login-screen", "banner-message-enable", "bool", None),
    "banner-message-text": ("org/gnome/login-screen", "banner-message-text", "text", 2000),
    "disable-user-list": ("org/gnome/login-screen", "disable-user-list", "bool", None),
    "disable-restart-buttons": ("org/gnome/login-screen", "disable-restart-buttons", "bool", None),
    "tap-to-click": ("org/gnome/desktop/peripherals/touchpad", "tap-to-click", "bool", None),
}

DEFAULTS = {
    "color-scheme": "prefer-dark", "accent-color": "purple", "icon-theme": "Adwaita",
    "cursor-theme": "Adwaita", "cursor-size": 24, "text-scaling-factor": 1.0,
    "clock-format": "24h", "clock-show-seconds": False, "clock-show-weekday": False,
    "logo": "", "banner-message-enable": False, "banner-message-text": "",
    "disable-user-list": False, "disable-restart-buttons": False, "tap-to-click": True,
}


class Invalid(ValueError):
    pass


# ---------------------------------------------------------------- values
def validate(name, value):
    """Return value if it is allowed for name, else raise Invalid."""
    if name not in KEYS:
        raise Invalid("unknown setting %r" % name)
    _, _, kind, extra = KEYS[name]
    if kind == "bool":
        if not isinstance(value, bool):
            raise Invalid("%s must be true or false" % name)
    elif kind == "enum":
        if value not in extra:
            raise Invalid("%s must be one of %s" % (name, ", ".join(extra)))
    elif kind == "int":
        if isinstance(value, bool) or not isinstance(value, int) or not extra[0] <= value <= extra[1]:
            raise Invalid("%s must be a whole number from %d to %d" % (name, *extra))
    elif kind == "double":
        if isinstance(value, bool) or not isinstance(value, (int, float)) \
                or not extra[0] <= value <= extra[1]:
            raise Invalid("%s must be between %s and %s" % (name, *extra))
        value = float(value)
    elif kind == "name":
        if not isinstance(value, str) or not value or len(value) > extra \
                or not all(c.isalnum() or c in "-_.+ " for c in value):
            raise Invalid("%s is not a valid theme name" % name)
    elif kind == "path":
        if not isinstance(value, str) or len(value) > extra:
            raise Invalid("%s is not a valid path" % name)
        if value and not (value.startswith(LOGO_DIR + "/") or value.startswith("/usr/share/")):
            raise Invalid("%s must be under /usr/share" % name)
        if ".." in value.split("/"):
            raise Invalid("%s is not a valid path" % name)
    elif kind == "text":
        if not isinstance(value, str) or len(value) > extra:
            raise Invalid("%s is too long" % name)
    return value


def gvariant(name, value):
    """Format a value the way dconf keyfiles expect (GVariant text)."""
    kind = KEYS[name][2]
    if kind == "bool":
        return "true" if value else "false"
    if kind == "int":
        return str(int(value))
    if kind == "double":
        return repr(float(value))
    from gi.repository import GLib
    return GLib.Variant("s", value).print_(False)


def parse_gvariant(name, text):
    kind = KEYS[name][2]
    text = text.strip()
    try:
        if kind == "bool":
            return text == "true"
        if kind == "int":
            return int(text.split()[-1])  # "uint32 24" or "24"
        if kind == "double":
            return float(text)
        from gi.repository import GLib
        return GLib.Variant.parse(GLib.VariantType.new("s"), text, None, None).get_string()
    except Exception:  # GLib.Error, ValueError, IndexError: fall back to the default
        return DEFAULTS[name]


# ---------------------------------------------------------------- keyfiles
def _parser():
    p = configparser.RawConfigParser(interpolation=None, strict=False)
    p.optionxform = str
    return p


def read_current(include_own=True):
    """Settings as GDM sees them: defaults, then every gdm.d keyfile in order.

    With include_own=False, this tool's keyfile is skipped: that gives the
    values the system would use without any changes made here.
    """
    values = dict(DEFAULTS)
    for path in sorted(glob.glob(os.path.join(DB_DIR, "*"))):
        if not os.path.isfile(path) or (not include_own and os.path.basename(path) == KEYFILE):
            continue
        p = _parser()
        try:
            p.read(path, encoding="utf-8")
        except (configparser.Error, OSError, UnicodeDecodeError):
            continue
        for name, (group, key, _, _) in KEYS.items():
            if p.has_option(group, key):
                values[name] = parse_gvariant(name, p.get(group, key))
    return values


def read_own_logo():
    """The logo set in this tool's own keyfile.

    None when the keyfile does not set one (the shipped logo applies), and
    "" when the user explicitly removed the logo.
    """
    p = _parser()
    try:
        p.read(os.path.join(DB_DIR, KEYFILE), encoding="utf-8")
    except (configparser.Error, OSError, UnicodeDecodeError):
        return None
    group, key, _, _ = KEYS["logo"]
    return parse_gvariant("logo", p.get(group, key)) if p.has_option(group, key) else None


def render_keyfile(values):
    """Keyfile text for the given (already validated) values."""
    groups = {}
    for name, value in values.items():
        group, key, _, _ = KEYS[name]
        groups.setdefault(group, []).append("%s=%s" % (key, gvariant(name, value)))
    out = ["# Written by GDM Login Tool. Changes here are replaced when you press Apply.\n"]
    for group in sorted(groups):
        out.append("[%s]\n%s\n" % (group, "\n".join(groups[group])))
    return "\n".join(out)


# ---------------------------------------------------------------- autologin
def read_autologin():
    p = _parser()
    try:
        p.read(CUSTOM_CONF, encoding="utf-8")
    except (configparser.Error, OSError):
        return False, ""
    enabled = p.get("daemon", "AutomaticLoginEnable", fallback="false").strip().lower() == "true"
    return enabled, p.get("daemon", "AutomaticLogin", fallback="").strip()


def login_users():
    """People who can log in: uid 1000+ with a real shell."""
    out = []
    for u in pwd.getpwall():
        if 1000 <= u.pw_uid < 60000 and not u.pw_shell.endswith(("nologin", "false")):
            out.append(u.pw_name)
    return sorted(out)


def full_name(login):
    """The name GDM shows for an account: GECOS full name, else the login name."""
    try:
        return pwd.getpwnam(login).pw_gecos.split(",")[0].strip() or login
    except KeyError:
        return login


def icon_themes():
    return _themes(cursors=False)


def cursor_themes():
    return _themes(cursors=True)


def _themes(cursors):
    found = set()
    # Only system-wide themes: GDM can't see anything in a home folder.
    for base in (os.environ.get("GDM_TOOL_ICONS", "/usr/share/icons"),):
        try:
            names = os.listdir(base)
        except OSError:
            continue
        for n in names:
            path = os.path.join(base, n)
            if cursors:
                if os.path.isdir(os.path.join(path, "cursors")):
                    found.add(n)
            elif os.path.isfile(os.path.join(path, "index.theme")) and n not in ("default", "hicolor"):
                if any(os.path.isdir(os.path.join(path, d)) and d != "cursors"
                       for d in os.listdir(path)):
                    found.add(n)
    return sorted(found, key=str.lower)
