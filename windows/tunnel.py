"""Keep localhost:8200 connected to pc_agent.py on the Windows PC through SSM; nothing is opened to the network."""
import json
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "infra"))
import windows as W  # noqa: E402

a = {"Target": W.find()["InstanceId"], "DocumentName": "AWS-StartPortForwardingSession", "Parameters": {"portNumber": ["8200"], "localPortNumber": ["8200"]}}
while True:
    s = W.L.ssm.start_session(**a); s.pop("ResponseMetadata", None)
    subprocess.run(["session-manager-plugin", json.dumps(s), W.L.REGION, "StartSession", "", json.dumps(a), f"https://ssm.{W.L.REGION}.amazonaws.com"], stdout=subprocess.DEVNULL)
    time.sleep(2)
