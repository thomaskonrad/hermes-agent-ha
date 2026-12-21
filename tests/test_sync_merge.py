"""Run the actual proposal step against a simulated, eventually consistent Checks API."""

import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SYNC = yaml.safe_load((ROOT / '.github/workflows/upstream-sync.yaml').read_text())
STEP = next(s['run'] for s in SYNC['jobs']['propose']['steps'] if 'gh pr create' in s.get('run', ''))
SHA = 'a' * 40
PR = 'https://github.com/owner/repo/pull/42'
NAMES = ['Host unit tests', 'Image amd64', 'Image aarch64', 'Lint app hermes_agent',
         'Build hermes_agent / Build amd64 image', 'Build hermes_agent / Build aarch64 image', 'CodeQL']
GREEN = [{'name': n, 'app': {'slug': 'github-advanced-security' if n == 'CodeQL' else 'github-actions'},
          'status': 'completed', 'conclusion': 'success'} for n in NAMES]


def propose(tmp_path, snapshots):
    for i, runs in enumerate(snapshots):
        (tmp_path / str(i)).write_text(json.dumps({'total_count': len(runs), 'check_runs': runs}))
    # Stub only external writes, GitHub responses and the clock. Run the real gate and jq.
    stubs = '''
    git() { case "$1" in diff) return 1;; rev-parse) echo "$SHA";; esac; }
    sleep() { poll=$((poll + 1)); }
    gh() {
      case "$1 $2" in
        'pr create') echo "$PR";;
        'pr merge') printf '%s: %s\\n' "$poll" "$*" >> "$FIX/merges"; [[ "$*" != *--auto* ]];;
        'pr checks') echo 'no checks reported' >&2; return 1;;
        api*) [[ "$GH_TOKEN" == "$CHECKS_TOKEN" && "$2" == "repos/owner/repo/commits/$SHA/check-runs?per_page=100" ]] || return 2
              local file="$FIX/$poll"; [[ -f "$file" ]] || file="$FIX/$LAST"
              cat "$file";;
        *) return 2;;
      esac
    }
    poll=0
    '''
    result = subprocess.run(['bash', '-c', stubs + STEP], cwd=ROOT, capture_output=True, text=True,
                            timeout=20, env={'PATH': os.environ['PATH'], 'FIX': str(tmp_path),
                            'LAST': str(len(snapshots) - 1), 'SHA': SHA, 'PR': PR,
                            'NEW_VERSION': '1.0.0', 'GITHUB_REPOSITORY': 'owner/repo',
                            'GH_TOKEN': 'FAKE-TEST-app', 'CHECKS_TOKEN': 'FAKE-TEST-read'})
    merges = tmp_path / 'merges'
    return result, merges.read_text().splitlines() if merges.exists() else []


def test_waits_for_late_checks_before_pinned_squash(tmp_path):
    result, merges = propose(tmp_path, [[], GREEN[:-1], [*GREEN[:-1], dict(GREEN[-1], status='queued')], GREEN])
    assert result.returncode == 0, result.stderr
    assert merges == [f'3: pr merge {PR} --squash --match-head-commit {SHA}']


def test_waits_for_updated_conclusion_while_images_are_building(tmp_path):
    building = dict(GREEN[1], status='in_progress', conclusion=None)
    early = [GREEN[0], building, *GREEN[2:-1], dict(GREEN[-1], conclusion='neutral')]
    result, merges = propose(tmp_path, [early, GREEN])
    assert result.returncode == 0, (result.stdout, result.stderr)
    assert merges == [f'1: pr merge {PR} --squash --match-head-commit {SHA}']


@pytest.mark.parametrize('conclusion', ['failure', 'cancelled', 'skipped', 'neutral'])
def test_unsuccessful_required_check_never_merges(tmp_path, conclusion):
    result, merges = propose(tmp_path, [[*GREEN[:-1], dict(GREEN[-1], conclusion=conclusion)]])
    assert result.returncode != 0 and 'Checks failed' in result.stdout
    assert f'github-advanced-security/CodeQL: {conclusion}' in result.stderr
    assert not merges


def test_missing_expected_producer_times_out_without_merge(tmp_path):
    result, merges = propose(tmp_path, [[*GREEN[:-1], dict(GREEN[-1], app={'slug': 'other'})]])
    assert result.returncode != 0 and 'Timed out' in result.stdout
    assert not merges
