"""Curated edge-tts voices."""

VOICES = [
    {"id": "en-US-AriaNeural", "label": "Aria — English (US), female"},
    {"id": "en-US-GuyNeural", "label": "Guy — English (US), male"},
    {"id": "en-US-AnaNeural", "label": "Ana — English (US), child"},
    {"id": "en-GB-SoniaNeural", "label": "Sonia — English (UK), female"},
    {"id": "en-IN-NeerjaNeural", "label": "Neerja — English (India), female"},
    {"id": "en-IN-PrabhatNeural", "label": "Prabhat — English (India), male"},
    {"id": "hi-IN-SwaraNeural", "label": "Swara — Hindi, female"},
    {"id": "hi-IN-MadhurNeural", "label": "Madhur — Hindi, male"},
    {"id": "gu-IN-DhwaniNeural", "label": "Dhwani — Gujarati, female"},
    {"id": "gu-IN-NiranjanNeural", "label": "Niranjan — Gujarati, male"},
]

# Subtitle font per language family (libass FontName). DejaVu covers Latin.
_FONT_BY_PREFIX = {
    "hi-IN": "Lohit Devanagari",
    "mr-IN": "Lohit Devanagari",
    "gu-IN": "Lohit Gujarati",
}


def subtitle_font(voice_id: str) -> str:
    for prefix, font in _FONT_BY_PREFIX.items():
        if voice_id.startswith(prefix):
            return font
    return "DejaVu Sans"
