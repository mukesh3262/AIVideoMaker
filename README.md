# ScriptReel — Free AI Video Studio

Turn any script or story into a narrated video — cartoon, anime, realistic, 3D, or
watercolor style — using only free services. Runs entirely on your machine, no API keys,
no GPU needed.

**How it works:** your script is split into scenes → each scene gets a free AI-generated
image (Pollinations.ai) → free AI voiceover (Microsoft Edge neural voices, English/Hindi/
Gujarati) → FFmpeg animates the images with Ken Burns pan/zoom motion, burns in subtitles,
and mixes optional background music.

## Setup (one time)

```bash
sudo apt update && sudo apt install -y ffmpeg python3.12-venv

cd /var/www/html/AIVideo
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

cp .env.example .env   # then paste your keys into .env
```

**API keys (both free):**
- `CF_ACCOUNT_ID` + `CF_API_TOKEN` — image generation via Cloudflare Workers AI
  (FLUX schnell, free 10,000 neurons/day ≈ 50+ images, no credit card).
  See `.env.example` for the 3-step setup. **Required for good results.**
- `GEMINI_API_KEY` — smart scene splitting via Gemini's free text tier
  (https://aistudio.google.com/apikey). Optional: without it, scenes are split by
  sentence boundaries instead.
- `HF_TOKEN` — enables the **Real animation** motion option: each scene image is
  animated into a true motion clip (LTX-Video on a free Hugging Face ZeroGPU space).
  Free quota is a few GPU-minutes per day; over-quota scenes fall back to camera
  motion automatically. Token (Read) from https://huggingface.co/settings/tokens.

Without any keys the app falls back to Pollinations (keyless), which is heavily
rate-limited and often produces placeholder frames.

## Run

```bash
./run.sh
# open http://127.0.0.1:8000
```

## Background music (optional)

Drop royalty-free / CC0 `.mp3` files into `static/bgm/` — they appear in the **Music**
dropdown automatically. Music is looped, ducked under the narration, and trimmed to the
video length.

## Notes

- Internet is required during generation (image + voice APIs are online services).
  If an API hiccups, the app retries, then degrades gracefully (placeholder image /
  silent scene) instead of failing the whole video.
- Videos are saved in `outputs/`. Delete old ones from the Library section in the UI
  to reclaim disk space.
- Hindi and Gujarati scripts get the correct subtitle fonts automatically.
