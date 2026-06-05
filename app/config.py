"""Central configuration: paths, video sizes, fonts, tunables."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv() -> None:
    """Tiny .env loader (KEY=VALUE lines) — avoids a python-dotenv dependency."""
    env_file = BASE_DIR / ".env"
    if not env_file.is_file():
        return
    for line in env_file.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, _, value = line.partition("=")
            os.environ.setdefault(key.strip(), value.strip().strip("'\""))


_load_dotenv()
OUTPUT_DIR = BASE_DIR / "outputs"
WORK_DIR = BASE_DIR / "work"
STATIC_DIR = BASE_DIR / "static"
BGM_DIR = STATIC_DIR / "bgm"
DB_PATH = BASE_DIR / "history.db"

# Aspect ratio -> (image gen size, final video size)
ASPECT_RATIOS = {
    "16:9": {"label": "Landscape (YouTube) 16:9", "img": (1024, 576), "video": (1280, 720)},
    "9:16": {"label": "Portrait (Shorts/Reels) 9:16", "img": (576, 1024), "video": (720, 1280)},
    "1:1": {"label": "Square 1:1", "img": (768, 768), "video": (720, 720)},
}

FPS = 24
CRF = 23
PRESET = "veryfast"

MAX_SCENES = 12
MIN_SCENES = 3
SCRIPT_MAX_CHARS = 5000

# Hugging Face (real animation via free ZeroGPU space — LTX image-to-video)
HF_TOKEN = os.environ.get("HF_TOKEN", "")
# zerogpu-aoti/wan2-2-fp8da-aoti-faster: optimized Wan 2.2 image-to-video, verified RUNNING.
# (Lightricks/ltx-video-distilled currently raises RuntimeError server-side, 2026-06-04.)
HF_VIDEO_SPACE = os.environ.get("HF_VIDEO_SPACE", "zerogpu-aoti/wan2-2-fp8da-aoti-faster")
ANIM_MIN_SECONDS = 2.0
ANIM_MAX_SECONDS = 5.0  # Wan 2.2 space caps around 5s; narration overrun freeze-frames
ANIM_MAX_PAD = 60  # tpad freeze-frame budget (covers any narration overrun)
# LTX wants dims in multiples of 32; ffmpeg re-fits to the final video size anyway.
ANIM_DIMS = {"16:9": (704, 384), "9:16": (384, 704), "1:1": (512, 512)}

# Cloudflare Workers AI (primary image provider — free 10k neurons/day)
CF_ACCOUNT_ID = os.environ.get("CF_ACCOUNT_ID", "")
CF_API_TOKEN = os.environ.get("CF_API_TOKEN", "")
CF_AI_RUN = "https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{model}"
CF_IMAGE_MODEL = "@cf/black-forest-labs/flux-1-schnell"          # 1024x1024, JSON+base64
CF_IMAGE_MODEL_FALLBACK = "@cf/bytedance/stable-diffusion-xl-lightning"  # custom w/h, binary

# Together.ai (optional image provider — requires payment info since 2026)
TOGETHER_API_KEY = os.environ.get("TOGETHER_API_KEY", "")
TOGETHER_IMAGE_API = "https://api.together.xyz/v1/images/generations"
TOGETHER_IMAGE_MODEL = "black-forest-labs/FLUX.1-schnell-Free"

# Google Gemini (scene splitting — free tier key from aistudio.google.com)
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
GEMINI_IMAGE_MODEL = "gemini-2.5-flash-image"
GEMINI_TEXT_MODEL = "gemini-2.5-flash"

# Pollinations endpoints (keyless fallback — heavily rate-limited since 2026)
IMAGE_API = "https://image.pollinations.ai/prompt/{prompt}"
TEXT_API = "https://text.pollinations.ai/"

HTTP_TIMEOUT = 120  # seconds per request
RETRY_ATTEMPTS = 3
RETRY_BACKOFF = (2, 6, 15)  # seconds before each retry
IMAGE_CONCURRENCY = 2  # Together free tier is rate-limited (~6-10 img/min)

MIN_FREE_DISK_BYTES = 2 * 1024**3  # fail fast under 2GB free

FONT_LATIN = "DejaVu Sans"
FONT_DEVANAGARI = "Lohit Devanagari"
FONT_LATIN_FILE = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"

BGM_VOLUME = 0.15
SILENT_SCENE_SECONDS = 4.0  # fallback clip length when TTS fails
