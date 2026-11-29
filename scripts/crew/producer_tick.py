#!/usr/bin/env python3
"""PAWPOP producer tick — one command = one durable production step.

Order:
  1. Restore EP005 work assets from GitHub release if the sandbox was wiped.
  2. studio.pipeline --run: keyframes/clips (HF engines + zai), auto-finish.
  3. gh_sync.py: push all work assets to GitHub (durability).
  4. Print ONE status line (used by cron replies).

Never uploads anything (SLOT PUBLISHER owns uploads). Never fabricates.
"""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path("/home/z/my-project/pawpop-studio")
ASSETS = ROOT / "work/assets/ep005"
ENV = dict(**os.environ,
           PAWPOP_VO_PROVIDER="edge",
           PAWPOP_ZAI_BACKOFF_BUDGET=os.environ.get("PAWPOP_ZAI_BACKOFF_BUDGET", "420"))


def run(cmd, timeout, **kw):
    return subprocess.run(cmd, cwd=str(ROOT), timeout=timeout,
                          capture_output=True, text=True, env=ENV, **kw)


def counts():
    vo = len(list((ASSETS / "vo").glob("*"))) if (ASSETS / "vo").exists() else 0
    kf = len(list((ASSETS / "keyframes").glob("*.png"))) if (ASSETS / "keyframes").exists() else 0
    cl = len(list((ASSETS / "clips").glob("*.mp4"))) if (ASSETS / "clips").exists() else 0
    return vo, kf, cl


def restore_from_github():
    """Pull ep005_latest.tar.gz release asset and extract into work/assets/ep005."""
    import urllib.request
    token = Path("/home/z/my-project/PAWPOP_STUDIO/secrets/github_pat.txt").read_text().strip()
    req = urllib.request.Request(
        "https://api.github.com/repos/bdran22/pawpop-studio/releases/tags/sandbox-archive",
        headers={"Authorization": f"Bearer {token}", "User-Agent": "pawpop"})
    rel = json.load(urllib.request.urlopen(req, timeout=30))
    url = next((a["url"] for a in rel.get("assets", [])
                if a["name"] == "ep005_latest.tar.gz"), None)
    if not url:
        return "no-archive"
    req2 = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {token}", "User-Agent": "pawpop",
        "Accept": "application/octet-stream"})
    tar = Path("/tmp/ep005_restore.tar.gz")
    with urllib.request.urlopen(req2, timeout=560) as r, open(tar, "wb") as f:
        while True:
            c = r.read(1 << 22)
            if not c:
                break
            f.write(c)
    ASSETS.mkdir(parents=True, exist_ok=True)
    subprocess.run(["tar", "-xzf", str(tar), "-C", str(ASSETS)], check=True,
                   capture_output=True)
    tar.unlink()
    nested = ASSETS / "ep005"
    if nested.exists():
        for p in nested.iterdir():
            if not (ASSETS / p.name).exists():
                shutil.move(str(p), str(ASSETS / p.name))
        try:
            nested.rmdir()
        except OSError:
            pass
    return "restored"


def main():
    t0 = time.time()
    vo, kf, cl = counts()
    restored = ""
    if kf == 0 and vo == 0:
        try:
            restored = f" [{restore_from_github()}]"
        except Exception as e:
            restored = f" [restore FAIL {str(e)[:60]}]"
        vo, kf, cl = counts()

    # production round 1: patient zai driver (the throttle allows ~1 submit
    # per few minutes — serial submits + parallel polling is the only way
    # through; HF quota errors are instant so this order costs nothing)
    zout = run([sys.executable, "-m", "studio.zai_driver", "--budget-min", "6.5",
                "--spacing", "55"], timeout=420)

    # production round 2: HF engines (E/F) + assembly when 38/38; cheap when
    # HF quota is dry (errors are instant) and decisive when it resets
    pout = run([sys.executable, "-m", "studio.pipeline", "--run",
                "--produce-budget-min", "3"], timeout=560)

    # zai rescue pass: tasks whose poll timed out may have finished since
    # (this already recovered a free clip once — cheap, poll-only)
    rout = run([sys.executable, "/home/z/my-project/scripts/crew/rescue_zai_tasks.py"],
               timeout=200)

    # ENGINE-H: quota-free CPU Wan2.2 space — submit/persist event ids and
    # harvest finished server-side jobs (queue-full tolerated, opportunistic)
    try:
        hout = run([sys.executable, "/home/z/my-project/scripts/crew/cpu_harvest.py",
                    "--budget-min", "4.5"], timeout=330)
        hline = next((l for l in (hout.stdout or "").splitlines()
                      if "tick end" in l or "RESCUED" in l or "COMPLETED" in l), "")
    except Exception as e:
        hline = f"FAIL {str(e)[:50]}"

    # durability push
    try:
        sync = run([sys.executable, "/home/z/my-project/scripts/gh_sync.py"],
                   timeout=560)
        sync_line = (sync.stdout or "").strip().splitlines()[-1][:60] if sync.stdout else "?"
    except Exception as e:
        sync_line = f"FAIL {str(e)[:50]}"

    vo, kf, cl = counts()
    st = {}
    try:
        st = json.loads((ROOT / "state/state.json").read_text()).get("episodes", {}).get("EP005", {})
    except Exception:
        pass
    print(f"PRODUCER vo={vo} kf={kf} clips={cl}/38 status={st.get('status','producing')} "
          f"sync=[{sync_line}]{restored} ({time.time()-t0:.0f}s)")
    if hline:
        print(f"  CPU {hline[:110]}")
    for ln in [l for l in (pout.stdout or "").strip().splitlines() if l][-3:]:
        print(f"  PIPE {ln[:110]}")
    rescued = [l for l in (rout.stdout or "").splitlines() if "RESCUED" in l]
    for ln in rescued[:3]:
        print(f"  {ln[:110]}")
    zdone = [l for l in (zout.stdout or "").splitlines() if "DONE" in l or "tick end" in l]
    for ln in zdone[-2:]:
        print(f"  ZAI {ln[:110]}")


if __name__ == "__main__":
    main()
