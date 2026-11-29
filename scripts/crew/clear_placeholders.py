#!/usr/bin/env python3
"""Remove ENGINE-K (Ken Burns) placeholder clips so the pipeline regenerates
them as REAL animations. A placeholder is identified by duration ~= 5.000s
exactly (ENGINE-K renders D=150 frames @30fps) — real engines never land on
exactly 5.000. Also clears their engine_status entries."""
import json
import subprocess
import sys
from pathlib import Path

EP = Path("/home/z/my-project/pawpop-studio/work/assets/ep005")


def dur(p: Path) -> float:
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "csv=p=0", str(p)], capture_output=True, text=True, timeout=60)
        return float(out.stdout.strip())
    except Exception:
        return -1.0


def main(dry: bool = False):
    clips = sorted((EP / "clips").glob("*.mp4"))
    dropped, kept = [], []
    for c in clips:
        d = dur(c)
        # ENGINE-K signature: 5.000s within a millisecond
        if abs(d - 5.0) < 0.02:
            dropped.append((c.name, d))
        else:
            kept.append((c.name, round(d, 2)))
    print(f"placeholders={len(dropped)} real={len(kept)}")
    for n, d in dropped:
        print("  DROP", n, d)
    for n, d in kept:
        print("  KEEP", n, d)
    if dry:
        return 0
    for c, _ in [(EP / "clips" / n, d) for n, d in dropped]:
        c.unlink(missing_ok=True)
    # clean engine_status entries for dropped shots
    sp = EP / "engine_status.json"
    if sp.exists():
        st = json.loads(sp.read_text())
        for n, _ in dropped:
            shot = n[:-4]
            if st.get(shot, {}).get("engine") in ("K", "kenburns"):
                st.pop(shot, None)
        sp.write_text(json.dumps(st, indent=1, ensure_ascii=False))
    left = sorted((EP / "clips").glob("*.mp4"))
    print(f"after: {len(left)} real clips remain")
    return 0


if __name__ == "__main__":
    sys.exit(main(dry="--dry" in sys.argv))
