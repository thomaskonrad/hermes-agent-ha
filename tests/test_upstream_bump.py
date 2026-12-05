"""Tests for scripts/upstream_bump.py: the upstream detector, the app version rule and the pin rewriter.

Network calls are replaced with fakes, so these tests are deterministic and do
not depend on the live Docker Hub or GitHub state.
"""

from __future__ import annotations

import importlib.util
import pathlib
import urllib.parse

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("upstream_bump", ROOT / "scripts" / "upstream_bump.py")
ub = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ub)

DIGEST = "a" * 64
PIN_HERMES_0_23_4 = (
    'FROM nousresearch/hermes-agent:v0.23.4-desktop@sha256:' + "b" * 64 + "\n"
)


def _make_repo(tmp_path, monkeypatch, app_version="0.1.0", pin=PIN_HERMES_0_23_4):
    app = tmp_path / "hermes_agent"
    app.mkdir()
    (app / "Dockerfile").write_text(pin, encoding="utf-8")
    (app / "config.yaml").write_text(f'name: x\nversion: "{app_version}"\n', encoding="utf-8")
    (app / "CHANGELOG.md").write_text(
        "<!-- comment -->\n## " + app_version + "\n\n- Old entry.\n", encoding="utf-8"
    )
    monkeypatch.setattr(ub, "DOCKERFILE", app / "Dockerfile")
    monkeypatch.setattr(ub, "CONFIG", app / "config.yaml")
    monkeypatch.setattr(ub, "CHANGELOG", app / "CHANGELOG.md")
    return app


@pytest.fixture
def repo(tmp_path, monkeypatch):
    return _make_repo(tmp_path, monkeypatch)


def _fake_feeds(monkeypatch, tag="v0.23.5", prerelease=False, draft=False,
                archs=("amd64", "arm64"), digest=f"sha256:{DIGEST}"):
    """Route each endpoint to its own fake answer, so both calls can be faked at once."""
    release = {"tag_name": tag, "prerelease": prerelease, "draft": draft}
    index = {"digest": digest, "images": [{"architecture": a} for a in archs]}

    def route(url):
        host = urllib.parse.urlsplit(url).hostname
        if host == "api.github.com":
            return release
        if host == "hub.docker.com":
            return index
        raise AssertionError(f"unexpected URL in test: {url}")

    monkeypatch.setattr(ub, "_get_json", route)


def _fake_release(monkeypatch, tag, prerelease=False, draft=False):
    _fake_feeds(monkeypatch, tag=tag, prerelease=prerelease, draft=draft)


def _fake_index(monkeypatch, archs=("amd64", "arm64"), digest=f"sha256:{DIGEST}"):
    _fake_feeds(monkeypatch, archs=archs, digest=digest)


# --- upstream detection -----------------------------------------------------

def test_newest_stable_release_is_picked(monkeypatch):
    _fake_release(monkeypatch, "v0.23.5")
    assert ub.latest_stable_upstream() == "v0.23.5"


def test_prerelease_is_refused(monkeypatch):
    _fake_release(monkeypatch, "v0.23.6", prerelease=True)
    with pytest.raises(ub.Refused, match="prerelease"):
        ub.latest_stable_upstream()


def test_draft_is_refused(monkeypatch):
    _fake_release(monkeypatch, "v0.23.6", draft=True)
    with pytest.raises(ub.Refused, match="draft"):
        ub.latest_stable_upstream()


@pytest.mark.parametrize("tag", ["v0.23.5+canary.20261120", "rc.1-v0.23.5", "0.23.5", "latest"])
def test_non_stable_tag_formats_are_refused(monkeypatch, tag):
    _fake_release(monkeypatch, tag)
    with pytest.raises(ub.Refused):
        ub.latest_stable_upstream()


def test_index_missing_an_architecture_is_refused(monkeypatch):
    _fake_index(monkeypatch, archs=("arm64",))
    with pytest.raises(ub.Refused, match="missing architectures"):
        ub.desktop_index("v0.23.5")


def test_index_without_digest_is_refused(monkeypatch):
    _fake_index(monkeypatch, digest="")
    with pytest.raises(ub.Refused, match="no index digest"):
        ub.desktop_index("v0.23.5")


# --- app version rule -------------------------------------------------------

@pytest.mark.parametrize("upstream", ["0.23.5", "0.23.10", "0.24.2", "1.0.0"])
def test_new_release_uses_exact_upstream_version(upstream):
    assert ub.next_app_version("0.1.4", "0.23.4", upstream) == upstream


@pytest.mark.parametrize("upstream", ["0.23.4", "0.23.3"])
def test_non_advancing_pin_is_not_a_bump(upstream):
    with pytest.raises(ub.Refused, match="not newer"):
        ub.next_app_version("0.1.0", "0.23.4", upstream)


@pytest.mark.parametrize("bad", ["0.1", "v0.1.0", "0.1.0-rc1", "0.1.0.0", "x.y.z"])
def test_malformed_versions_are_refused(bad):
    with pytest.raises(ub.Refused, match="X.Y.Z"):
        ub.next_app_version(bad, "0.23.4", "0.23.5")


# --- pin rewriter -----------------------------------------------------------

def test_bump_mirrors_upstream_patch(repo, monkeypatch):
    _fake_feeds(monkeypatch, tag="v0.23.5")
    assert ub.bump() == 0
    text = (repo / "Dockerfile").read_text(encoding="utf-8")
    assert f"FROM nousresearch/hermes-agent:v0.23.5-desktop@sha256:{DIGEST}" in text
    assert 'version: "0.23.5"' in (repo / "config.yaml").read_text(encoding="utf-8")


def test_bump_writes_the_changelog_entry_the_app_version_needs(repo, monkeypatch):
    # Regression: the sync bumped config.yaml to 0.1.3 without a CHANGELOG entry,
    # so tests/test_metadata.py failed and the daily sync failed.
    _fake_feeds(monkeypatch, tag="v0.23.5")
    assert ub.bump() == 0
    changelog = (repo / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "## 0.23.5\n" in changelog
    assert "Runs Hermes Agent 0.23.5 (was 0.23.4)" in changelog
    assert "No other app changes" not in changelog
    # The new entry sits above the old one.
    assert changelog.index("## 0.23.5") < changelog.index("## 0.1.0")


def test_bump_rolls_unreleased_notes_into_new_release(repo, monkeypatch):
    path = repo / "CHANGELOG.md"
    prefix = "<!-- comment -->\n"
    history = "## 0.1.0\n\n- Old entry.\n"
    notes = "### Fixes\n\n- Fixed login.\n  Includes the sidebar.\n- Updated help.\n"
    path.write_text(prefix + "## Unreleased\n\n" + notes + "\n" + history, encoding="utf-8")
    _fake_feeds(monkeypatch, tag="v0.23.5")
    assert ub.bump() == 0
    text = path.read_text(encoding="utf-8")
    assert text.startswith(prefix) and text.endswith(history)
    released = text.split("## 0.23.5\n", 1)[1].removesuffix(history)
    assert "\n## " not in released  # notes belong to this version, not a later heading
    assert notes in released
    assert text.count(notes) == 1
    assert "Runs Hermes Agent 0.23.5 (was 0.23.4)" in released


def test_changelog_entry_is_added_only_once(repo, monkeypatch):
    _fake_feeds(monkeypatch, tag="v0.23.5")
    assert ub.bump() == 0
    once = (repo / "CHANGELOG.md").read_text(encoding="utf-8")
    assert ub.changelog_with_entry(once, "0.23.5", "0.23.4", "0.23.5") == once


def test_check_and_bump_accept_upstream_major(repo, monkeypatch, capsys):
    _fake_feeds(monkeypatch, tag="v1.0.0")
    assert ub.check() == 0
    assert capsys.readouterr().out == "update-available: 0.23.4 -> 1.0.0\n"
    assert ub.bump() == 0
    assert 'version: "1.0.0"' in (repo / "config.yaml").read_text(encoding="utf-8")
    assert f"v1.0.0-desktop@sha256:{DIGEST}" in (repo / "Dockerfile").read_text(encoding="utf-8")
    assert "## 1.0.0\n" in (repo / "CHANGELOG.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("app", ["0.1.0", "0.23.4", "0.23.4.2"])
@pytest.mark.parametrize("command", ["check", "bump"])
def test_unchanged_pin_is_a_noop(tmp_path, monkeypatch, capsys, app, command):
    repo = _make_repo(tmp_path, monkeypatch, app_version=app)
    _fake_feeds(monkeypatch, tag="v0.23.4", digest="")
    before = {path: path.read_bytes() for path in repo.iterdir()}
    assert ub.main([command]) == 0
    assert capsys.readouterr().out == "up-to-date: 0.23.4\n"
    assert {path: path.read_bytes() for path in repo.iterdir()} == before


def test_next_upstream_release_replaces_local_hotfix(tmp_path, monkeypatch):
    repo = _make_repo(tmp_path, monkeypatch, app_version="0.23.4.12")
    _fake_feeds(monkeypatch, tag="v0.23.5")
    assert ub.check() == 0
    assert ub.bump() == 0
    assert 'version: "0.23.5"' in (repo / "config.yaml").read_text(encoding="utf-8")


@pytest.mark.parametrize("command", ["check", "bump"])
@pytest.mark.parametrize("app, tag", [
    ("0.1.0", "v0.23.3"),    # would downgrade the upstream pin
    ("0.23.10", "v0.23.5"),  # would downgrade the app version
    ("0.23.5", "v0.23.5"),   # would reuse an app version for a different image
])
def test_unsafe_mirror_is_refused_without_writes(tmp_path, monkeypatch, command, app, tag):
    repo = _make_repo(tmp_path, monkeypatch, app_version=app)
    _fake_feeds(monkeypatch, tag=tag)
    before = {path: path.read_bytes() for path in repo.iterdir()}
    assert ub.main([command]) == 1
    assert {path: path.read_bytes() for path in repo.iterdir()} == before


def test_refusal_changes_nothing(repo, monkeypatch):
    _fake_feeds(monkeypatch, tag="v0.23.5", archs=("arm64",))
    before_df = (repo / "Dockerfile").read_text(encoding="utf-8")
    before_cfg = (repo / "config.yaml").read_text(encoding="utf-8")
    with pytest.raises(ub.Refused):
        ub.bump()
    assert (repo / "Dockerfile").read_text(encoding="utf-8") == before_df
    assert (repo / "config.yaml").read_text(encoding="utf-8") == before_cfg


# --- token handling ---------------------------------------------------------

@pytest.mark.parametrize(
    "url, sends_token",
    [
        ("https://api.github.com/repos/NousResearch/hermes-agent/releases/latest", True),
        # A substring match would have sent the token to these hosts.
        ("https://example.invalid/?x=api.github.com", False),
        ("https://api.github.com.example.invalid/releases", False),
    ],
)
def test_token_is_sent_only_to_the_github_api(monkeypatch, url, sends_token):
    monkeypatch.setenv("GH_TOKEN", "FAKE-TEST-GH-TOKEN")
    seen = {}

    class _Resp:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def fake_urlopen(request, timeout):
        seen["auth"] = request.get_header("Authorization")
        return _Resp()

    monkeypatch.setattr(ub.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(ub.json, "load", lambda resp: {})
    ub._get_json(url)
    if sends_token:
        assert seen["auth"] == "Bearer FAKE-TEST-GH-TOKEN"
    else:
        assert seen["auth"] is None
