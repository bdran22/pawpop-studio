#!/usr/bin/env python3
"""ModelScope API-Inference video probe (candidate ENGINE-G) — v2, real API.

Submit:  POST https://api-inference.modelscope.cn/v1/videos/generations
         {model, prompt, size "WxH", duration, steps, guidance, [image_url]}
Poll:    GET  https://api-inference.modelscope.cn/v1/tasks/{task_id}
         header X-ModelScope-Task-Type: video_generation
Success: task_status == "SUCCEED", video at outputs.url

Never prints the token.

Usage:
  python3 scripts/crew/ms_probe.py --mode i2v --image path.png
  python3 scripts/crew/ms_probe.py --mode t2v
  python3 scripts/crew/ms_probe.py --status <task_id>
  python3 scripts/crew/ms_probe.py --poll <task_id> --budget-min 10
"""
import argparse
import base64
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

TOKEN = Path("/home/z/my-project/PAWPOP_STUDIO/secrets/ms_token.txt").read_text().strip()
BASE = "https://api-inference.modelscope.cn/v1"
OUT = Path("/tmp/ms_probe")

T2V_MODELS = ["muse/Wan2.2-T2V-A14B-FP8", "Wan-AI/wan2.2-t2v-plus"]
I2V_MODELS = ["muse/Wan2.2-I2V-A14B-FP8"]


def call(url, payload=None, method=None, extra=None, timeout=120):
    h = {"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json",
         "User-Agent": "pawpop-engine-g"}
    h.update(extra or {})
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method or ("POST" if data else "GET"),
                                 headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read().decode()
        return r.status, json.loads(body) if body.strip().startswith(("{", "[")) else body
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")[:600]


def find_key(obj, key):
    if isinstance(obj, dict):
        if key in obj and obj[key] not in (None, "", [], {}):
            return obj[key]
        for v in obj.values():
            r = find_key(v, key)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = find_key(v, key)
            if r is not None:
                return r
    return None


def image_arg(path: Path, field_test=None):
    b64 = base64.b64encode(path.read_bytes()).decode()
    return f"data:image/png;base64,{b64}"


def submit(mode, prompt, image=None, model=None, size="480x832", duration=5):
    models = [model] if model else (T2V_MODELS if mode == "t2v" else I2V_MODELS)
    img = image_arg(image) if image else None
    last = None
    for m in models:
        body = {"model": m, "prompt": prompt, "size": size,
                "duration": duration, "steps": 20, "guidance": 7.0}
        if img:
            # try both field names across candidate models
            body["image_url"] = img
        st, resp = call(f"{BASE}/videos/generations", body)
        tid = find_key(resp, "task_id") if not isinstance(resp, str) else None
        stat = find_key(resp, "status") if not isinstance(resp, str) else None
        print(f"SUBMIT model={m} http={st} status={stat} task_id={tid}")
        print("  resp:", (resp if isinstance(resp, str) else
                          json.dumps(resp, ensure_ascii=False))[:400])
        if tid:
            return m, tid
        last = (m, resp)
        # if model unknown, keep trying candidates; if image field rejected, retry once with 'image'
        if isinstance(resp, dict):
            msg = json.dumps(resp, ensure_ascii=False)
            if img and ("image" in msg.lower() and ("field" in msg.lower() or
                                                    "required" in msg.lower() or
                                                    "invalid" in msg.lower())):
                body2 = dict(body)
                body2.pop("image_url", None)
                body2["image"] = img
                st2, resp2 = call(f"{BASE}/videos/generations", body2)
                tid2 = find_key(resp2, "task_id") if not isinstance(resp2, str) else None
                print(f"SUBMIT retry field=image http={st2} task_id={tid2}")
                print("  resp:", (resp2 if isinstance(resp2, str) else
                                  json.dumps(resp2, ensure_ascii=False))[:400])
                if tid2:
                    return m, tid2
    return None, last


def status(tid):
    return call(f"{BASE}/tasks/{tid}",
                headers=None, extra={"X-ModelScope-Task-Type": "video_generation"})


def poll(tid, budget_min=10):
    t0 = time.time()
    while time.time() - t0 < budget_min * 60:
        st, body = status(tid)
        if isinstance(body, str):
            print(f"  poll http={st} body={body[:200]}")
            time.sleep(20)
            continue
        stat = find_key(body, "task_status") or f"http={st}"
        url = find_key(body, "url")
        print(f"  poll http={st} status={stat} url={'yes' if url else 'no'} "
              f"({time.time()-t0:.0f}s)")
        if url:
            return str(url)
        if str(stat).upper() in ("FAILED", "CANCELED", "UNKNOWN"):
            print("  FAILED body:", json.dumps(body, ensure_ascii=False)[:600])
            return None
        time.sleep(20)
    print("  poll budget exhausted")
    return None


def download(url):
    OUT.mkdir(parents=True, exist_ok=True)
    p = OUT / f"ms_{int(time.time())}.mp4"
    req = urllib.request.Request(url, headers={"User-Agent": "pawpop"})
    with urllib.request.urlopen(req, timeout=300) as r, open(p, "wb") as f:
        while True:
            c = r.read(1 << 20)
            if not c:
                break
            f.write(c)
    print(f"DOWNLOADED {p} {p.stat().st_size/1e6:.2f}MB")
    ff = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                         "-show_entries", "stream=width,height,r_frame_rate,duration",
                         "-of", "json", str(p)], capture_output=True, text=True)
    print("FFPROBE", ff.stdout.strip())
    return p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["t2v", "i2v"])
    ap.add_argument("--image", default=None)
    ap.add_argument("--prompt",
                    default="The puppy barks once and jumps forward, ears flopping, "
                            "Pixar style 3D animation, smooth motion, soft lighting")
    ap.add_argument("--model", default=None)
    ap.add_argument("--size", default="480x832")
    ap.add_argument("--duration", type=int, default=5)
    ap.add_argument("--poll", default=None)
    ap.add_argument("--status", default=None)
    ap.add_argument("--budget-min", type=float, default=10)
    a = ap.parse_args()

    if a.status:
        st, body = status(a.status)
        print(f"STATUS http={st}")
        print(json.dumps(body, ensure_ascii=False)[:800] if not isinstance(body, str)
              else body[:800])
        return
    if a.poll:
        url = poll(a.poll, a.budget_min)
        if url:
            download(url)
        return

    img = Path(a.image) if a.image else None
    if a.mode == "i2v" and (not img or not img.exists()):
        sys.exit("--image required/missing for i2v")
    model, tid_or_last = submit(a.mode, a.prompt, img, a.model, a.size, a.duration)
    if isinstance(tid_or_last, str):
        url = poll(tid_or_last, a.budget_min)
        if url:
            download(url)
            print(f"TASK_ID_KEEP={tid_or_last} model={model}")
        else:
            print(f"NO URL — resume with: --poll {tid_or_last}")
    else:
        print("SUBMIT FAILED for all candidate models")
        sys.exit(2)


if __name__ == "__main__":
    main()
