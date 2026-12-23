"""Bounded read adapters. Only process configuration can select a remote endpoint."""

import json
import os
import re
import ssl
from datetime import datetime, timezone
from functools import lru_cache
from urllib.parse import urlsplit

import certifi
import httpx

from .contracts import TOOLS, ToolResponse


class AuditedReader:
    def __init__(self, alert):
        self.alert = alert
        self.audit = []

    async def read(self, tool, alert):
        row = dict(
            tool=tool if tool in TOOLS else "unregistered",
            operation="read",
            at=datetime.now(timezone.utc).isoformat(),
            status="cancelled",
        )
        self.audit.append(row)
        try:
            if tool not in TOOLS or alert != self.alert:
                raise PermissionError()
            value = await self.retrieve(tool, row)
            row["status"] = value.availability
            return value
        except PermissionError:
            row["status"] = "denied"
            raise
        except LookupError:
            row["status"] = "missing"
            raise
        except Exception:
            row["status"] = "error"
            raise

    def observation(self, tool, component, at, data, source):
        a = self.alert
        return ToolResponse(
            source_ref=source + "/" + tool,
            component=component,
            run=a.run,
            time_window=a.window,
            event_time=at,
            captured_at=datetime.now(timezone.utc),
            provenance={"site": a.site},
            data=data,
        )


@lru_cache(maxsize=1)
def trust_store():
    return ssl.create_default_context(cafile=certifi.where())


class ExternalReader(AuditedReader):
    """Optional operator-configured sources. No URLs, SQL or query language from alerts."""

    def __init__(self, alert, transport=None):
        super().__init__(alert)
        self.transport = transport
        self.settings = {
            k[6:]: v for k, v in os.environ.items() if k.startswith("RELAY_")
        }

    async def get(self, source, path, params):
        base = self.settings[source + "_URL"].rstrip("/")
        u = urlsplit(base)
        if not (
            u.scheme == "https"
            or (u.scheme == "http" and u.hostname in ("localhost", "127.0.0.1"))
        ):
            raise PermissionError()
        if u.username or u.password or u.query or u.fragment:
            raise PermissionError()
        token = self.settings.get(source + "_TOKEN")
        headers = {"Authorization": "Bearer " + token} if token else {}
        async with httpx.AsyncClient(
            verify=trust_store()
            if u.scheme == "https"
            else ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT),
            transport=self.transport,
            follow_redirects=False,
            timeout=1.8,
            trust_env=False,
        ) as client:
            async with client.stream(
                "GET", base + path, params=params, headers=headers
            ) as resp:
                if resp.status_code in (401, 403):
                    raise PermissionError()
                resp.raise_for_status()
                data = bytearray()
                async for chunk in resp.aiter_bytes(16384):
                    data.extend(chunk)
                    if len(data) > 256000:
                        raise ValueError("oversized response")
                return json.loads(data)

    async def retrieve(self, tool, row):
        a = self.alert
        cfg = self.settings
        scope = dict(site=a.site, run=a.run, **a.window)
        labels = f'site="{a.site}",run="{a.run}"'
        worker = cfg.get("WORKER", "scan-ingest")
        if tool == "get_metrics" and cfg.get("PROM_URL"):
            row["source"] = "Prometheus"
            result = await self.get(
                "PROM",
                "/api/v1/query",
                dict(
                    query="relay_observation{"
                    + labels
                    + ',component="'
                    + a.component
                    + '"}',
                    time=a.observed_at.timestamp(),
                ),
            )
            samples = result["data"]["result"]
            data = {}
            times = []
            for sample in samples:
                key = sample["metric"]["field"]
                if key in TOOLS[tool]:
                    if key in data:
                        raise ValueError("ambiguous series")
                    data[key] = float(sample["value"][1])
                    times.append(float(sample["value"][0]))
            if not times or max(times) - min(times) > 30:
                raise ValueError("inconsistent metrics")
            return self.observation(
                tool,
                a.component,
                datetime.fromtimestamp(min(times), timezone.utc),
                data,
                "prom",
            )
        if tool == "get_recent_errors" and cfg.get("LOKI_URL"):
            row["source"] = "Loki"
            result = await self.get(
                "LOKI",
                "/loki/api/v1/query_range",
                dict(
                    query='{job="relay-errors",' + labels + "}",
                    start=a.window["start"],
                    end=a.window["end"],
                    limit=1,
                    direction="backward",
                ),
            )
            ts, line = result["data"]["result"][0]["values"][0]
            return self.observation(
                tool,
                worker,
                datetime.fromtimestamp(int(ts) / 1e9, timezone.utc),
                json.loads(line),
                "loki",
            )
        if tool == "get_recent_changes" and cfg.get("GITHUB_REPO"):
            row["source"] = "GitHub"
            repo = cfg["GITHUB_REPO"]
            if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo) or ".." in repo:
                raise PermissionError()
            cfg["GITHUB_URL"] = "https://api.github.com"
            commits = await self.get(
                "GITHUB",
                f"/repos/{repo}/commits",
                dict(since=a.window["start"], until=a.window["end"], per_page=10),
            )
            at = datetime.fromisoformat(commits[0]["commit"]["committer"]["date"])
            # A commit alone cannot establish that the version was deployed.
            return self.observation(
                tool, "worker-release", at, dict(commit_count=len(commits)), "github"
            )
        if tool in (
            "get_schema_diff",
            "get_query_history",
            "get_pipeline_history",
        ) and cfg.get("PG_DSN"):
            row["source"] = "PostgreSQL"
            import psycopg

            conn = await psycopg.AsyncConnection.connect(
                cfg["PG_DSN"],
                connect_timeout=2,
                options="-c default_transaction_read_only=on -c statement_timeout=1200",
            )
            async with conn:
                cur = await conn.execute(
                    "SELECT component,event_time,data FROM public.relay_observations "
                    "WHERE site=%s AND run_id=%s AND tool=%s AND event_time BETWEEN %s AND %s "
                    "ORDER BY event_time DESC LIMIT 1",
                    (a.site, a.run, tool, a.window["start"], a.window["end"]),
                )
                record = await cur.fetchone()
                if not record:
                    raise LookupError()
                return self.observation(tool, *record, "postgres")
        row["source"] = "REST"
        response = await self.get("REST", "/observations/" + tool, scope)
        return ToolResponse.model_validate(response)
