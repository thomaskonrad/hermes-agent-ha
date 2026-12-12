"""Structural guards complement the live gateway and nginx tests in the image."""
from pathlib import Path

CONF = Path(__file__).resolve().parents[1] / "hermes_agent/rootfs/etc/hermes-webapp"


def test_access_checks_apply_to_every_proxied_route():
    server = (CONF / "nginx.conf").read_text().split("server {", 1)[1]
    directives = server.split("location =", 1)[0]
    assert "include /run/hermes-ingress/supervisor-access.conf;" in directives
    assert "include /etc/hermes-webapp/owner-gate.nginx;" in directives
    assert "deny all;" in directives
    for forbidden in ("allow all;", "real_ip_header", "set_real_ip_from"):
        assert forbidden not in server
