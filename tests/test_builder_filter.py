"""Exercise the builder's app selection and release gates without publishing."""

from __future__ import annotations

import json
import os
import pathlib
import subprocess

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
BUILDER = ROOT / ".github" / "workflows" / "builder.yaml"
WORKFLOW = yaml.safe_load(BUILDER.read_text(encoding="utf-8"))
JOBS = WORKFLOW["jobs"]


def _step(job, step_id):
    return next(s for s in JOBS[job]["steps"] if s.get("id") == step_id)


def test_release_compares_with_pr_base_or_previous_main_on_push():
    # On a synchronize event, `before` is the old feature tip, not main.
    assert _step("init", "version")["env"]["BASE_SHA"] == (
        "${{ github.event.pull_request.base.sha || github.event.before }}"
    )


def test_publish_requires_a_verified_version_changing_push():
    # PyYAML reads the unquoted Actions key 'on' as True.
    assert set(WORKFLOW[True]) == {"pull_request", "push"}
    assert WORKFLOW[True]["push"]["branches"] == ["main"]
    assert JOBS["verify"]["if"] == "needs.init.outputs.version_changed == 'true' && github.event_name == 'push'"
    build = JOBS["build-app"]
    assert set(build["needs"]) == {"init", "verify"}
    assert build["with"]["publish"] == "${{ needs.verify.result == 'success' }}"


@pytest.mark.parametrize(("changed", "expected"), [
    ("README.md", []),
    ("hermes_agent/config.yaml", ["hermes_agent"]),
    ("hermes_agent/Dockerfile", ["hermes_agent"]),
    (".github/workflows/builder.yaml", ["hermes_agent", "other_app"]),
])
def test_filter_changed_apps(tmp_path, changed, expected):
    output = tmp_path / "outputs"
    subprocess.run(["bash", "-eo", "pipefail", "-c", _step("init", "filter")["run"]], env={
        "PATH": os.environ["PATH"],
        "APPS": "hermes_agent other_app",
        "MONITORED_FILES": WORKFLOW["env"]["MONITORED_FILES"],
        "CHANGED_FILES": changed,
        "GITHUB_OUTPUT": str(output),
    }, check=True)
    values = dict(line.split("=", 1) for line in output.read_text().splitlines())
    assert values["changed"] == ("true" if expected else "false")
    assert json.loads(values.get("changed_apps", "[]")) == expected


@pytest.mark.parametrize(("old", "new", "expected"), [
    ("0.1.4", "0.23.6", "true"),  # migration, already pinned to 0.23.6
    ("0.23.6", "0.23.6", "false"),  # routine maintenance
    ("0.23.6.1", "0.23.6.1", "false"),
    ("0.23.6", "0.23.6.1", "true"),
    ("0.23.6.9", "0.23.6.10", "true"),
    ("0.23.9.2", "0.23.10", "true"),
    ("0.23.6", "0.23.5", None),
    ("0.23.6.2", "0.23.6.1", None),
    ("0.23.6.1", "0.23.6", None),
    ("0.23.6", "0.23.6.2", None),
    ("0.23.6.1", "0.23.6.3", None),
    ("0.23.6.2", "0.23.7.1", None),
    ("0.23.6", "0.23.6.0", None),
    ("0.23.6", "0.23.6.01", None),
    ("0.23.6", "0.023.7", None),
    ("0.23.6", "0.23.7-rc1", None),
    ("0.23", "0.23", None),
    ("", "0.23.6", None),
])
def test_release_transition(old, new, expected):
    result = subprocess.run(["python3", ROOT / "scripts/release_transition.py", old, new],
                            capture_output=True, text=True)
    if expected is None:
        assert result.returncode == 1 and not result.stdout
    else:
        assert result.returncode == 0, result.stderr
        assert result.stdout.strip() == f"changed={expected}"


@pytest.mark.parametrize(("last_name", "last_conclusion", "exit_code"), [
    ("Lint app hermes_agent", "success", 0),
    ("Lint app hermes_agent", "skipped", 1),
    ("Lint app hermes_agent", "failure", 1),
    ("Host unit tests", "success", 99),  # duplicate host check, lint still missing
])
def test_verify_requires_every_named_check(last_name, last_conclusion, exit_code):
    checks = [{"name": name, "status": "completed", "conclusion": "success",
               "app": {"slug": "github-actions"}}
              for name in ("Host unit tests", "Image amd64", "Image aarch64", last_name)]
    checks[-1]["conclusion"] = last_conclusion
    # Apply gh's --jq query to a local response; stop at the first poll delay.
    prelude = 'gh() { jq -cr "${@: -1}" <<< "$CHECKS"; }; sleep() { exit 99; };\n'
    (step,) = JOBS["verify"]["steps"]
    result = subprocess.run(["bash", "-c", prelude + step["run"]], env={
        "PATH": os.environ["PATH"], "CHECKS": json.dumps({"check_runs": checks}),
        "GITHUB_REPOSITORY": "owner/repo", "GITHUB_SHA": "abc",
    })
    assert result.returncode == exit_code
