#!/usr/bin/env python3
"""ENGINE-H harvester: Vs5523/wan2.2-i2v — a pure-CPU free Wan2.2 Space.

Zero ZeroGPU quota (the space runs on CPU), so it can produce clips even
when every GPU engine is dry. Two caveats and their fixes:
  * its public queue is often full -> treat submit failures as "try again
    next tick" (opportunistic, never fatal);
  * CPU generation is slow (tens of minutes) -> we do NOT block on the job.
    Raw HTTP API: POST /gradio_api/call/generate -> {event_id}; the job runs
    SERVER-SIDE even if we disconnect. event_id is persisted to
    work/assets/ep005/cpu_status.json and every later tick re-joins the SSE
    stream via GET /gradio_api/call/generate/{event_id} to collect the file.

Usage: python3 scripts/crew/cpu_harvest.py [--budget-min 5] [--once]
"""
import argparse
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path("/home/z/my-project/pawpop-studio")
EP = ROOT / "work/assets/ep005"
STATE = EP / "cpu_status.json"
SPACE_HOST = "vs5523-wan2-2-i2v.hf.space"
API = f"https://{SPACE_HOST}/gradio_api"
W, H, FPS = 1080, 1920, 30

NEG = ("blurry, low quality, deformed, bad anatomy, extra limbs, watermark, "
       "text, censored, static, frozen, flickering, artifacts, ugly")


def log(*a):
    print(*a, flush=True)


def load() -> dict:
    try:
        return json.loads(STATE.read_text())
    except Exception:
        return {}


def save(d: dict):
    STATE.write_text(json.dumps(d, indent=1, ensure_ascii=False))


def http(url, payload=None, method=None, timeout=120, raw=False):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, headers={
        "Content-Type": "application/json", "User-Agent": "pawpop-engine-h"},
        method=method or ("POST" if data else "GET"))
    with urllib.request.urlopen(req, timeout=timeout) as r:
        b = r.read()
    return b if raw else (json.loads(b) if b.strip().startswith(b"{") else b.decode())


def upload(png: Path) -> dict:
    """Upload keyframe -> gradio FileData dict."""
    import uuid
    boundary = uuid.uuid4().hex
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"files\"; "
            f"filename=\"{png.name}\"\r\nContent-Type: image/png\r\n\r\n"
            ).encode() + png.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(
        f"{API}/upload", data=body, method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}",
                 "User-Agent": "pawpop-engine-h"})
    with urllib.request.urlopen(req, timeout=120) as r:
        paths = json.loads(r.read().decode())
    return {"path": paths[0], "meta": {"_type": "gradio.FileData"}}


def missing_shots() -> list[tuple[str, Path]]:
    import re
    out = []
    for kf in sorted((EP / "keyframes").glob("K*.png")):
        shot = kf.stem
        clip = EP / "clips" / f"{shot}.mp4"
        if not (clip.exists() and clip.stat().st_size > 200000):
            out.append((shot, kf))
    return out


def motions_for(shot: str) -> str:
    """Calm, gentle motion prompts (CPU space is quality-fragile on motion)."""
    return (f"{shot.replace('_', ' ')}: gentle character motion, soft tail wag, "
            "blinking, subtle camera drift, warm Pixar 3D animation style, "
            "smooth natural movement")


def submit(shot: str, kf: Path) -> str | None:
    fd = upload(kf)
    payload = {"data": [fd, motions_for(shot), NEG,
                        49,   # num_frames (~3s @16fps; shorter = faster on CPU)
                        4, 1.0, 576, 320, 42]}
    try:
        resp = http(f"{API}/call/generate", payload, timeout=60)
    except Exception as e:
        log(f"[H:{shot}] submit FAIL {str(e)[:100]}")
        return None
    ev = resp.get("event_id") if isinstance(resp, dict) else None
    if not ev:
        log(f"[H:{shot}] submit refused: {str(resp)[:140]}")
        return None
    return ev


def join_stream(event_id: str, budget_s: float):
    """Re-join the SSE result stream; return video URL when complete."""
    url = f"{API}/call/generate/{event_id}"
    t0 = time.time()
    req = urllib.request.Request(url, headers={"User-Agent": "pawpop-engine-h"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            pass  # headers only check — we do incremental reads below
    except Exception as e:
        return None, f"join fail {str(e)[:80]}"
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            buf = b""
            while time.time() - t0 < budget_s:
                chunk = r.read1(4096) if hasattr(r, "read1") else r.read(4096)
                if not chunk:
                    break
                buf += chunk
                if b"event: complete" in buf:
                    import re as _re
                    m = _re.search(r"data: (\[.*\])", buf.decode(errors="replace"))
                    if m:
                        return m.group(1), None
                    return None, "complete without data"
                if b"event: error" in buf:
                    return None, "event: error (job lost or failed)"
    except Exception as e:
        return None, f"stream {str(e)[:80]}"
    return None, "still-running"


def collect(url_json: str, out: Path) -> bool:
    files = json.loads(url_json)
    cand = files[0] if isinstance(files, list) and files else None
    url = (cand or {}).get("url") or (cand or {}).get("path")
    if not url:
        return False
    if url.startswith("/"):
        url = f"https://{SPACE_HOST}/gradio_api/file={url}"
    tmp = out.with_suffix(".raw.mp4")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=300) as r, open(tmp, "wb") as f:
        while True:
            c = r.read(1 << 20)
            if not c:
                break
            f.write(c)
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(tmp),
         "-vf", f"scale={W}:{H}:flags=lanczos,setsar=1,fps={FPS}",
         "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-an",
         str(tmp) + ".n.mp4"], check=True, timeout=600)
    Path(str(tmp) + ".n.mp4").replace(out)
    tmp.unlink(missing_ok=True)
    return out.exists() and out.stat().st_size > 150000


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--budget-min", type=float, default=5)
    ap.add_argument("--once", action="store_true",
                    help="submit at most one new job this call")
    a = ap.parse_args()
    t_end = time.time() + a.budget_min * 60
    st = load()
    log(f"[H] start; in-flight={sum(1 for v in st.values() if v.get('event_id') and not v.get('done'))}")

    # 1) harvest finished jobs first (cheap SSE re-join per pending event)
    for shot, v in list(st.items()):
        if v.get("done") or not v.get("event_id"):
            continue
        clip = EP / "clips" / f"{shot}.mp4"
        if clip.exists() and clip.stat().st_size > 200000:
            v["done"] = 1
            save(st)
            continue
        url_json, err = join_stream(v["event_id"], budget_s=20)
        if url_json:
            try:
                if collect(url_json, clip):
                    v["done"] = 1
                    log(f"[H:{shot}] RESCUED from server-side job -> {clip.name}")
                else:
                    v["err"] = "collect failed"
            except Exception as e:
                v["err"] = str(e)[:120]
                log(f"[H:{shot}] collect FAIL {str(e)[:100]}")
            save(st)
        elif err and ("error" in err or "lost" in err):
            log(f"[H:{shot}] job dead ({err[:60]}); will resubmit")
            v.pop("event_id", None)
            save(st)
        else:
            log(f"[H:{shot}] still running server-side ({err})")
        if time.time() > t_end:
            return

    # 2) submit new jobs while budget remains (queue-full tolerant)
    n_new = 0
    for shot, kf in missing_shots():
        if time.time() > t_end:
            break
        if a.once and n_new >= 1:
            break
        if st.get(shot, {}).get("event_id"):
            continue
        ev = submit(shot, kf)
        if ev:
            st.setdefault(shot, {})["event_id"] = ev
            st[shot]["submitted_at"] = time.time()
            save(st)
            n_new += 1
            log(f"[H:{shot}] SUBMITTED event={ev[:12]} (runs server-side)")
            # brief join window in case the space is fast
            url_json, err = join_stream(ev, budget_s=min(60.0, t_end - time.time()))
            if url_json:
                clip = EP / "clips" / f"{shot}.mp4"
                try:
                    if collect(url_json, clip):
                        st[shot]["done"] = 1
                        log(f"[H:{shot}] COMPLETED within window -> {clip.name}")
                        save(st)
                except Exception as e:
                    log(f"[H:{shot}] collect FAIL {str(e)[:90]}")
        else:
            log(f"[H:{shot}] queue full or refused; retry next tick")
            time.sleep(8)
    log(f"[H] tick end; pending_jobs={sum(1 for v in st.values() if v.get('event_id') and not v.get('done'))}")


if __name__ == "__main__":
    main()
