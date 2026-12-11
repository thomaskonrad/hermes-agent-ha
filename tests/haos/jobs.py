"""Classify Supervisor's documented job state, not the HTTP request lifetime."""


def result(info):
    if info['done'] is not True:
        return 'running'
    return 'failed' if info['errors'] else 'completed'
