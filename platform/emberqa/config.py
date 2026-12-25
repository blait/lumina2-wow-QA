"""Settings. Model access uses the machine's normal AWS credential chain; nothing secret lives here."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HOST = "127.0.0.1"  # local tool: loopback only, not configurable
PORT = int(os.environ.get("EMBERQA_PORT", "7788"))
REGION = os.environ.get("EMBERQA_REGION") or os.environ.get("AWS_REGION") or "us-east-1"
FAST_MODEL = os.environ.get("EMBERQA_FAST_MODEL", "global.anthropic.claude-sonnet-5-5")  # acts on the screen
SMART_MODEL = os.environ.get("EMBERQA_SMART_MODEL", "global.anthropic.claude-opus-5-6")  # designs, judges, helps when stuck
QUICK_MODEL = os.environ.get("EMBERQA_QUICK_MODEL", "global.anthropic.claude-sonnet-5-5")  # passes on what the user says; Haiku 5.5 was no faster and got 4 of 15 phrases wrong
RUNS = ROOT / "runs"
PLATFORM = ROOT / "platform"
WEB = PLATFORM / "web"
PROFILES = PLATFORM / "profiles"
WINCAP = PLATFORM / "bridge" / "wincap"
CAPTURE_W, MODEL_W = 2400, 1280  # captured sharp for zooming and evidence; smaller than 1280 was not faster, only blurrier
