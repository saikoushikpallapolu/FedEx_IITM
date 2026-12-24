"""Single-origin evidence. A late timestamp cannot prove a root cause."""

import secrets
from datetime import UTC, datetime

import psycopg

from . import discovery


def targets(graph):
    choices = [
        {
            "id": c["id"],
            "node": n["id"],
            "label": f"{n['schema']}.{n['name']}.{c['name']}",
        }
        for n in graph["nodes"]
        for c in n["columns"]
        if c["indexed"]
    ]
    priority = [
        "published_at",
        "processed_at",
        "received_at",
        "updated_at",
        "created_at",
    ]
    return sorted(
        choices,
        key=lambda t: next(
            (i for i, x in enumerate(priority) if t["label"].endswith("." + x)), 99
        ),
    )


def initial(graph, target, seconds):
    return {
        "graph": graph,
        "target": target,
        "seconds": seconds,
        "status": "Waiting",
        "samples": [],
        "reports": [],
        "late": 0,
        "fresh": 0,
        "failures": 0,
        "paused": False,
    }


def record(s, graph, now, last):
    s["failures"] = 0
    age = (now - last).total_seconds() if last else None
    sample = {
        "at": now.isoformat(),
        "latest": last.isoformat() if last else None,
        "age": age,
    }
    s["samples"] = (s["samples"] + [sample])[-20:]
    s["checks"] = [
        ["Read-only access", "Verify login and permissions", "Passed"],
        [
            "Schema",
            "Compare visible metadata with the approved baseline",
            "Matched"
            if graph == s["graph"]
            else "Visible metadata differs. Check grants and schema.",
        ],
        [
            "Freshness",
            f"Compare latest timestamp with {s['seconds']}s target",
            f"{age:.1f}s old" if last else "No visible timestamp",
        ],
    ]
    if age is None or age < 0:
        s.update(
            status="No visible data" if age is None else "Check clock skew",
            late=0,
            fresh=0,
        )
        return
    incident = next((r for r in s["reports"] if not r.get("recovered")), None)
    if age > s["seconds"]:
        s.update(late=s["late"] + 1, fresh=0, status="Late sample")
        if s["late"] >= 2 or incident:
            s["status"] = "Stale output"
            if not incident:
                checks = s["checks"] + [
                    [
                        "Delayed output",
                        "Test two consecutive late observations",
                        "Supported",
                    ],
                    [
                        "Upstream failure",
                        "Check job logs and dependency telemetry",
                        "Unavailable",
                    ],
                ]
                incident = {
                    "id": secrets.token_hex(10),
                    "opened": sample["at"],
                    "target": s["target"],
                    "evidence": s["samples"][-2:],
                    "checks": checks,
                    "threshold": s["seconds"],
                    "cause": "Insufficient evidence · one database source",
                    "action": "Check the writer schedule, logs and permissions before retrying the job.",
                    "review": "Pending",
                }
                s["reports"] = ([incident] + s["reports"])[:25]
            incident["last_late"] = sample["latest"]
        return
    s.update(late=0, fresh=s["fresh"] + 1)
    if incident:
        s["status"] = "Verifying recovery"
        if graph != s["graph"] or sample["latest"] <= incident["last_late"]:
            s["fresh"] = 0
        elif s["fresh"] >= 2:
            incident.update(recovered=sample["at"], verification=s["samples"][-2:])
            s["status"] = "Recovered"
    else:
        s["status"] = "Learning" if s["fresh"] == 1 else "Healthy"


def poll(s, params):
    s["attempt"] = datetime.now(UTC).isoformat()
    try:
        record(s, *discovery.read(params, s["target"]["id"]))
    except (psycopg.Error, OSError, ValueError, LookupError, OverflowError) as exc:
        s.update(fresh=0, late=0, failures=s["failures"] + 1)
        if isinstance(exc, LookupError):
            s["status"] = "Target changed or inaccessible"
        elif isinstance(
            exc,
            (
                PermissionError,
                psycopg.errors.InvalidPassword,
                psycopg.errors.InsufficientPrivilege,
            ),
        ):
            s.update(status="Access denied", paused=True)
        else:
            s["status"] = "Connection issue"
        s["checks"] = [["Probe", "Revalidate access, schema and time", s["status"]]]
