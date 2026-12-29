"""Initialize the synthetic Render workspace and supervise its two HTTP processes."""

import os
import subprocess
import sys
import time
from pathlib import Path

from psycopg.conninfo import conninfo_to_dict


def main():
    os.umask(0o077)
    db = conninfo_to_dict(os.environ.pop("DATABASE_URL"))
    os.environ.update(
        REFUNDTRACE_DB_HOST=db["host"],
        REFUNDTRACE_DB_PORT=db.get("port", "5432"),
        REFUNDTRACE_OWNER=db["user"],
        POSTGRES_PASSWORD=db["password"],
        REFUNDTRACE_ORIGIN=os.environ["RENDER_EXTERNAL_URL"],
    )
    if db["dbname"] != "refundtrace_dev":
        raise ValueError("Expected the dedicated refundtrace_dev database")
    local = Path("/app/data/local")
    (local / "db.key").write_text(os.environ.pop("RUNTIME_PASSWORD"))
    names = ["admin", "reviewer", "approver", "peer", "partner_admin"]
    (local / "accounts.txt").write_text(
        "".join(f"{name} {os.environ.pop('DEMO_' + name.upper())}\n" for name in names)
    )
    subprocess.run([sys.executable, "-m", "service.setup"], check=True)
    del os.environ["POSTGRES_PASSWORD"]
    api = subprocess.Popen(
        [
            "uvicorn",
            "service.api.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            "8100",
            "--no-proxy-headers",
            "--no-access-log",
        ]
    )
    try:
        with subprocess.Popen(
            [
                "node",
                "node_modules/next/dist/bin/next",
                "start",
                "-H",
                "0.0.0.0",
                "-p",
                os.environ.get("PORT", "10000"),
            ],
            cwd="/app/web",
        ) as web:
            while api.poll() is None and web.poll() is None:
                time.sleep(1)
            web.terminate()
            raise SystemExit(1)
    finally:
        api.terminate()
        api.wait()


if __name__ == "__main__":
    main()
