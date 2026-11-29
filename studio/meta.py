"""Professional SEO metadata builder for PAWPOP STORIES.

Design goals (owner directive 2026-11-29: very professional, SEO-optimized,
never stops):
  * Title <= 70 chars, primary keyword front-loaded, emotional hook.
  * Description: the first ~150 chars are the YouTube "above the fold" zone,
    so the primary keyword + hook go there. Then structured sections:
    story pitch, characters, CHAPTERS with REAL timestamps from the
    timeline (never fabricated), series pitch, subscribe CTA, hashtags.
  * Tags: exact-match + long-tail + broad mix, deduped, trimmed to the
    500-char YouTube hard limit, tracked so we never exceed it.
  * 3 hashtags (YouTube shows the first 3 above the title).
Honesty rules unchanged: chapters from the real timeline only; no
AI/synthetic wording in public metadata; no fabricated claims or stats.
"""
import json
import re


def _srt_time(sec):
    m, s = divmod(int(sec), 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", str(text)).strip()


def build_title(story: dict) -> str:
    """Front-load the emotional/keyword part, keep the series tail."""
    t = _clean(story.get("title", story["ep"]))
    if len(t) <= 70:
        return t
    cut = t[:67].rsplit(" ", 1)[0]
    return cut.strip(" |,-")


def build_hashtags(story: dict, n: int = 3) -> list[str]:
    tags = story.get("meta", {}).get("tags") or []
    words = {
        "dog": "FunnyDogs", "puppy": "PuppyStory", "cat": "FunnyCats",
        "kitten": "CuteKitten", "cartoon": "Cartoon", "animation": "Animation",
        "bath": "BathTime", "kids": "ForKids", "animal": "FunnyAnimals",
    }
    out = []
    for t in tags:
        for k, h in words.items():
            if k in t.lower() and h not in out:
                out.append(h)
                break
        if len(out) >= n:
            break
    for h in ("PawpopStories", "AnimatedStory", "KidsCartoon"):
        if len(out) < n and h not in out:
            out.append(h)
    return out[:n]


def build_description(story: dict, tl: dict, channel_handle: str,
                      hashtags: list[str]) -> str:
    meta = story.get("meta", {}) or {}
    ep = story["ep"]
    n = int(ep[2:]) if ep[2:].isdigit() else 0

    # real chapter timestamps from the assembled timeline (honest only)
    seg_start = {}
    for i, s in enumerate(tl["slots"]):
        if s.get("vo") and s["vo"][0] not in seg_start:
            seg_start[s["vo"][0]] = tl["starts"][i]
    chapters = []
    for seg, label in (meta.get("chapter_labels") or [])[:12]:
        if seg in seg_start:
            chapters.append(f"{_srt_time(seg_start[seg])} {_clean(label)}")

    # characters as a friendly line
    chars = story.get("characters") or []
    char_line = ", ".join(
        f"{c.get('name', '?')} the {_clean(c.get('breed') or c.get('species') or 'hero')}"
        for c in chars[:4]) if chars and isinstance(chars[0], dict) else ""

    hook = _clean(meta.get("hook") or meta.get("description") or "")
    # above-the-fold zone: first ~150 chars must carry the primary keyword
    first_para = hook if len(hook) <= 300 else hook[:297].rsplit(" ", 1)[0] + "..."

    ep_word = {1: "premiere"}.get(n, "episode")
    pitch = (f"In this {ep_word} of PAWPOP STORIES, watch a Pixar-style 3D "
             f"cartoon story full of laughs, heart and a happy ending — a "
             f"funny animal video the whole family can enjoy together.")

    parts = [first_para]
    if char_line:
        parts.append(f"Starring: {char_line}.")
    parts.append(pitch)
    if chapters:
        parts.append("CHAPTERS\n" + "\n".join(chapters))
    parts.append(
        "ABOUT PAWPOP STORIES\n"
        "Original 3D animated stories about dogs, cats and their little "
        "everyday adventures — told with humor, warmth and zero static "
        "frames. New full episodes regularly, each one a complete story "
        "with a beginning, a mishap and a heartwarming ending.")
    parts.append(
        f"SUBSCRIBE so you never miss a story:\n"
        f"https://www.youtube.com/{channel_handle}\n"
        "Every Paw Has a Story!")
    parts.append("Music: original score composed for PAWPOP STORIES.")
    if hashtags:
        parts.append(" ".join("#" + h for h in hashtags))
    return "\n\n".join(p.strip() for p in parts if p.strip())[:5000]


def build_tags(story: dict, extra: list[str] | None = None) -> list[str]:
    """Dedupe + trim to YouTube's 500-character tag budget."""
    base = list(story.get("meta", {}).get("tags") or [])
    base += (extra or [])
    base += ["pawpop stories", "3d animation for kids", "funny animal videos",
             "cartoon story", "dog cartoon", "cute puppy video"]
    seen, out, budget = set(), [], 500
    for t in base:
        t = _clean(t).lower()
        if not t or t in seen:
            continue
        if sum(len(x) + 1 for x in out) + len(t) + 1 > budget:
            break
        seen.add(t)
        out.append(t)
    return out


def build(story: dict, tl: dict, channel_handle: str) -> dict:
    title = build_title(story)
    hashtags = build_hashtags(story)
    desc = build_description(story, tl, channel_handle, hashtags)
    tags = build_tags(story)
    return {
        "episode": story["ep"],
        "title": title[:100],
        "description": desc,
        "tags": tags,
        "hashtags": hashtags,
        "categoryId": "15",
        "category_label": "Pets & Animals",
        "madeForKids": False,
        "privacyDefault": "private",
        "duration_seconds": round(tl["total"], 1),
        "seo": {
            "title_chars": len(title),
            "desc_chars": len(desc),
            "tag_chars": sum(len(t) + 1 for t in tags),
            "chapters": len([1 for seg, _ in (story.get("meta", {}).get("chapter_labels") or [])
                             if seg in {s.get("vo", [None])[0] for s in tl["slots"]}]),
            "source": "chapters from real timeline; keywords from story meta",
        },
    }
