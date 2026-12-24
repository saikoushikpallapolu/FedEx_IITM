"""Single local shipment line. Only simulator controls can change the line.
The investigator receives a point-in-time, read-only observation bundle.
"""

import asyncio, sqlite3, time, os
from pathlib import Path
from starlette.config import Config
from datetime import datetime, timezone, timedelta
from collections import Counter, deque
from uuid import uuid4
from .contracts import Alert, Bundle, ToolResponse, TOOLS
from .graph import investigate
from .model import GeminiAdapter

FAULTS = {
    "quota": "Reduce scan API quota",
    "burst": "Surge in scan requests",
    "auth": "Expire publisher credentials",
    "outage": "Take scan API offline",
    "schema": "Remove required scan field",
    "pipeline": "Pause import scheduler",
    "compound": "Quota cut + missing field",
}
DEFAULT_MODEL = "gemini-3.5-flash-lite"


ENV_FILE = Path(__file__).resolve().parents[3] / ".env"


def env_key():
    names = ("GOOGLE_API_KEY", "GEMINI_API_KEY")
    for name in names:
        if value := os.getenv(name, "").strip():
            return value
    # Read only the server key. Never execute .env or forward it to the UI.
    try:
        settings = Config(ENV_FILE, environ={}) if ENV_FILE.is_file() else None
        if settings:
            for name in names:
                if value := settings(name, default="").strip():
                    return value
    except (OSError, UnicodeError):
        pass
    return ""


class Line:
    def __init__(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute(
            "create table scans(id integer primary key, tick integer, event text, published integer default 0)"
        )
        self.events = deque(maxlen=45)
        self.ticks = 0
        self.site = "MEM"
        self.fault = None
        self.model = None
        self.job = None
        self.loop = None
        self.last_seen = 0
        self.phase = "Healthy"
        self.result = None
        self.execution = []
        self.requested_model = False
        self.first_error = None
        self.changed = datetime.now(timezone.utc)
        self.hide = False
        self.trend = deque(maxlen=40)
        self.configure(None)
        self.tick()

    def configure(self, fault):
        # Controls affect the processing path, never the reported diagnosis.
        self.rate = 9 if fault in ("quota", "compound") else 48
        self.load = 72 if fault == "burst" else 24
        self.online = fault != "outage"
        self.valid = fault != "auth"
        self.field = fault not in ("schema", "compound")
        self.scheduler = fault != "pipeline"

    def log(self, step, detail, kind="line"):
        self.events.appendleft(
            dict(
                step=step,
                detail=detail,
                kind=kind,
                at=datetime.now(timezone.utc).strftime("%H:%M:%S"),
            )
        )

    def inject(self, fault, site, hide, key):
        if self.phase != "Healthy" or self.pending:
            raise ValueError()
        self.events.clear()
        self.execution = []
        self.requested_model = bool(key)
        self.trend.clear()
        self.fault = fault
        self.site = site
        self.hide = hide
        self.result = None
        self.model = (
            GeminiAdapter(
                api_key=key,
                model=os.getenv("GEMINI_MODEL") or DEFAULT_MODEL,
                timeout_seconds=6,
            )
            if key
            else None
        )
        self.configure(fault)
        self.phase = "Monitoring"
        self.since = self.ticks
        self.changed = datetime.now(timezone.utc)
        self.first_error = None
        self.log("Control applied", FAULTS[fault] + " · " + site)

    def restore(self):
        if self.phase == "Investigating":
            raise ValueError()
        self.configure(None)
        self.model = None
        self.fault = None
        self.phase = "Recovering" if self.pending else "Healthy"
        self.log(
            "Controls reset", "Normal capacity restored. Pending scans will be retried."
        )

    def accept(self, index, credential=True):
        if not self.online:
            return 503
        if not credential:
            return 401
        if index >= self.rate:
            return 429
        return 200

    def tick(self):
        self.ticks += 1
        t = self.ticks
        db = self.db
        db.executemany(
            "insert into scans(tick,event) values(?,?)",
            [(t, ["PU", "IT", "OD", "DL"][i % 4]) for i in range(self.load)],
        )
        proposed = db.execute(
            "select id,event from scans where published=0 order by id limit ?",
            (self.load if self.fault else 100,),
        ).fetchall()
        stats = Counter()
        accepted = []
        if self.scheduler:
            for i, (sid, code) in enumerate(proposed):
                status = self.accept(i, self.valid)
                stats[status] += 1
                if status != 200:
                    continue
                event = {"id": sid}
                if self.field:
                    event["scanCode"] = code
                if not event.get("scanCode"):
                    stats["invalid"] += 1
                    continue
                accepted.append((sid,))
        db.executemany("update scans set published=1 where id=?", accepted)
        db.execute("delete from scans where published=1 and tick<?", (t - 30,))
        db.commit()
        self.pending, first = db.execute(
            "select count(*),min(tick) from scans where published=0"
        ).fetchone()
        self.lag = (t - first + 1) * 2 if first is not None else 0
        self.stats = stats
        self.published = len(accepted)
        self.trend.append([self.load, self.published])
        if self.phase == "Recovering" and not self.pending:
            self.phase = "Healthy"
            self.log("Recovered", "All queued updates are published.")
        if self.phase == "Monitoring":
            if t == self.since + 1:
                if self.first_error is None:
                    self.first_error = datetime.now(timezone.utc)
                self.log("Scan ingestion degraded", self.error_summary())
            if self.lag > 5:
                self.phase = "Alert"

    def error_summary(self):
        return (
            ", ".join(
                [
                    f"{v} × HTTP {k}"
                    for k, v in self.stats.items()
                    if k not in (200, "invalid")
                ]
                + (
                    [f"{self.stats['invalid']} malformed scans"]
                    if self.stats["invalid"]
                    else []
                )
            )
            or "Import did not run"
        )

    def snapshot(self):
        now = datetime.now(timezone.utc)
        a = Alert(
            alert_id="ALT-" + uuid4().hex[:8],
            site=self.site,
            run="live-" + uuid4().hex[:8],
            observed_at=now,
        )
        obs = {}

        def add(name, component, ts, **data):
            obs[name] = ToolResponse(
                source_ref="line/" + name,
                component=component,
                run=a.run,
                provenance={"site": a.site},
                event_time=ts,
                captured_at=now,
                time_window=a.window,
                data=data,
            )

        cause = self.changed
        error = self.first_error or cause
        s = self.stats
        errors = dict.fromkeys(TOOLS["get_recent_errors"], 0)
        errors.update(
            throttled=s[429],
            service_errors=s[503],
            rejected_auth=s[401],
            missing_fields=s["invalid"],
            stalled_runs=int(not self.scheduler),
        )
        add(
            "get_metrics",
            "tracking-view",
            now,
            lag_min=self.lag,
            affected_updates=self.pending,
            throughput=self.published,
            baseline=24,
        )
        # Independent reconciliation of source IDs against published scan records.
        age = self.db.execute(
            "select max(?-tick+1) from scans where published=0", (self.ticks,)
        ).fetchone()[0]
        add(
            "compare_runs",
            "scan-monitor",
            now,
            prior_lag_min=0,
            independent_lag_min=(age or 0) * 2,
            completed_scans=self.published,
        )
        add("get_recent_errors", "scan-ingest", error, **errors)
        links = [
            (x, "scan-ingest")
            for x in (
                "scan-feed",
                "publisher-identity",
                "scan-contract",
                "import-scheduler",
                "worker-pool",
                "scan-validation",
            )
        ] + [
            ("scan-ingest", "tracking-view"),
            ("tracking-view", "customer-notifications"),
            ("tracking-view", "delivery-estimates"),
        ]
        add(
            "get_dependencies",
            "lineage",
            cause,
            edges=[dict(source=x, target=y, status="confirmed") for x, y in links],
        )
        add(
            "get_quota_history",
            "scan-feed",
            cause,
            previous_quota=48,
            current_quota=self.rate,
        )
        if self.hide:
            del obs["get_quota_history"]
        add(
            "get_api_metrics",
            "scan-feed",
            cause,
            request_rate=self.load,
            baseline_request_rate=24,
            status_counts={str(x): s[x] for x in [200, 429, 401, 503]},
        )
        add(
            "get_api_responses",
            "scan-ingest",
            error,
            samples=[{"status_code": x} for x in (429, 401, 503, 200) if s[x]],
        )
        add(
            "get_peer_consumer_health",
            "scan-feed",
            error,
            affected_peers=sum(self.accept(i) != 200 for i in (14, 21)),
        )
        add(
            "get_provider_health",
            "scan-feed",
            cause,
            failed_probes=int(self.accept(0) == 503),
            total_probes=1,
        )
        add("get_retry_history", "scan-feed", error, retry_amplification_ratio=1)
        add(
            "get_access_audit",
            "publisher-identity",
            cause,
            expired_keys=int(not self.valid),
            denied_requests=s[401],
        )
        add(
            "get_schema_diff",
            "scan-contract",
            cause,
            removed_required_fields=int(not self.field),
            incompatible_changes=int(not self.field),
        )
        add(
            "get_quality_checks",
            "scan-validation",
            error,
            missing_scan_ids=0,
            duplicate_events=0,
            rejected_rows=s["invalid"],
        )
        add(
            "get_pipeline_history",
            "import-scheduler",
            cause,
            missed_starts=int(not self.scheduler),
            queued_jobs=self.pending,
        )
        add(
            "get_infrastructure",
            "worker-pool",
            cause,
            workers_before=1,
            workers_after=1,
            pending_tasks=self.pending,
        )
        return Bundle(alert=a, observations=obs)

    async def investigate(self, save):
        self.phase = "Investigating"
        model = self.model
        self.model = None
        bundle = self.snapshot()
        self.log(
            "Tracking alert",
            f"{self.pending} pending · {self.lag} simulated minutes behind. Captured read-only telemetry.",
        )
        line = self

        class Snapshot:
            rate_period_seconds = 1
            async def read(self, tool, alert):
                result = await bundle.read(tool, alert)
                line.log(
                    "Read " + tool,
                    str(result.data)[:150]
                    if tool != "get_dependencies"
                    else "Processing path and downstream services retrieved",
                    "read",
                )
                return result

        try:
            r = await investigate(
                bundle.alert,
                Snapshot(),
                model=model,
                execution=self.execution,
                on_step=lambda entry: self.log(entry["step"], entry["detail"], "agent"),
            )
            r["source"] = "Live simulation"
            self.result = await asyncio.to_thread(save, r)
            self.phase = "Diagnosed" if r["root_causes"] else "Inconclusive"
            self.log(
                "Report ready",
                " · ".join(r["root_causes"] or r["unexplained"]),
                "report",
            )
        except Exception as exc:
            self.phase = "Interrupted"
            self.log(
                "Investigation interrupted",
                type(exc).__name__ + ". Restore the line and retry.",
            )

    def start(self, save):
        self.last_seen = time.monotonic()
        if not self.loop or self.loop.done():
            self.loop = asyncio.create_task(self.run(save))

    async def run(self, save):
        while time.monotonic() - self.last_seen < 45 or self.fault or self.pending:
            await asyncio.sleep(1)
            if self.phase == "Monitoring" and self.since == self.ticks:
                self.first_error = datetime.now(timezone.utc)
            self.tick()
            if self.phase == "Alert":
                self.job = asyncio.create_task(self.investigate(save))
            if (
                self.fault
                and self.ticks - self.since >= 90
                and self.phase != "Investigating"
            ):
                self.restore()

    def state(self):
        return dict(
            phase=self.phase,
            tick=self.ticks,
            site=self.site,
            load=self.load,
            published=self.published,
            lag=self.lag,
            pending=self.pending,
            errors=self.error_summary()
            if self.fault and self.ticks > self.since
            else "",
            trend=list(self.trend),
            events=list(self.events),
            execution=self.execution,
            requested_model=self.requested_model,
            fault=self.fault,
            choices=FAULTS,
            configured=bool(env_key()),
            model=os.getenv("GEMINI_MODEL") or DEFAULT_MODEL,
            seconds=max(0, 90 - self.ticks + self.since) if self.fault else None,
            id=self.result["id"] if self.result else None,
            causes=self.result["root_causes"] if self.result else [],
            origins=[
                p["report"]["dependency_path"][0]
                for p in self.result["proofs"]
                if p["report"]["root_cause"] and p["report"]["dependency_path"]
            ]
            if self.result
            else [],
            reviews=[
                p["report"]["verification"] for p in self.result["proofs"]
                if p["report"]["verification"]["method"] == "fresh_context_adversarial_review"
            ] if self.result else [],
            usage=self.result["usage"] if self.result else None,
        )
