"""The preview is independently installable from source, never a release job."""

from fnmatch import fnmatchcase
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / 'hermes_agent'


def test_preview_identity_and_source_build():
    cfg = yaml.safe_load((APP / 'config.yaml').read_text())
    assert cfg['name'] == 'Hermes Delegation (Verification)'
    assert cfg['slug'] == 'hermes_delegation_verify'
    assert cfg['panel_admin'] is True
    assert cfg['boot'] == 'manual'
    assert 'image' not in cfg  # Supervisor must build the checked-out branch.
    assert not any((APP / ('build.' + ext)).exists() for ext in ('yaml', 'yml', 'json'))
    assert not list(APP.glob('Dockerfile.*'))  # No per-architecture FROM override.
    assert cfg['environment']['HERMES_DASHBOARD'] == '0'
    assert cfg['environment']['HERMES_GATEWAY_BOOTSTRAP_STATE'] == 'running'


def test_preview_push_has_only_read_only_verification():
    workflows = ROOT / '.github/workflows'
    triggered = {}
    for path in workflows.glob('*.yaml'):
        workflow = yaml.safe_load(path.read_text())
        events = workflow[True]  # PyYAML reads the unquoted `on` key as True.
        if 'push' not in events:
            continue
        push = (events.get('push') or {}) if isinstance(events, dict) else {}
        if 'tags' in push and 'branches' not in push:
            continue
        if (any(fnmatchcase('webapp-test', ref) for ref in push.get('branches', ['*']))
                and not any(fnmatchcase('webapp-test', ref) for ref in push.get('branches-ignore', []))):
            triggered[path.name] = workflow
    assert set(triggered) == {'webapp-test.yaml'}
    preview = triggered['webapp-test.yaml']
    assert preview[True] == {'push': {'branches': ['webapp-test', 'verify-haos-delegation-stage']}}
    sync = yaml.safe_load((workflows / 'upstream-sync.yaml').read_text())
    assert sync['jobs']['detect']['if'] == "github.ref == 'refs/heads/main'"
    assert preview['permissions'] == {'contents': 'read'}
    for job in preview['jobs'].values():
        assert job.get('permissions', preview['permissions']) == {'contents': 'read'}
        assert 'uses' not in job, 'no delegation to a publishing workflow'
        for step in job['steps']:
            assert 'secrets.' not in str(step) and 'upload-artifact' not in str(step)
            if step.get('uses', '').startswith('actions/checkout@'):
                assert step['with']['persist-credentials'] is False
