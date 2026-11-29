#!/usr/bin/env python3
"""Rescue ENGINE-A tasks whose poll timed out but eventually succeeded.
Usage: python3 scripts/crew/rescue_zai_tasks.py            # all known running/timeout tasks
       python3 scripts/crew/rescue_zai_tasks.py TID1 TID2  # specific tasks"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path("/home/z/my-project/pawpop-studio")
sys.path.insert(0, str(ROOT))
from studio import config, zai  # noqa: E402

EP = ROOT / "work/assets/ep005"


def normalize(raw_path: Path, out: Path):
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw_path),
         "-vf", f"scale={config.W}:{config.H}:flags=lanczos,setsar=1,fps={config.FPS}",
         "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-an",
         str(out) + ".norm.mp4"], check=True, timeout=300)
    Path(str(out) + ".norm.mp4").replace(out)


def main():
    conf = config.zai_conf()
    st = json.loads((EP / "engine_status.json").read_text())
    ids = sys.argv[1:] or [v["task_id"] for v in st.values()
                           if v.get("task_id") and v.get("state") in ("running", "failed")
                           and v.get("engine") == "A"]
    for tid in ids:
        shot = next((k for k, v in st.items() if v.get("task_id") == tid), None)
        if not shot:
            print(f"{tid}: no shot mapping, skip"); continue
        out = EP / "clips" / f"{shot}.mp4"
        if out.exists() and out.stat().st_size > 200000:
            print(f"{shot}: already done, skip"); continue
        try:
            sth, body = zai._http_json(conf, f"/async-result?id={tid}", timeout=60)
        except Exception as e:
            print(f"{shot}: query ERR {str(e)[:100]}"); continue
        status = str(body.get("task_status") or "").upper()
        vurl = zai.find_first(body, "url") if status == "SUCCESS" else None
        if not vurl:
            print(f"{shot}: task_status={status} (no url yet)"); continue
        raw = EP / f"{shot}.raw_a.mp4"
        try:
            zai.video_download(vurl, raw)
            if raw.stat().st_size < 200000:
                print(f"{shot}: download too small"); continue
            normalize(raw, out)
            raw.unlink(missing_ok=True)
            print(f"RESCUED {shot} <- engine A ({out.stat().st_size//1024}KB)")
        except Exception as e:
            print(f"{shot}: download/normalize ERR {str(e)[:120]}")


if __name__ == "__main__":
    main()
