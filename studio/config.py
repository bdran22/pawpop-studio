"""PAWPOP STUDIO — central config (GitHub Actions / local sandbox compatible).

All credentials come from environment variables (GitHub Actions secrets).
On the local sandbox, /etc/.z-ai-config is used as a fallback so the same
code runs in both places. Credentials are never printed.
"""
import json
import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
REPO = os.environ.get("PAWPOP_REPO", "bdran22/pawpop-studio")
WORK_DIR = Path(os.environ.get("PAWPOP_WORK", REPO_ROOT / "work"))
ASSETS = WORK_DIR / "assets"
STATE_PATH = REPO_ROOT / "state" / "state.json"

# ------------------------------------------------------------------ channel
CHANNEL_HANDLE = "@pawpopstorieskids"
DUBAI_UTC_OFFSET = 4  # Asia/Dubai, no DST
PUBLISH_HOURS_DUBAI = (9, 21)          # two slots per day, every 12 hours
QC_GATE = 8.5                          # honest quality gate
TARGET_MIN_SECONDS = 480               # >= 8 min unlocks mid-roll ads
FPS = 30
W, H = 1080, 1920
FADE_DUR = 0.35

# production budget inside a 6h GitHub job (minutes)
PRODUCE_BUDGET_MIN = int(os.environ.get("PAWPOP_PRODUCE_BUDGET_MIN", "265"))
ASSEMBLE_BUDGET_MIN = 55

# ------------------------------------------------------------------ Z.ai (ENGINE-A + TTS + LLM + images)
def zai_conf() -> dict:
    """Z.ai REST config: env first, /etc/.z-ai-config fallback (sandbox)."""
    conf = {
        "baseUrl": os.environ.get("ZAI_BASE_URL", "").rstrip("/") or None,
        "apiKey": os.environ.get("ZAI_API_KEY") or None,
        "chatId": os.environ.get("ZAI_CHAT_ID") or None,
        "userId": os.environ.get("ZAI_USER_ID") or None,
        "token": os.environ.get("ZAI_TOKEN") or None,
    }
    if not conf["apiKey"]:
        p = Path("/etc/.z-ai-config")
        if p.exists():
            c = json.loads(p.read_text())
            conf = {
                "baseUrl": c["baseUrl"].rstrip("/"),
                "apiKey": c["apiKey"],
                "chatId": c.get("chatId"),
                "userId": c.get("userId"),
                "token": c.get("token"),
            }
    return conf


ZAI_VIDEO_MODEL = "cogvideox-3"
ZAI_TTS_VOICE = os.environ.get("PAWPOP_TTS_VOICE", "jam")

# ------------------------------------------------------------------ kie.ai (ENGINE-C)
KIE_API_KEY = os.environ.get("KIE_API_KEY", "")
KIE_BASE = "https://api.kie.ai"

# ------------------------------------------------------------------ PixVerse (image hosting / ENGINE-D)
PIXVERSE_API_KEY = os.environ.get("PIXVERSE_API_KEY", "")
PIXVERSE_BASE = "https://app-api.pixverse.ai"

# ------------------------------------------------------------------ YouTube
YT_CLIENT_ID = os.environ.get("YT_CLIENT_ID", "")
YT_CLIENT_SECRET = os.environ.get("YT_CLIENT_SECRET", "")
YT_REFRESH_TOKEN = os.environ.get("YT_REFRESH_TOKEN", "")
YT_CHANNEL_ID = os.environ.get("YT_CHANNEL_ID", "")

# ------------------------------------------------------------------ engine switches
ENABLE_ENGINE_C = os.environ.get("PAWPOP_ENABLE_ENGINE_C", "1") == "1"
ENABLE_ENGINE_D = os.environ.get("PAWPOP_ENABLE_ENGINE_D", "0") == "1"

# ------------------------------------------------------------------ ENGINE-E (free Wan2.2 i2v, HF Space)
# Owner-supplied HuggingFace token (0600 file, never printed). Authenticated
# quota >> anonymous; reachable from sandbox AND GitHub runners.
HF_TOKEN_PATH = Path(os.environ.get(
    "PAWPOP_HF_TOKEN_PATH", "/home/z/my-project/PAWPOP_STUDIO/secrets/hf_token.txt"))
HF_TOKEN = os.environ.get("HF_TOKEN", "")
WAN_SPACE = os.environ.get("WAN_SPACE", "Upsampler/wan-2-2-14b-image-to-video")
# ENGINE-E space pool: same /generate_video signature, tried in order; a
# space with a broken upload store (AppError /tmp/gradio) is skipped for
# the rest of the process and the next space takes over.
WAN_SPACE_POOL = [s for s in os.environ.get("WAN_SPACE_POOL",
    "Upsampler/wan-2-2-14b-image-to-video,Saravutw/WAN2.2_I2V_LIGHTNING_4-8step_custom").split(",") if s]
ENABLE_ENGINE_E = os.environ.get("PAWPOP_ENABLE_ENGINE_E", "1") == "1"

# ------------------------------------------------------------------ ENGINE-F pool (free HF ZeroGPU spaces)
# Wan2.2-Fast: distilled 6-step Wan2.2, ~50s/clip, returns base64 video
# (robust against space file-403). Quality-fragile with aggressive motion,
# so the router only feeds it calm motion prompts. All HF ZeroGPU spaces
# share ONE daily quota pool per token -> router detects quota exhaustion
# and demotes E+F for cooldown_hours.
WANFAST_SPACE = os.environ.get("WANFAST_SPACE", "prithivMLmods/Wan2.2-Fast")
ENABLE_ENGINE_F = os.environ.get("PAWPOP_ENABLE_ENGINE_F", "1") == "1"
HF_QUOTA_COOLDOWN_H = float(os.environ.get("PAWPOP_HF_COOLDOWN_H", "3"))

# ENGINE-K: local animated-camera fallback (unlimited, no network). Off by
# default; producer rounds enable it only for deadline rescue so episodes
# never ship half-done while waiting for quota/credits.
ENABLE_ENGINE_K = os.environ.get("PAWPOP_ENABLE_ENGINE_K", "0") == "1"
ENABLE_ENGINE_G = os.environ.get("PAWPOP_ENABLE_ENGINE_G", "1") == "1"

# ------------------------------------------------------------------ ENGINE-M (ModelScope API-Inference, owner token)
# Free Wan2.2 i2v/t2v via https://api-inference.modelscope.ai/v1
# (owner token from modelscope.ai; account must be bound to Alibaba Cloud
# once at https://modelscope.ai/my/settings/account before inference works —
# until then every call 403/400s and the router backs off cheaply).
# Daily quota: up to 2,000 account calls, per-model caps (video models lower).
MS_TOKEN_PATH = Path(os.environ.get(
    "PAWPOP_MS_TOKEN_PATH", "/home/z/my-project/PAWPOP_STUDIO/secrets/ms_token.txt"))
MS_BASE = os.environ.get("PAWPOP_MS_BASE",
                         "https://api-inference.modelscope.ai/v1")
ENABLE_ENGINE_MS = os.environ.get("PAWPOP_ENABLE_ENGINE_MS", "1") == "1"


def ms_token() -> str:
    try:
        return MS_TOKEN_PATH.read_text().strip()
    except Exception:
        return ""


def hf_token() -> str:
    if HF_TOKEN:
        return HF_TOKEN
    try:
        return HF_TOKEN_PATH.read_text().strip()
    except Exception:
        return ""


def ensure_dirs():
    for p in (WORK_DIR, ASSETS):
        p.mkdir(parents=True, exist_ok=True)
