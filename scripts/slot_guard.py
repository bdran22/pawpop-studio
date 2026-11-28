#!/usr/bin/env python3
"""PAWPOP SLOT GUARD — guarantees every 12h slot has a QC-passed master uploaded.

Tick logic:
  - Master = work/assets/ep005/PAWPOP_EP005_Longform_1080x1920.mp4 (>300MB)
  - QC gate = qc_report.json pass=true
  - Duplicate guard: state.json episodes.EP005 status in (published, uploaded, scheduled) -> never re-upload
  - If master+QC ready and within the publish window (35 min before slot or later):
        upload via yt_upload_resumable.py with publishAt = next slot (Dubai 09:00/21:00)
        -> prints "SLOT GUARD ... UPLOADING ..."
  - Else prints one honest status line.
"""
import datetime
import json
import subprocess
import sys
import time
from pathlib import Path

DUBAI = datetime.timezone(datetime.timedelta(hours=4))
ROOT = Path("/home/z/my-project")
ASSETS = ROOT / "pawpop-studio/work/assets/ep005"
STATE = ROOT / "pawpop-studio/state/state.json"
MASTER = ASSETS / "PAWPOP_EP005_Longform_1080x1920.mp4"
QC = ASSETS / "qc_report.json"
WINDOW_MIN = 35


def next_slot(now: datetime.datetime):
    """Next Dubai 09:00/21:00 slot as (dt, label)."""
    d = now.date()
    for hour in (9, 21):
        cand = d.replace()
        cand = datetime.datetime.combine(now.date(), datetime.time(hour), DUBAI)
        if cand > now:
            return cand
    nxt = now.date() + datetime.timedelta(days=1)
    return datetime.datetime.combine(nxt, datetime.time(9), DUBAI)


def clips_count():
    c = ASSETS / "clips"
    return len(list(c.glob("*.mp4"))) if c.exists() else 0


def main():
    now = datetime.datetime.now(DUBAI)
    ts = now.strftime("%Y-%m-%d %H:%M")
    slot = next_slot(now)
    slot_label = slot.strftime("%m-%d %H:%M")
    minutes_to_slot = (slot - now).total_seconds() / 60

    # duplicate guard
    st = {}
    try:
        st = json.loads(STATE.read_text()).get("episodes", {}).get("EP005", {})
    except Exception:
        pass
    if st.get("status") in ("published", "uploaded", "scheduled"):
        print(f"SLOT GUARD {ts}: EP005 already {st.get('status')} "
              f"(video {st.get('video_id', '?')}) - nothing to do")
        return
    # EP004 published marker too
    try:
        ep4 = json.loads(STATE.read_text()).get("episodes", {}).get("EP004", {})
    except Exception:
        ep4 = {}

    qc_ok = False
    score = None
    if QC.exists():
        try:
            q = json.loads(QC.read_text())
            qc_ok = bool(q.get("pass"))
            score = q.get("score")
        except Exception:
            pass

    master_ok = MASTER.exists() and MASTER.stat().st_size > 300_000_000
    if master_ok and qc_ok and st.get("status") == "ready" and minutes_to_slot <= WINDOW_MIN:
        dt = slot.strftime("%Y-%m-%d %H:%M")
        cmd = [sys.executable, str(ROOT / "scripts/yt_upload_resumable.py"),
               "--video", str(MASTER),
               "--meta", str(ASSETS / "upload_metadata.json"),
               "--publish-at", dt]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=560)
        tail = (r.stdout or "").strip().splitlines()[-1:] or [""]
        if r.returncode == 0:
            print(f"SLOT GUARD {ts}: UPLOADING EP005 -> slot {slot_label} Dubai "
                  f"(QC {score}) :: {tail[0][:120]}")
        else:
            err = ((r.stderr or "") + (r.stdout or "")).strip().splitlines()[-1:]
            print(f"SLOT GUARD {ts}: UPLOAD FAILED {err[0][:140] if err else ''}")
        return

    if master_ok and qc_ok:
        print(f"SLOT GUARD {ts}: master+QC {score} ready, waiting for window "
              f"(slot {slot_label} Dubai in {minutes_to_slot:.0f}min)")
        return
    print(f"SLOT GUARD {ts}: no QC-passed master ready (next slot {slot_label} Dubai; "
          f"EP005 clips {clips_count()}/38; honest miss if slot passes)")


if __name__ == "__main__":
    main()
