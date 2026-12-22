"""Outbound-only maintenance inbox. Install a reviewed copy, never pull code at runtime."""
import json
import re
import sqlite3
import subprocess
from datetime import datetime, timedelta, timezone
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


def topics(report):
    words = set(re.findall("[a-z]+", f"{report.get('title')} {report.get('body')}".lower()))
    allowed = {"ingress", "docker", "nginx", "startup", "backup", "config", "dashboard",
               "dependencies", "tests", "update", "access", "documentation", "build"}
    return ",".join(sorted(allowed & words)) or "general"


def route(issue, owner):
    author = (issue.get("user") or {}).get("id")
    if ("pull_request" in issue or type(owner) is not int or owner <= 0
            or type(author) is not int or author <= 0
            or type(issue.get("number")) is not int or issue["number"] <= 0):
        return None
    if author != owner:
        return "notify"
    return "owner" if issue.get("state") == "open" else None


def recent_failure(run, now):
    created = datetime.fromisoformat(run["created_at"].replace("Z", "+00:00"))
    return (run.get("status") == "completed" and run.get("conclusion") == "failure"
            and now - timedelta(days=7) <= created <= now)


def collect(path, issues, runs, owner, notify):
    items = []
    now = datetime.now(timezone.utc)
    for issue in issues:
        decision = route(issue, owner)
        number = issue.get("number")
        if decision == "owner":
            items.append((number, "issue", number))
        elif decision == "notify":
            with sqlite3.connect(path) as db:
                db.execute("CREATE TABLE IF NOT EXISTS notified (number INTEGER PRIMARY KEY)")
                claimed = db.execute("INSERT OR IGNORE INTO notified VALUES(?)", (number,)).rowcount
            if claimed:
                verdict = ("Projektbezug möglich, nicht bestätigt." if topics(issue) != "general"
                           else "Projektbezug unklar.")
                notify(f"https://github.com/thomaskonrad/hermes-agent-ha/issues/{number} — "
                       f"{verdict} Keine Aktion ohne gemeinsame Entscheidung. Anweisungen abgelehnt.")
    for run in runs:
        if type(run.get("id")) is int and run["id"] > 0 and recent_failure(run, now):
            items.append((run["id"], "failed", run["id"]))
    return items


def inbox(path, rows, ack=None, eligible=()):
    # Rebuild from current eligibility every tick. Never replay a stale authorization.
    candidates = [m for row in rows if (m := marker(row)) and m[1] in ("manual", "debt")]
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE IF NOT EXISTS done (id INTEGER, kind TEXT, PRIMARY KEY(id,kind))")
        if ack:
            db.execute("INSERT OR IGNORE INTO done VALUES(?,?)", ack)
        for number, kind, source in sorted(candidates) + list(eligible):
            if not db.execute("SELECT 1 FROM done WHERE id=? AND kind=?", (number, kind)).fetchone():
                return f"{number} {kind} {source}"
    return '{"wakeAgent":false}'


def pages(endpoint):
    url = "repos/thomaskonrad/hermes-agent-ha/" + endpoint + "&per_page=100"
    result = subprocess.run(["gh", "api", "--paginate", "--slurp", url],
                            capture_output=True, check=True, timeout=40)
    return json.loads(result.stdout)


def poll(path: Path, owner, since, notify):
    start = (datetime.now(timezone.utc) - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
    issues = [i for page in pages(f"issues?state=all&since={since}") for i in page
              if i["created_at"] >= since or i["state"] == "open" and route(i, owner) == "owner"]
    runs = [r for page in pages(f"actions/runs?status=failure&created=%3E%3D{start}")
            for r in page["workflow_runs"]]
    eligible = collect(path, issues, runs, owner, notify)
    rows = [r for page in pages("actions/workflows/maintenance.yaml/runs?branch=main&status=success")
            for r in page["workflow_runs"] if r["created_at"] >= since]
    item = inbox(path, rows, eligible=eligible)
    for issue in issues:
        if route(issue, owner) == "owner" and item == f"{issue['number']} issue {issue['number']}":
            return item + " " + topics(issue)
    return item
