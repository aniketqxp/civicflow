"""Start the portfolio demo: the CivicFlow app, offline, on a throwaway database.

    python civicflow-demo/run.py            ->  http://127.0.0.1:5055/demo

Live Azure calls are forced off here, whatever .env says. Each start gets a new database
and upload folder under the system temp directory.
"""
import argparse
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent

ap = argparse.ArgumentParser()
ap.add_argument("--port", type=int, default=5055)
args = ap.parse_args()

# must be set before the app is imported; load_dotenv does not override them
os.environ["CIVICFLOW_LIVE"] = "0"
os.environ["CIVICFLOW_STATE_DIR"] = tempfile.mkdtemp(prefix="civicflow-demo-")

sys.path.insert(0, str(HERE.parent))
from flask import send_from_directory  # noqa: E402

from app.server import app  # noqa: E402

app.add_url_rule("/demo", "demo", lambda: send_from_directory(HERE, "index.html"))
app.add_url_rule("/favicon.ico", "favicon", lambda: ("", 204))

print(f"demo:  http://127.0.0.1:{args.port}/demo   (offline; state in {os.environ['CIVICFLOW_STATE_DIR']})", flush=True)
app.run(host="127.0.0.1", port=args.port, debug=False)
