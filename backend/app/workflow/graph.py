"""Relay's per-alert investigation. LangGraph controls every investigation transition."""

import asyncio
import time
from datetime import datetime, timezone
from typing import TypedDict
from uuid import uuid4

from langgraph.graph import END, START, StateGraph

from ..failure_modules.api_failure import (
    CollectedEvidenceBundle,
    evaluate_collected_evidence,
)
from ..failure_modules.api_failure.contracts_stub import (
    DependencyGraphSnapshot,
    IncidentContext,
)
from ..failure_modules.api_failure.evidence_collector import is_evidence_usable
from ..failure_modules.api_failure.redaction import detect_prompt_injection
from ..investigation.proof_engine.engine import run_proof_engine
from ..investigation.proof_engine.schemas import Hypothesis
from .context import bounds, build_identity, digest, leads, timeline
from .contracts import LABELS, TOOLS, Alert, Reader, normalize
from .model import Meter
from .playbooks import BOOKS, INDEX, evaluate, propose, rank

BASE = ["get_metrics", "compare_runs", "get_dependencies", "get_recent_errors"]


class Investigation:
    def __init__(self, alert, reader, model, seconds, max_calls):
        self.a = alert
        self.reader = reader
        self.id = "INC-" + uuid4().hex[:10].upper()
        self.start = time.monotonic()
        self.deadline = self.start + min(60, max(0.1, seconds))
        self.limit = min(20, max(0, max_calls))
        self.model = Meter(model, self.deadline)
        self.calls = []
        self.records = {}
        self.values = {}
        self.trace = []
        self.execution = []
        self.plan = {"hypotheses": [], "tools": []}
        self.round = 0
        self.reason = ""
        self.api = {}
        self.books = []
        self.active = []
        self.reports = []
        self.gaps = []
        self.reads = set()
        self.selected = BASE
        self.ranked_keys = []
        self.scores = {}
        self.warnings = []
        self.challenged = False
        self.on_step = None

    def elapsed(self):
        return round((time.monotonic() - self.start) * 1000, 2)

    def step(self, title, detail, ids=None):
        self.trace.append(
            dict(
                step=title,
                detail=detail,
                elapsed_ms=self.elapsed(),
                evidence_ids=ids or [],
            )
        )

        if self.on_step:
            self.on_step(self.trace[-1])

    async def fetch(self, name, seq):
        start = time.monotonic()
        row = dict(
            tool=name,
            label=LABELS[name],
            round=self.round,
            score=self.scores.get(name),
            evidence_id=None,
        )
        try:
            async with asyncio.timeout(
                min(2, max(0, self.deadline - time.monotonic() - 0.03))
            ):
                r = await self.reader.read(name, self.a)
            if detect_prompt_injection(str(r.data)[:10000]):
                self.warnings.append(
                    "Untrusted instructions discarded from " + LABELS[name]
                )
            ev = normalize(self.a, name, r, f"E{seq:02}")
            self.records[name] = ev
            row["evidence_id"] = ev.id
            if is_evidence_usable(ev):
                self.values[name] = ev.redacted_value
                row["status"] = "ok"
            else:
                row["status"] = (
                    ev.availability if ev.availability != "available" else "incomplete"
                )
        except TimeoutError:
            row["status"] = "timeout"
        except PermissionError:
            row["status"] = "denied"
        except LookupError:
            row["status"] = "missing"
        except ValueError as exc:
            row["status"] = "invalid"
            if str(exc) in (
                "scope",
                "clock",
                "empty",
                "inconsistent counts",
                "malformed HTTP observations",
                "invalid or ambiguous measurement",
            ):
                row["reason"] = str(exc)
        except Exception:
            row["status"] = "invalid"
        row["ms"] = round((time.monotonic() - start) * 1000, 2)
        return row

    def describe_read(self, name):
        # Explain the actual ranking inputs, including broad searches outside
        # the initial shortlist. Suggested tools alone never count as reads.
        reasons = dict(zip(self.plan["tools"], self.plan.get("reasons", [])))
        targets = [k for k in self.ranked_keys if name in INDEX[k].tools]
        return dict(
            tool=name, label=LABELS[name], round=self.round, status="reading",
            targets=[INDEX[k].title for k in targets],
            suggested=name in self.plan["tools"][:4],
            rationale=reasons.get(name) if name in self.plan["tools"][:4] else None,
        )

    def branches(self):
        verified = {p["key"] for p in self.reports if p["report"]["root_cause"]}
        signals = self.values.get("get_recent_errors", {})
        rows = []
        for key in self.books:
            b = INDEX[key]
            votes = {k: v for k, v in evaluate(b, self.values).items() if k in self.reads}
            if b.signal in signals:
                votes["get_recent_errors"] = "SUPPORTS" if signals[b.signal] else "CONTRADICTS"
            rows.append(dict(
                key=key, title=b.title, domain=b.domain, votes=votes,
                signal=b.signal, effect=b.effect, rival=b.rival,
                proposed=key in self.plan["hypotheses"][:4],
                state="confirmed" if key in verified else self.test(b),
            ))
        return rows

    async def collect(self):
        self.round += 1
        remaining = self.limit - len(self.calls)
        names = [n for n in self.selected if n in TOOLS and n not in self.reads][
            : min(4, remaining)
        ]
        visit = self.execution[-1]
        visit["checks"] = [self.describe_read(name) for name in names]
        self.reads.update(names)  # Reserve all slots before dispatch.
        rows = await asyncio.gather(
            *(self.fetch(n, len(self.calls) + i + 1) for i, n in enumerate(names))
        )
        self.calls.extend(rows)
        for check, row in zip(visit["checks"], rows):
            check.update(row)
            ev = self.records.get(row["tool"])
            if ev:
                check.update(component=ev.component, source=ev.source_ref,
                             event_time=ev.event_time.isoformat(),
                             values=self.values.get(row["tool"], {}))
        for row in rows:
            if row["status"] != "ok":
                self.gaps.append(
                    row["label"] + " (" + row.get("reason", row["status"]) + ")"
                )
        self.step(
            f"Read {len(rows)} sources",
            ", ".join(x["label"] for x in rows),
            [r["evidence_id"] for r in rows if r["evidence_id"]],
        )

    def triage(self):
        m = self.values.get("get_metrics", {})
        check = self.values.get("compare_runs", {})
        self.lag = m.get("lag_min")
        self.volume = m.get("affected_updates")
        probe = check.get("independent_lag_min")
        self.triage = "uncertain"
        self.severity = "Unrated"
        self.severity_basis = {}
        limit = self.a.threshold_min
        self.graph = self.values.get("get_dependencies", {"nodes": [], "edges": []})
        for edge in self.graph["edges"]:
            edge["source_evidence_ids"] = [self.records["get_dependencies"].id]
        downstream = sorted(
            {
                e["target"]
                for e in self.graph["edges"]
                if e.get("source") == self.a.component
            }
        )
        if (
            self.lag is not None
            and probe is not None
            and self.records["get_metrics"].component == self.a.component
            and self.records["get_metrics"].provenance["source_id"]
            != self.records["compare_runs"].provenance["source_id"]
        ):
            if min(self.lag, probe) > limit:
                self.triage = "incident"
                vol = self.volume or 0
                if vol >= 1000 or self.lag >= limit * 3:
                    self.severity = "Critical"
                    rule = "affected_updates >= 1000 or lag_min >= 3x SLA target"
                elif vol >= 300 or self.lag >= limit * 2:
                    self.severity = "High"
                    rule = "affected_updates >= 300 or lag_min >= 2x SLA target"
                elif vol >= 50 or self.lag > limit:
                    self.severity = "Medium"
                    rule = "affected_updates >= 50 or lag_min > SLA target"
                else:
                    self.severity = "Low"
                    rule = "confirmed SLA breach with minor volume"
                self.severity_basis = dict(
                    component=self.a.component,
                    component_criticality="high" if downstream else "standard",
                    downstream_dependencies=downstream,
                    downstream_count=len(downstream),
                    lag_min=self.lag,
                    sla_target_min=limit,
                    lag_ratio=round(self.lag / limit, 2) if limit > 0 else None,
                    affected_updates=self.volume,
                    rule=rule,
                    summary=(
                        f"{self.severity}: {self.a.component} lag {self.lag} min vs "
                        f"{limit} min SLA ({vol} affected updates, {len(downstream)} downstream dependencies)"
                    ),
                )
            elif (
                max(self.lag, probe) <= limit
                and self.volume == 0
                and check.get("completed_scans", 0) > 0
                and TOOLS["get_recent_errors"]
                <= self.values.get("get_recent_errors", {}).keys()
                and not any(self.values["get_recent_errors"].values())
            ):
                self.triage = "false_alarm"
                self.severity = "Normal"
                self.severity_basis = dict(
                    component=self.a.component,
                    downstream_dependencies=downstream,
                    downstream_count=len(downstream),
                    lag_min=self.lag,
                    sla_target_min=limit,
                    affected_updates=self.volume,
                    rule="two independent sources show lag <= SLA, zero affected updates, completed scans > 0, and all error counters zero",
                    summary=f"Normal: healthy activity independently verified for {self.a.component}",
                )
        if not self.severity_basis:
            self.severity_basis = dict(
                component=self.a.component,
                downstream_dependencies=downstream,
                downstream_count=len(downstream),
                lag_min=self.lag,
                sla_target_min=limit,
                affected_updates=self.volume,
                rule="independent confirmation of tracking lag unavailable or incomplete",
                summary="Unrated: insufficient independent evidence to verify SLA impact",
            )
        if self.triage == "uncertain":
            self.gaps.append("Independent confirmation of tracking lag")
        self.step(
            "Validate freshness alert",
            f"{self.triage.replace('_', ' ')} · {self.severity} · lag {self.lag} min · independent check {probe} min · target {limit} min",
            [self.records[k].id for k in BASE[:2] if k in self.values],
        )

    async def hypothesize(self):
        self.active, keys = propose(self.values)
        self.execution[-1]["signals"] = list(dict.fromkeys(INDEX[k].effect for k in self.active))
        if self.model.client and time.monotonic() + 1 < self.deadline:
            try:
                async with asyncio.timeout(
                    min(26, self.deadline - time.monotonic() - 0.1)
                ):
                    self.step(
                        "Gemini · planning",
                        "Requesting competing explanations and read-only checks",
                    )
                    self.plan = await asyncio.to_thread(
                        self.model.plan,
                        self.a.signal,
                        self.values.get("get_recent_errors", {}),
                    )
            except TimeoutError:
                self.warnings.append("Model planning timed out. Local planning used.")
        if self.model.log:
            entry = self.model.log[0]
            if entry["status"] == "ok":
                self.step(
                    "Gemini · proposed checks",
                    ", ".join(self.plan["hypotheses"])
                    + " → "
                    + ", ".join(self.plan["tools"]),
                )
            else:
                self.step(
                    "Gemini unavailable",
                    entry.get("error", "No valid response") + ". Local planning used.",
                )
        model_keys = self.plan["hypotheses"][:4]
        self.books = list(dict.fromkeys(self.active + model_keys + keys))[
            : max(4, len(self.active))
        ]
        self.execution[-1]["leads"] = leads(self.values, self.records, self.graph)
        for lead in self.execution[-1]["leads"]:
            self.step(
                "Unclassified mechanism",
                lead["title"] + " · " + lead["test"],
                lead["ids"],
            )
        self.step(
            "Generate competing explanations",
            " · ".join(INDEX[k].title for k in self.books) + " · Other mechanism",
        )

    def choose(self):
        if self.round > 1:
            changed = [f"{name} · {self.test(INDEX[name])}" for name in self.books]
            self.step("Reassess alternatives", ", ".join(changed))
        pending = self.active or self.books
        self.ranked_keys = pending
        self.scores = rank(pending, self.reads, self.plan["tools"])
        # Broaden the search if initial hypotheses lack a discriminating signal.
        if not self.scores and not self.active:
            self.ranked_keys = list(INDEX)
            self.scores = rank(list(INDEX), self.reads, self.plan["tools"])
        if (
            not self.scores
            and self.active
            and (
                self.challenged
                or all(self.test(INDEX[k]) == "contradicted" for k in self.active)
            )
        ):
            self.ranked_keys = self.books
            self.scores = rank(self.books, self.reads, self.plan["tools"])
        self.selected = list(self.scores)[:4]
        if time.monotonic() + 0.05 >= self.deadline:
            self.reason = "Deadline reached"
        elif len(self.calls) >= self.limit:
            self.reason = "Tool budget reached"
        elif not self.selected:
            self.reason = "No additional discriminating checks"
        elif self.round >= 5:
            self.reason = "Round limit reached"
        else:
            self.step(
                "Plan next checks",
                "Ranked by alternatives separated, reliability and cost. "
                + ", ".join(LABELS[t] for t in self.selected),
            )

    def specialist(self):
        if not any(INDEX[k].api_relation for k in self.active):
            return
        symptom = self.records["get_recent_errors"].component
        upstream = next(
            (e["source"] for e in self.graph["edges"] if e["target"] == symptom), None
        )
        context = IncidentContext(
            incident_id=self.id,
            component=symptom,
            target_service=upstream,
            run=self.a.run,
            alert_ids=[self.a.alert_id],
            symptoms=[
                dict(
                    id="S" + str(i),
                    type={
                        "throttled": "http_429",
                        "service_errors": "http_503",
                        "rejected_auth": "http_401",
                    }.get(s, s),
                    description=s,
                    component=symptom,
                )
                for i, s in enumerate(
                    dict.fromkeys(INDEX[k].signal for k in self.active)
                )
            ],
            time_window=self.a.window,
        )
        bundle = CollectedEvidenceBundle(
            evidence=list(self.records.values()),
            evidence_by_tool={n: [ev] for n, ev in self.records.items()},
            dependency_graph=DependencyGraphSnapshot.model_validate(self.graph),
        )
        findings = evaluate_collected_evidence(context, bundle)
        self.api = findings.model_dump(
            mode="json",
            include={
                "candidate_causal_edges",
                "prediction_results",
                "warnings",
                "hypotheses",
            },
        )
        for h in self.api["hypotheses"]:
            needed = h.pop("requires_corroboration", [])
            h["required_reads"] = needed
            h["resolved_ids"] = [self.records[t].id for t in needed if t in self.values]
        self.step(
            "Check API mechanisms",
            f"{len(findings.prediction_results)} predictions checked against the same observations.",
        )

    def test(self, b):
        tests = evaluate(b, self.values)
        if self.values.get("get_recent_errors", {}).get(b.signal) == 0:
            return "contradicted"
        if "CONTRADICTS" in tests.values():
            return "contradicted"
        if "UNKNOWN" in tests.values() or b.key not in self.active:
            return "untested"
        return "candidate"

    def prove(self, key):
        b = INDEX[key]
        tests = evaluate(b, self.values)
        missing = [LABELS[t] for t, v in tests.items() if v == "UNKNOWN"]
        if (
            not missing
            and b.api_relation
            and not any(
                e["relation"] == b.api_relation
                for e in self.api.get("candidate_causal_edges", [])
            )
        ):
            missing.append("API specialist corroboration")
        if self.triage != "incident":
            missing.append("Confirmed impact")
        names = list(
            dict.fromkeys(
                b.tools
                + [
                    "get_recent_errors",
                    "get_metrics",
                    "compare_runs",
                    "get_dependencies",
                ]
            )
        )
        records = {n: self.records[n] for n in names if n in self.values}
        if "get_dependencies" not in records:
            missing.append("Verified data lineage")
        if "get_metrics" not in records:
            missing.append("Tracking service metrics")
        order = [b.tools[0], "get_recent_errors", "get_metrics"]
        scope = [records[t].component for t in order if t in records]
        if len(scope) == 3 and not all(
            any(
                e["source"] == x and e["target"] == y and e["status"] == "confirmed"
                for e in self.graph["edges"]
            )
            for x, y in zip(scope, scope[1:])
        ):
            missing.append("Verified path from failure to tracking")
        if len(scope) == 3:
            adjacent = {
                e["source"]
                for e in self.graph["edges"]
                if e["target"] == scope[1] and e["status"] == "confirmed"
            }
            for t in b.tools:
                if t in records and records[t].component not in adjacent | set(
                    scope[:2]
                ):
                    missing.append("Matching component for " + LABELS[t])
        votes = {ev.id: tests.get(n, "SUPPORTS") for n, ev in records.items()}
        ordered_ids = [records[t].id for t in order if t in records]
        if len(ordered_ids) == 3:
            for first, second in zip(order, order[1:]):
                a, b_ev = records[first], records[second]
                if (
                    a.provenance["clock_uncertainty_ms"]
                    or b_ev.provenance["clock_uncertainty_ms"]
                ) and bounds(a)[1] >= bounds(b_ev)[0]:
                    missing.append("Uncertain event order " + a.id + " / " + b_ev.id)
        candidate = Hypothesis(
            id=b.key,
            title=b.title,
            component=scope[0] if scope else "unknown",
            category=b.domain,
            mechanism=b.effect,
            observations=votes,
            requires_corroboration=list(votes),
            ordered_ids=ordered_ids if len(scope) == 3 else [],
            unresolved_checks=missing,
        )
        rivals = []
        for other in BOOKS:
            if other.signal != b.signal or other.key == key:
                continue
            rival_votes = {
                records[t].id: v
                for t, v in evaluate(other, self.values).items()
                if t in records
            }
            if not rival_votes:
                missing.append("Evidence to test " + other.title)
            rivals.append(
                Hypothesis(
                    id=other.key,
                    title=other.title,
                    mechanism=other.effect,
                    observations=rival_votes,
                )
            )
        candidate.unresolved_checks = missing
        rivals.append(
            Hypothesis(
                id="other",
                title="Other mechanism",
                mechanism="Unknown",
                is_open_alternative=True,
            )
        )
        # With no constraining observations the open hypothesis guides discovery only.
        context = dict(
            incident_id=self.id,
            component=self.a.component,
            failure_domain=b.domain,
            time_window=self.a.window,
            description=f"{b.effect}. Data freshness exceeded the target."
            if self.triage == "incident"
            else b.effect,
        )
        reviewer = (
            self.model
            if self.model.client
            and len(self.model.log) < 2
            and time.monotonic() + 1 < self.deadline
            else None
        )
        def per_minute(tool, field):
            rate = self.values.get(tool, {}).get(field)
            if rate is None:
                return None
            return rate * 60 / getattr(self.reader, "rate_period_seconds", 60)

        report = run_proof_engine(
            context,
            list(records.values()),
            [candidate, *rivals],
            self.graph,
            llm_client=reviewer,
            verification_options={
                "evaluate_id": key,
                "run_counterfactual": True,
                "counterfactual_artifacts": {
                    "requests_per_min": per_minute("get_api_metrics", "request_rate"),
                    "quota_per_min": per_minute("get_quota_history", "current_quota"),
                    "fixture": key
                    if key in ("sql", "schema", "quality")
                    and tests[b.tools[0]] == "SUPPORTS"
                    else None,
                },
            },
        )
        return dict(
            key=key,
            title=b.title,
            signal=b.signal,
            effect=b.effect,
            domain=b.domain,
            rival=b.rival,
            ordered_ids=ordered_ids,
            checks=tests,
            report=report.model_dump(mode="json"),
        )

    async def verify(self):
        if self.challenged:
            for key in self.books:
                if key not in self.active:
                    book = INDEX[key]
                    if all(
                        v == "SUPPORTS" for v in evaluate(book, self.values).values()
                    ):
                        self.gaps.append(
                            "Check for a separate incident · " + book.title
                        )
            # Extra reads cannot erase an unresolved independent review.
            self.step(
                "Recheck rival observations",
                ", ".join(self.test(INDEX[k]) + " · " + k for k in self.books),
            )
            return
        self.specialist()
        for key in self.active:
            if self.test(INDEX[key]) == "contradicted":
                continue
            if time.monotonic() >= self.deadline:
                self.reason = "Deadline reached"
                break
            self.execution[-1]["reviewing"] = INDEX[key].title
            self.execution[-1]["review_tools"] = [t for t in INDEX[key].tools if t in self.values]
            before = len(self.model.log)
            if self.model.client and before < 2:
                self.step(
                    "Gemini · independent review",
                    "Checking timing, contradictions and missing observations.",
                )
            try:
                async with asyncio.timeout(
                    max(0.001, self.deadline - time.monotonic())
                ):
                    result = await asyncio.to_thread(self.prove, key)
            except TimeoutError:
                self.reason = "Deadline reached"
                break
            if len(self.model.log) > before:
                entry = self.model.log[-1]
                self.step(
                    "Gemini · review returned"
                    if entry["status"] == "ok"
                    else "Gemini review unavailable",
                    str(result["report"]["verification"].get("recommended_checks", []))
                    if entry["status"] == "ok"
                    else entry.get("error", "No valid response")
                    + ". Local verifier used.",
                )
            self.reports.append(result)
            r = result["report"]
            for label in r["missing_evidence"]:
                if not any(g == label or g.startswith(label + " (") for g in self.gaps):
                    self.gaps.append(label)
            self.step(
                "Verify " + key,
                r["confidence"]["status"] + " · " + r["confidence"]["explanation"],
                result["ordered_ids"],
            )

    def next_after_proof(self):
        # A failed first pass can still leave affordable rival checks.
        if (
            not self.challenged
            and self.reason == "No additional discriminating checks"
            and any(not p["report"]["root_cause"] for p in self.reports)
            and self.round < 5
            and len(self.calls) < self.limit
            and time.monotonic() + 0.1 < self.deadline
            and rank(self.books, self.reads, [])
        ):
            self.challenged = True
            self.reason = ""
            self.step(
                "Reopen investigation",
                "A required check failed. Inspect remaining alternatives before stopping.",
            )
            return "plan"
        return "report"

    def finish(self):
        supported = [r for r in self.reports if r["report"]["root_cause"]]
        solved = {r["signal"] for r in supported}
        remaining = list(
            dict.fromkeys(
                INDEX[k].effect for k in self.active if INDEX[k].signal not in solved
            )
        )
        if self.triage != "false_alarm" and not self.active:
            remaining.append("The tracking alert has no corroborated mechanism.")
        open_leads = leads(self.values, self.records, self.graph)
        if self.triage != "false_alarm":
            remaining.extend(lead["title"] for lead in open_leads)
        status = (
            "False alarm"
            if self.triage == "false_alarm"
            else "Partial"
            if supported and remaining
            else "Supported"
            if supported
            else "Inconclusive"
        )
        if any(x["status"] != "ok" for x in self.model.log):
            self.warnings.append(
                "Model unavailable or malformed response. Deterministic fallback used."
            )
        if not self.reason:
            self.reason = (
                "Healthy activity independently verified"
                if self.triage == "false_alarm"
                else "Investigation complete"
            )
        self.step("Publish diagnosis", status + " · " + self.reason)
        for row in getattr(self.reader, "audit", []):
            match = next(
                (call for call in self.calls if call["tool"] == row["tool"]), None
            )
            if match:
                row.update(
                    evidence_id=match["evidence_id"], normalized_status=match["status"]
                )
        return dict(
            id=self.id,
            created_at=datetime.now(timezone.utc).isoformat(),
            alert=self.a.model_dump(mode="json"),
            manifest=dict(
                workflow="relay-2.0",
                **build_identity(),
                snapshot_sha256=digest(
                    {k: v.model_dump(mode="json") for k, v in self.records.items()}
                ),
                topology_sha256=digest(self.graph),
                config_sha256=digest(
                    [
                        self.limit,
                        self.a.threshold_min,
                        round(self.deadline - self.start, 2),
                        sorted(TOOLS),
                    ]
                ),
                connector=type(self.reader).__name__,
                max_calls=self.limit,
                seed=None,
                limits=dict(
                    rounds=5,
                    concurrency=4,
                    deadline_s=round(self.deadline - self.start, 2),
                    model_calls=4,
                    model_stages=2,
                ),
                tools_read_only=True,
                external_services=(["Gemini"] if self.model.log else [])
                + sorted(
                    {
                        row["source"]
                        for row in getattr(self.reader, "audit", [])
                        if row.get("source")
                        in {"PostgreSQL", "REST", "Prometheus", "GitHub", "Loki"}
                    }
                ),
            ),
            timeline=timeline(self.records, self.reports),
            open_leads=open_leads,
            audit=getattr(
                self.reader,
                "audit",
                [
                    dict(
                        tool=x["tool"],
                        operation="read",
                        status=x["status"],
                        evidence_id=x["evidence_id"],
                    )
                    for x in self.calls
                ],
            ),
            triage=self.triage,
            severity=self.severity,
            severity_basis=self.severity_basis,
            status=status,
            lag=self.lag,
            affected_updates=self.volume,
            graph=self.graph,
            failure_domains=sorted(
                {r["domain"] for r in supported}
                or {INDEX[k].domain for k in self.active}
                or {"Unknown"}
            ),
            root_causes=[r["report"]["root_cause"] for r in supported],
            unexplained=remaining,
            hypotheses=[
                dict(
                    key=k,
                    title=INDEX[k].title,
                    rival=INDEX[k].rival,
                    state=self.test(INDEX[k]),
                    checks=evaluate(INDEX[k], self.values),
                )
                for k in self.books
            ],
            proofs=self.reports,
            api_analysis=self.api,
            missing=list(dict.fromkeys(self.gaps)),
            warnings=self.warnings,
            stop_reason=self.reason,
            trace=self.trace,
            tools=self.calls,
            plan=self.plan,
            evidence=[
                dict(**e.model_dump(mode="json"), label=LABELS[n])
                for n, e in sorted(self.records.items(), key=lambda x: x[1].event_time)
            ],
            usage=dict(
                rounds=self.round,
                elapsed_ms=self.elapsed(),
                tool_calls=len(self.calls),
                max_calls=self.limit,
                model_calls=sum(x.get("attempts", 1) for x in self.model.log),
                models=self.model.log,
                mode="Gemini"
                if any(x["status"] == "ok" for x in self.model.log)
                else "Offline",
                tokens=sum(x.get("total_tokens") or 0 for x in self.model.log)
                if all(x.get("total_tokens") is not None for x in self.model.log)
                else None,
                retries=sum(x.get("attempts", 1) - 1 for x in self.model.log),
                timeouts=sum(x["status"] == "timeout" for x in self.calls),
            ),
        )


class State(TypedDict):
    job: Investigation
    result: dict


def compile_graph():
    graph = StateGraph(State)

    def node(name, method):
        async def action(s):
            job = s["job"]
            start = job.elapsed()
            visit = dict(node=name, start_ms=start, status="running")
            visit["component"] = job.a.component
            job.execution.append(visit)
            offset = len(job.trace)
            first_call = len(job.model.log)
            try:
                result = method(job)
                if asyncio.iscoroutine(result):
                    result = await result
                visit["status"] = "done"
                if name in ("hypothesize", "collect", "verify", "report"):
                    visit["branches"] = job.branches()
                if name == "report":
                    # Attach the final audit only to the report frame. Replays
                    # must not reveal verification results before they happened.
                    visit["leads"] = result["open_leads"]
                    visit["review"] = dict(
                        timeline=result["timeline"],
                        edges=result["graph"].get("edges", []),
                        audit=result["audit"],
                        severity=result["severity_basis"].get("summary"),
                        connector=result["manifest"]["connector"],
                        hashes={k: v for k, v in result["manifest"].items() if k.endswith("_sha256")},
                        tests=[
                            dict(key=p["key"], path=p["report"]["dependency_path"],
                                 isolated=p["report"].get("counterfactual"),
                                 issues=p["report"]["proof_gates"]["unresolved_questions"])
                            for p in result["proofs"]
                        ],
                    )
                    visit["verdict"] = result["status"]
                    visit["causes"] = result["root_causes"]
                    visit["missing"] = result["missing"]
                    return {"result": result}
                return {"job": job}
            except BaseException:
                visit["status"] = "failed"
                raise
            finally:
                visit["ms"] = round(job.elapsed() - start, 2)
                visit["steps"] = job.trace[offset:]
                visit["models"] = [dict(m) for m in job.model.log[first_call:]]
                if name == "plan" and job.reason:
                    visit["decision"] = job.reason

        return action

    for name, fn in [
        ("observe", Investigation.collect),
        ("classify", Investigation.triage),
        ("hypothesize", Investigation.hypothesize),
        ("plan", Investigation.choose),
        ("collect", Investigation.collect),
        ("verify", Investigation.verify),
    ]:
        graph.add_node(name, node(name, fn))
    graph.add_node("report", node("report", Investigation.finish))
    graph.add_edge(START, "observe")
    graph.add_edge("observe", "classify")
    graph.add_conditional_edges(
        "classify",
        lambda s: "report" if s["job"].triage == "false_alarm" else "hypothesize",
    )
    graph.add_edge("hypothesize", "plan")
    graph.add_conditional_edges(
        "plan", lambda s: "verify" if s["job"].reason else "collect"
    )
    graph.add_edge("collect", "plan")
    graph.add_conditional_edges("verify", lambda s: s["job"].next_after_proof())
    graph.add_edge("report", END)
    return graph.compile()


WORKFLOW = compile_graph()


async def investigate(
    alert: Alert,
    reader: Reader,
    *,
    model=None,
    seconds=60,
    max_calls=20,
    on_step=None,
    execution=None,
):
    job = Investigation(alert, reader, model, seconds, max_calls)
    job.on_step = on_step
    if execution is not None:
        job.execution = execution
    state = await WORKFLOW.ainvoke(
        {"job": job, "result": {}}, config={"recursion_limit": 25}
    )
    state["result"]["execution"] = job.execution
    return state["result"]
