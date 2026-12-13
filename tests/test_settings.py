"""Run with: python3 -m pytest tests"""
import json
import os
import subprocess
import sys

import pytest

LIB = os.path.join(os.path.dirname(__file__), "..", "usr", "lib", "gdm-login-tool")
sys.path.insert(0, LIB)

from gdmtool import settings  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


@pytest.fixture
def paths(tmp_path, monkeypatch):
    env = {"GDM_TOOL_DB_DIR": str(tmp_path / "gdm.d"),
           "GDM_TOOL_CUSTOM_CONF": str(tmp_path / "custom.conf"),
           "GDM_TOOL_LOGO_DIR": str(tmp_path / "share" / "gdm-login-tool")}
    (tmp_path / "gdm.d").mkdir()
    (tmp_path / "gdm.d" / "00-hefftor").write_text(
        "[org/gnome/login-screen]\nlogo='/usr/share/pixmaps/hefftor.png'\n"
        "[org/gnome/desktop/interface]\naccent-color='purple'\ncursor-size=uint32 32\n")
    (tmp_path / "custom.conf").write_text("[daemon]\nWaylandEnable=true\n")
    monkeypatch.setattr(settings, "DB_DIR", env["GDM_TOOL_DB_DIR"])
    monkeypatch.setattr(settings, "CUSTOM_CONF", env["GDM_TOOL_CUSTOM_CONF"])
    monkeypatch.setattr(settings, "LOGO_DIR", env["GDM_TOOL_LOGO_DIR"])
    return tmp_path, env


def test_read_current_layers_keyfiles(paths):
    v = settings.read_current()
    assert v["logo"] == "/usr/share/pixmaps/hefftor.png"
    assert v["accent-color"] == "purple" and v["cursor-size"] == 32
    assert v["tap-to-click"] is True  # default


def test_validate_rejects_bad_values():
    for name, value in (("accent-color", "neon"), ("cursor-size", 5), ("icon-theme", "../x"),
                        ("logo", "/etc/shadow"), ("logo", "/usr/share/../etc/shadow"),
                        ("disable-user-list", "yes"), ("nope", 1)):
        with pytest.raises(settings.Invalid):
            settings.validate(name, value)


def test_render_round_trip(paths):
    tmp, _ = paths
    values = {"banner-message-enable": True, "banner-message-text": "Hi 'there'\nline 2",
              "cursor-size": 48, "text-scaling-factor": 1.25, "color-scheme": "prefer-dark"}
    (tmp / "gdm.d" / settings.KEYFILE).write_text(settings.render_keyfile(values))
    v = settings.read_current()
    for k, val in values.items():
        assert v[k] == val


@pytest.mark.skipif(os.geteuid() != 0, reason="the helper test needs root")
def test_helper_end_to_end(paths):
    tmp, env = paths
    logo = tmp / "staged-logo"
    logo.write_bytes(PNG)
    req = tmp / "request.json"
    req.write_text(json.dumps({
        "values": {"accent-color": "teal", "disable-user-list": True},
        "logo": {"action": "set", "file": str(logo)},
        "autologin": {"enable": False, "user": ""}}))
    r = subprocess.run([sys.executable, os.path.join(LIB, "apply-settings"), str(req)],
                       env=dict(os.environ, GDM_TOOL_TESTING="1", **env),
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    v = settings.read_current()
    assert v["accent-color"] == "teal" and v["disable-user-list"] is True
    assert v["logo"].endswith("/gdm-login-tool/logo.png")
    assert "AutomaticLoginEnable=False" in (tmp / "custom.conf").read_text()
    assert "WaylandEnable=true" in (tmp / "custom.conf").read_text()


@pytest.mark.skipif(os.geteuid() != 0, reason="the helper test needs root")
def test_helper_refuses_symlinked_logo_and_bad_values(paths):
    tmp, env = paths
    link = tmp / "evil"
    link.symlink_to("/etc/shadow")
    for body in ({"values": {}, "logo": {"action": "set", "file": str(link)}},
                 {"values": {"accent-color": "neon"}},
                 {"values": {"logo": "/etc/shadow"}, "logo": {"action": "keep"}}):
        req = tmp / "request.json"
        req.write_text(json.dumps(body))
        r = subprocess.run([sys.executable, os.path.join(LIB, "apply-settings"), str(req)],
                           env=dict(os.environ, GDM_TOOL_TESTING="1", **env),
                           capture_output=True, text=True)
        if body["values"].get("logo"):
            # "logo" in values is ignored; the keyfile keeps the shipped logo
            assert r.returncode == 0
            assert settings.read_current()["logo"] == "/usr/share/pixmaps/hefftor.png"
        else:
            assert r.returncode == 2, r.stdout
    assert not os.path.exists(env["GDM_TOOL_LOGO_DIR"])


def test_read_own_logo_tells_absent_from_cleared(paths):
    tmp, _ = paths
    assert settings.read_own_logo() is None
    (tmp / "gdm.d" / settings.KEYFILE).write_text(settings.render_keyfile({"logo": ""}))
    assert settings.read_own_logo() == ""


@pytest.mark.skipif(os.geteuid() != 0, reason="the helper test needs root")
def test_helper_keeps_cleared_logo_on_later_apply(paths):
    tmp, env = paths

    def apply(body):
        req = tmp / "request.json"
        req.write_text(json.dumps(body))
        r = subprocess.run([sys.executable, os.path.join(LIB, "apply-settings"), str(req)],
                           env=dict(os.environ, GDM_TOOL_TESTING="1", **env),
                           capture_output=True, text=True)
        assert r.returncode == 0, r.stderr

    apply({"values": {}, "logo": {"action": "clear"}})
    assert settings.read_current()["logo"] == ""
    apply({"values": {"accent-color": "teal"}, "logo": {"action": "keep"}})
    v = settings.read_current()
    assert v["logo"] == "" and v["accent-color"] == "teal"


def test_full_name_falls_back_to_login(monkeypatch):
    class Pw:
        pw_gecos = "Fix Round Tester,,,"
    monkeypatch.setattr(settings.pwd, "getpwnam", lambda n: Pw)
    assert settings.full_name("fixer") == "Fix Round Tester"
    Pw.pw_gecos = ""
    assert settings.full_name("fixer") == "fixer"
