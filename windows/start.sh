#!/bin/sh
# Windows platform: tunnel to the PC (kept open) and the dashboard at http://localhost:7799. Does not touch the Mac platform.
cd "$(dirname "$0")/../platform" || exit 1
uv run python ../windows/tunnel.py & T=$!
trap 'kill $T 2>/dev/null' EXIT INT TERM
uv run python ../windows/app.py
