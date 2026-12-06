"""A record of who changed what, written to Cloud Logging.

On Cloud Run, a JSON line printed to stdout becomes a structured log entry.
Each entry carries ``"audit": true`` so a log view or sink can pick them out:

    jsonPayload.audit=true

Keep details to what someone reviewing changes needs (an id, a setting's
name). Don't put student work, grades or free-text notes in them.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone


def audit(actor: str, action: str, target: str = "", **details) -> dict:
    entry = {
        "severity": "NOTICE",
        "audit": True,
        "actor": actor,
        "action": action,
        "target": target,
        "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "message": f"{actor} {action} {target}".strip(),
    }
    if details:
        entry["details"] = details
    print(json.dumps(entry, default=str), file=sys.stdout, flush=True)
    return entry
