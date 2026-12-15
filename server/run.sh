#!/usr/bin/env sh
# Start the mobile backend on this computer.
# The phone talks to http://<this-machine-LAN-IP>:8000
set -e
cd "$(dirname "$0")"
python3 -m uvicorn main:app --host 0.0.0.0 --port 8000
