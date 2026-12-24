"""Control the disposable local Relay feed from any working directory."""

import argparse
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("stall", "resume", "status"))
    action = parser.parse_args().action
    root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root / ".relay/python"), str(root / ".venv/demo-tools")]
    import psycopg

    password = root / ".relay/pgtest/password"
    if not password.is_file():
        parser.error("Local demo database is not set up in this workspace.")
    try:
        with psycopg.connect(
            host="127.0.0.1", port=55439, user="postgres", dbname="postgres",
            password=password.read_text(encoding="utf-8-sig").strip(), connect_timeout=3,
        ) as db:
            if action != "status":
                db.execute("UPDATE relay_lab.control SET stalled=%s WHERE id", (action == "stall",))
            row = db.execute("SELECT stalled FROM relay_lab.control WHERE id").fetchone()
            if not row:
                parser.error("Missing local shipment control row.")
    except psycopg.OperationalError:
        parser.error("Check that the disposable PostgreSQL server is running on port 55439.")
    print("Shipment output:", "stalled" if row[0] else "running")


if __name__ == "__main__":
    main()
