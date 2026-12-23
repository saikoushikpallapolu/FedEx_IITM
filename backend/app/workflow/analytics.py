"""A second demo platform. The fixture owns the database and runs before the reader opens."""

import sqlite3
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from .connectors import AuditedReader
from .contracts import TOOLS, Alert


def now():
    return datetime.now(timezone.utc)


def start_batch(path):
    start = now()
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript("""
            CREATE TABLE orders(order_id INTEGER PRIMARY KEY, net_cents INTEGER);
            CREATE TABLE daily_sales(amount INTEGER);
            CREATE TABLE contract(field TEXT);
            CREATE TABLE failures(at TEXT, kind TEXT);
            CREATE TABLE trace(seq INTEGER, component TEXT);
            INSERT INTO contract VALUES ('order_id'), ('gross_cents');
            INSERT INTO trace VALUES (1,'orders'),(2,'sales-transform'),(3,'sales-dashboard');
        """)
        db.executemany(
            "INSERT INTO orders VALUES (?,?)", [(i, i * 125) for i in range(500)]
        )
        try:
            db.execute("INSERT INTO daily_sales SELECT SUM(gross_cents) FROM orders")
        except sqlite3.OperationalError as exc:
            if "no such column" not in str(exc):
                raise
            db.execute(
                "INSERT INTO failures VALUES (?,?)",
                (now().isoformat(), "missing_fields"),
            )
        # Sample output on the next monitor tick, even on coarse Windows clocks.
        time.sleep(0.025)
        end = now()
        # The last successful daily refresh is simulated. Batch outcomes are measured.
        db.execute("CREATE TABLE refresh(last_success TEXT)")
        db.execute(
            "INSERT INTO refresh VALUES (?)",
            ((end - timedelta(minutes=18)).isoformat(),),
        )
    alert = Alert(
        alert_id="sales-" + uuid4().hex[:8],
        site="LAB",
        run="sales-" + uuid4().hex[:8],
        observed_at=now(),
        component="sales-dashboard",
        signal="data_lag",
    )
    return AnalyticsReader(alert, path, start, end)


class AnalyticsReader(AuditedReader):
    def __init__(self, alert, path, start, end):
        super().__init__(alert)
        self.uri = path.resolve().as_uri() + "?mode=ro"
        self.start, self.end = start, end

    async def retrieve(self, tool, row):
        row["source"] = "SQLite · mode=ro"
        with closing(sqlite3.connect(self.uri, uri=True)) as db:
            db.execute("PRAGMA query_only=ON")

            def scalar(sql):
                return db.execute(sql).fetchone()[0]

            component, at = "orders", self.start
            if tool == "get_metrics":
                component, at = "sales-dashboard", self.end
                previous = datetime.fromisoformat(
                    scalar("SELECT last_success FROM refresh")
                )
                data = dict(
                    lag_min=int((at - previous).total_seconds() / 60),
                    affected_updates=scalar("SELECT count(*) FROM orders"),
                )
            elif tool == "compare_runs":
                component, at = "batch-monitor", self.end
                data = dict(
                    independent_lag_min=0
                    if scalar("SELECT count(*) FROM daily_sales")
                    else 18
                )
            elif tool == "get_recent_errors":
                component = "sales-transform"
                at = datetime.fromisoformat(scalar("SELECT at FROM failures LIMIT 1"))
                data = dict.fromkeys(TOOLS[tool], 0)
                data["missing_fields"] = scalar(
                    "SELECT count(*) FROM failures WHERE kind='missing_fields'"
                )
            elif tool == "get_dependencies":
                component = "sales-lineage"
                data = dict(
                    traces=[
                        dict(
                            observed=True,
                            path=[
                                x[0]
                                for x in db.execute(
                                    "SELECT component FROM trace ORDER BY seq"
                                )
                            ],
                        )
                    ]
                )
            elif tool == "get_schema_diff":
                missing = scalar(
                    "SELECT count(*) FROM contract WHERE field NOT IN (SELECT name FROM pragma_table_info('orders'))"
                )
                data = dict(
                    removed_required_fields=missing, incompatible_changes=missing
                )
            elif tool == "get_quality_checks":
                data = dict(
                    missing_scan_ids=scalar(
                        "SELECT count(*) FROM orders WHERE order_id IS NULL"
                    )
                )
            else:
                raise LookupError()
            return self.observation(tool, component, at, data, "sqlite-lab")
