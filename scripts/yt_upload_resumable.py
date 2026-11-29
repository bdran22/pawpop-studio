#!/usr/bin/env python3
"""Resumable chunked YouTube upload (8MiB chunks, HTTP 308 resume, 40 retries).

Usage:
  python3 yt_upload_resumable.py --video <mp4> --meta <upload_metadata.json> \
      [--privacy private|public] [--publish-at "YYYY-MM-DD HH:MM" (Dubai)]

State file /tmp/yt_up_<hash>.json lets an interrupted run resume from the
server-acknowledged offset instead of restarting a 1GB upload.
"""
import argparse
import base64
import datetime
import hashlib
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, "/home/z/my-project/scripts")
import yt_api  # noqa: E402

DUBAI = datetime.timezone(datetime.timedelta(hours=4))
CHUNK = 8 * 1024 * 1024
RETRIES = 40


def api_token():
    return yt_api.get_access_token()["access_token"]


def init_session(tok, meta, total):
    """Create resumable session -> upload URL."""
    body = {
        "snippet": {
            "title": meta.get("title", "PAWPOP STORIES"),
            "description": meta.get("description", ""),
            "tags": meta.get("tags", []),
            "categoryId": "24",
        },
        "status": {
            "privacyStatus": meta.get("privacy", "private"),
            "selfDeclaredMadeForKids": False,
        },
    }
    if meta.get("publishAt"):
        body["status"]["publishAt"] = meta["publishAt"]
    raw = json.dumps(body).encode()
    url = ("https://www.googleapis.com/upload/youtube/v3/videos"
           "?uploadType=resumable&part=snippet,status")
    req = urllib.request.Request(url, data=raw, method="POST", headers={
        "Authorization": f"Bearer {tok}",
        "Content-Type": "application/json; charset=UTF-8",
        "X-Upload-Content-Length": str(total),
        "X-Upload-Content-Type": "video/mp4"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.headers.get("Location")


def offset_query(location, tok):
    """Ask server how many bytes it already has."""
    req = urllib.request.Request(location, method="PUT", data=b"",
                                 headers={"Authorization": f"Bearer {tok}",
                                          "Content-Length": "0",
                                          "Content-Range": "bytes */*"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return None, r  # 200/201 = done
    except urllib.error.HTTPError as he:
        if he.code == 308:
            rng = he.headers.get("Range")
            return (int(rng.split("-")[1]) + 1 if rng else 0), None
        raise


def upload_captions(tok, video_id: str, srt_path: Path, language="en"):
    """Upload closed captions — YouTube indexes caption text, a real SEO
    factor. Optional: on any API rejection we print and continue (the video
    itself is already up)."""
    try:
        boundary = f"pawpop_{int(time.time())}"
        meta = json.dumps({"snippet": {
            "videoId": video_id, "language": language,
            "name": "English"}}).encode()
        body = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n"
                .encode() + meta +
                f"\r\n--{boundary}\r\nContent-Type: application/octet-stream\r\n"
                f"Content-Transfer-Encoding: binary\r\n\r\n".encode()
                + srt_path.read_bytes() + f"\r\n--{boundary}--\r\n".encode())
        req = urllib.request.Request(
            "https://www.googleapis.com/upload/youtube/v3/captions"
            "?part=snippet&api_version=3", data=body, method="POST",
            headers={"Authorization": f"Bearer {tok}",
                     "Content-Type": f"multipart/related; boundary={boundary}"})
        with urllib.request.urlopen(req, timeout=120) as r:
            j = json.loads(r.read().decode())
        print(f"CAPTIONS uploaded id={j.get('id')}")
    except Exception as e:
        print(f"CAPTIONS skipped ({str(e)[:120]})")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--meta", required=True)
    ap.add_argument("--privacy", default=None)
    ap.add_argument("--publish-at", default=None, help='Dubai "YYYY-MM-DD HH:MM"')
    a = ap.parse_args()

    video = Path(a.video)
    meta = json.loads(Path(a.meta).read_text())
    if a.privacy:
        meta["privacy"] = a.privacy
    if a.publish_at:
        dt = datetime.datetime.strptime(a.publish_at, "%Y-%m-%d %H:%M").replace(tzinfo=DUBAI)
        meta["publishAt"] = dt.strftime("%Y-%m-%dT%H:%M:%S+04:00")
    else:
        meta.setdefault("privacy", "private")

    total = video.stat().st_size
    tok = api_token()
    key = hashlib.sha256(f"{video}:{total}:{meta.get('publishAt','')}".encode()).hexdigest()[:12]
    state_path = Path(f"/tmp/yt_up_{key}.json")

    location = None
    offset = 0
    if state_path.exists():
        try:
            s = json.loads(state_path.read_text())
            location, offset = s.get("location"), s.get("offset", 0)
            if location:
                off2, done = offset_query(location, tok)
                if done is not None:
                    print("upload already complete (finalize below)")
                    offset = total
                elif off2 is not None:
                    offset = off2
                    print(f"resuming at offset {offset}/{total}")
        except Exception:
            location = None
    if not location:
        location = init_session(tok, meta, total)
        offset = 0
        print(f"session initialized, uploading {total/1e6:.1f}MB"
              f"{' -> publishAt ' + meta['publishAt'] if meta.get('publishAt') else ''}")

    with open(video, "rb") as f, open(state_path, "w") as _:
        pass
    attempts = 0
    with open(video, "rb") as f:
        f.seek(offset)
        while offset < total:
            chunk = f.read(CHUNK)
            end = offset + len(chunk) - 1
            req = urllib.request.Request(location, data=chunk, method="PUT", headers={
                "Authorization": f"Bearer {tok}",
                "Content-Length": str(len(chunk)),
                "Content-Range": f"bytes {offset}-{end}/{total}"})
            try:
                with urllib.request.urlopen(req, timeout=600) as r:
                    if r.status in (200, 201):
                        vid = json.loads(r.read().decode())
                        state_path.unlink(missing_ok=True)
                        print(f"UPLOADED video_id={vid.get('id')}")
                        srt = video.parent / "captions.srt"
                        if not srt.exists():
                            srt = video.parent / "build" / "captions.srt"
                        if srt.exists():
                            upload_captions(tok, vid.get("id"), srt)
                        return
                    location = r.headers.get("Location", location)
                    offset = end + 1
            except urllib.error.HTTPError as he:
                if he.code == 308:
                    rng = he.headers.get("Range")
                    if rng:
                        newoff = int(rng.split("-")[1]) + 1
                        if newoff > offset:
                            offset = newoff
                            f.seek(offset)
                    json.dump({"location": location, "offset": offset},
                              open(state_path, "w"))
                    continue
                attempts += 1
                if attempts > RETRIES:
                    raise
                time.sleep(min(120, 5 * attempts))
                off2, done = offset_query(location, tok)
                if done is not None:
                    break
                if off2 is not None:
                    offset = off2
                    f.seek(offset)
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                attempts += 1
                if attempts > RETRIES:
                    raise
                time.sleep(min(120, 5 * attempts))
                json.dump({"location": location, "offset": offset}, open(state_path, "w"))
                off2, done = offset_query(location, tok)
                if done is not None:
                    break
                if off2 is not None:
                    offset = off2
                    f.seek(offset)
    print("chunks sent; verifying...")


if __name__ == "__main__":
    main()
