"""Evidence-derived views. No operator-provided program or query is evaluated."""

import hashlib
import json
from datetime import timedelta, timezone
from functools import lru_cache
from pathlib import Path

from .contracts import TOOLS, Link


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, default=str).encode()
    ).hexdigest()


def versions():
    from importlib.metadata import PackageNotFoundError, version

    result = {}
    for name in ("langgraph", "fastapi", "networkx", "pydantic", "httpx", "psycopg"):
        try:
            result[name] = version(name)
        except PackageNotFoundError:
            result[name] = None
    return result


@lru_cache
def build_identity():
    root = Path(__file__).resolve().parents[3]
    files = sorted((root / "backend/app").rglob("*.py"))

    def fingerprint(paths):
        return digest(
            {
                p.relative_to(root).as_posix(): hashlib.sha256(
                    p.read_bytes()
                ).hexdigest()
                for p in paths
                if p.exists()
            }
        )

    return dict(
        code_sha256=fingerprint(files),
        package_versions=versions(),
        lock_sha256=fingerprint(
            [root / "requirements.lock", root / "frontend/package-lock.json"]
        ),
        prompt_source_sha256=fingerprint(
            [p for p in files if p.name in ("model.py", "verifier.py")]
        ),
    )


def lineage(raw, event_time):
    """Combine registry edges, consecutive trace hops and pipeline inputs/outputs."""
    edges = {}

    def add(source, target, origin, confirmed, at):
        if source == target or len(edges) >= 64:
            return
        edge = Link(source=source, target=target)
        age = (event_time - at).total_seconds()
        valid = confirmed and 0 <= age <= 1800
        key = (source, target)
        if key not in edges or valid:
            edges[key] = dict(
                edge.model_dump(),
                status="confirmed" if valid else "assumed",
                origin=origin,
                last_verified_at=at.isoformat(),
                confidence="observed" if valid else "unverified",
            )

    from datetime import datetime

    for item in raw.get("edges", [])[:32]:
        edge = Link.model_validate(item)
        at = (
            datetime.fromisoformat(item["last_verified_at"])
            if item.get("last_verified_at")
            else event_time
        )
        add(edge.source, edge.target, "registry", edge.status == "confirmed", at)
    for trace in raw.get("traces", [])[:24]:
        hops = trace["path"][:16]
        if not isinstance(hops, list):
            raise ValueError("invalid trace")
        at = datetime.fromisoformat(trace["at"]) if trace.get("at") else event_time
        for src, dst in zip(hops, hops[1:]):
            add(src, dst, "trace", trace.get("observed") is True, at)
    for job in raw.get("pipelines", [])[:16]:
        for src in job["inputs"][:8]:
            add(src, job["output"], "pipeline", job.get("verified") is True, event_time)
    return dict(
        nodes=sorted({node for pair in edges for node in pair}),
        edges=list(edges.values()),
    )


def bounds(ev):
    delta = timedelta(milliseconds=ev.provenance["clock_uncertainty_ms"])
    return ev.event_time - delta, ev.event_time + delta


def timeline(records, proofs):
    roles = {}
    for proof in proofs:
        if len(proof["ordered_ids"]) == 3:
            roles[proof["ordered_ids"][0]] = (
                "Cause" if proof["report"]["root_cause"] else "Candidate"
            )
    rows = {}
    for name, ev in sorted(records.items(), key=lambda pair: pair[1].event_time):
        key = (
            ev.provenance["source_id"],
            ev.component,
            ev.event_time,
            digest(ev.redacted_value),
        )
        if key in rows:
            rows[key]["ids"].append(ev.id)
            continue
        role = {
            "get_recent_errors": "Symptom",
            "get_metrics": "Impact",
            "get_dependencies": "Topology",
            "compare_runs": "Control",
        }.get(name, roles.get(ev.id, "Observation"))
        if (
            ev.availability != "available"
            or ev.coverage != "complete"
            or ev.freshness != "fresh"
        ):
            role = "Gap"
        lo, hi = bounds(ev)
        rows[key] = dict(
            ids=[ev.id],
            component=ev.component,
            role=role,
            tool=name,
            at=ev.event_time.astimezone(timezone.utc).isoformat(),
            captured_at=ev.captured_at.astimezone(timezone.utc).isoformat(),
            delay_ms=round((ev.captured_at - ev.event_time).total_seconds() * 1000),
            uncertainty_ms=ev.provenance["clock_uncertainty_ms"],
            overlaps=[
                x.id
                for x in records.values()
                if x.id != ev.id and bounds(x)[0] <= hi and lo <= bounds(x)[1]
            ],
        )
    return list(rows.values())


def leads(values, records, graph):
    """Quantitative open hypotheses cannot promote themselves to a diagnosis."""
    signals = values.get("get_recent_errors", {})
    names = [
        k for k in signals if k not in TOOLS["get_recent_errors"] and signals[k] > 0
    ]
    result = []
    if "get_recent_errors" in records:
        ev = records["get_recent_errors"]
        for name in names:
            control = values.get("compare_runs", {}).get(name)
            independent = (
                control is not None
                and records["compare_runs"].provenance["source_id"]
                != ev.provenance["source_id"]
            )
            result.append(
                dict(
                    title=f"Unclassified {name} at {ev.component}",
                    test="Compare this counter on an unaffected peer and a prior run.",
                    prediction="The affected run has more failures than its matched control.",
                    ids=[ev.id, records["compare_runs"].id] if independent else [ev.id],
                    status=("SUPPORTS" if signals[name] > control else "CONTRADICTS")
                    if independent
                    else "UNKNOWN",
                )
            )
    if not any(signals.values()):
        for name, measures in values.items():
            for key, baseline in measures.items():
                if (
                    not key.startswith("baseline")
                    or not isinstance(baseline, (float, int))
                    or baseline <= 0
                ):
                    continue
                metric = (
                    key.removeprefix("baseline_") if key != "baseline" else "throughput"
                )
                current = measures.get(metric)
                if current is None or 0.8 <= current / baseline <= 1.2:
                    continue
                ev = records[name]
                parents = sorted(
                    {e["source"] for e in graph["edges"] if e["target"] == ev.component}
                )
                result.append(
                    dict(
                        title=f"{metric} shifted at {ev.component} ({baseline} to {current})",
                        test="Compare upstream throughput and queue age at "
                        + (", ".join(parents) or "the nearest verified dependency"),
                        ids=[ev.id],
                        status="untested",
                    )
                )
    return result
