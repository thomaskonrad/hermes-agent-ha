"""Outbound-only maintenance inbox. Install a reviewed copy, never pull code at runtime."""
import json
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

EVENTS = {"issues": "issue", "workflow_run": "failed", "schedule": "debt",
          "workflow_dispatch": "manual"}


def marker(row):
    kind = EVENTS.get(row.get("event"))
    number = row.get("id")
    if (not kind or type(number) is not int or not 0 < number < 2**63
            or row.get("head_branch") != "main" or row.get("conclusion") != "success"):
        return None
    match = re.fullmatch(rf"maintenance {kind} ([1-9][0-9]{{0,17}})", row["display_title"])
    if match:
        return number, kind, int(match[1])
    return None


def inbox(path, rows, ack=None):
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE IF NOT EXISTS queue "
                   "(id INTEGER PRIMARY KEY, kind TEXT, source INTEGER, done INTEGER DEFAULT 0)")
        for row in rows:
            item = marker(row)
            if item:
                db.execute("INSERT OR IGNORE INTO queue(id,kind,source) VALUES(?,?,?)", item)
        if ack is not None:
            db.execute("UPDATE queue SET done=1 WHERE id=?", (ack,))
        first = db.execute("SELECT id,kind,source FROM queue WHERE done=0 ORDER BY id LIMIT 1").fetchone()
        return " ".join(map(str, first)) if first else '{"wakeAgent":false}'


def topics(report):
    words = set(re.findall("[a-z]+", f"{report.get('title')} {report.get('body')}".lower()))
    allowed = {"ingress", "docker", "nginx", "startup", "backup", "config", "dashboard",
               "dependencies", "tests", "update", "access", "documentation", "build"}
    return ",".join(sorted(allowed & words)) or "general"


def describe(item):
    if " issue " in item:
        number = int(item.split()[2])
        result = subprocess.run(["gh", "api", f"repos/thomaskonrad/hermes-agent-ha/issues/{number}"],
                                capture_output=True, check=True, timeout=15)
        return item + " " + topics(json.loads(result.stdout))
    return item


def fetch():
    endpoint = ("repos/thomaskonrad/hermes-agent-ha/actions/workflows/maintenance.yaml/"
                "runs?branch=main&status=success&per_page=100")
    result = subprocess.run(["gh", "api", "--paginate", "--slurp", endpoint],
                            capture_output=True, check=True, timeout=40)
    return [row for page in json.loads(result.stdout) for row in page["workflow_runs"]]


if __name__ == "__main__":
    path = Path(__file__).with_suffix(".sqlite3")
    if len(sys.argv) == 3 and sys.argv[1] == "ack":
        inbox(path, [], int(sys.argv[2]))
    elif len(sys.argv) == 1:
        print(describe(inbox(path, fetch())))
    else:
        sys.exit(2)
