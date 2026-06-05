"""Visual style -> image prompt suffix."""

STYLES = {
    "cartoon": {
        "label": "Cartoon Animation",
        "suffix": "colorful 2D cartoon illustration, animation style, vibrant colors, "
                  "clean lines, storybook art, no text, no watermark",
    },
    "anime": {
        "label": "Anime",
        "suffix": "anime style illustration, studio ghibli inspired, detailed background, "
                  "cinematic lighting, no text, no watermark",
    },
    "realistic": {
        "label": "Realistic / Cinematic",
        "suffix": "photorealistic, cinematic photography, dramatic lighting, ultra detailed, "
                  "35mm film still, no text, no watermark",
    },
    "3d": {
        "label": "3D Animation (Pixar-like)",
        "suffix": "3D animated movie still, pixar style render, soft lighting, expressive characters, "
                  "high quality CGI, no text, no watermark",
    },
    "watercolor": {
        "label": "Watercolor Art",
        "suffix": "soft watercolor painting, gentle brush strokes, pastel colors, artistic, "
                  "no text, no watermark",
    },
}


def style_suffix(style_key: str) -> str:
    return STYLES.get(style_key, STYLES["cartoon"])["suffix"]
