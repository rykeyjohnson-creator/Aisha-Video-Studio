"""Platform presets for short clips.

The presets are adapted from AutoClip's PlatformStrategy idea (MIT, see NOTICE.md). They describe
the caption style, clip length and post-metadata limits that suit each destination, and point at
one of Aisha Studio's existing templates so a preset never invents a new look.

Every preset here is vertical 9:16 at 1080x1920, because that is what the renderer makes today.
X/Twitter's landscape 16:9 output is deliberately absent: it needs a renderer change that is
outside this phase, so asking for "x" or "twitter" falls back to the vertical preset instead of
pretending landscape support exists.
"""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Platform:
    id: str
    label: str
    aliases: tuple = ()
    layout: str = "crop"
    style: str = "bounce"
    template: str = "b-bounce"
    min_len: int = 15
    max_len: int = 90
    max_clips: int = 6
    description_max: int = 2200
    hashtags: tuple = ()
    notes: str = ""
    aspect: str = "9:16"
    out_w: int = 1080
    out_h: int = 1920
    extra: dict = field(default_factory=dict)

    @property
    def resolution(self) -> str:
        return f"{self.out_w}x{self.out_h}"

    def public(self) -> dict:
        return {
            "id": self.id,
            "label": self.label,
            "aspect": self.aspect,
            "resolution": self.resolution,
            "out_w": self.out_w,
            "out_h": self.out_h,
            "layout": self.layout,
            "style": self.style,
            "template": self.template,
            "min_seconds": self.min_len,
            "max_seconds": self.max_len,
            "recommended_clips": self.max_clips,
            "description_max": self.description_max,
            "suggested_hashtags": list(self.hashtags),
            "notes": self.notes,
        }


PLATFORMS = {
    "tiktok": Platform(
        "tiktok", "TikTok", ("tik", "tt"), layout="crop", style="hype", template="b-hype",
        min_len=15, max_len=90, max_clips=6, description_max=2200, hashtags=("fyp", "foryou", "viral"),
        notes="Fast hook, bold captions. TikTok accepts longer videos, but 15-90 seconds performs best.",
    ),
    "reels": Platform(
        "reels", "Instagram Reels", ("instagram", "ig", "instagram-reels"), layout="crop", style="bounce",
        template="b-bounce", min_len=15, max_len=90, max_clips=6, description_max=2200,
        hashtags=("reels", "reelsinstagram", "explore"),
        notes="Keep the first second visual. Up to 3 minutes is accepted.",
    ),
    "shorts": Platform(
        "shorts", "YouTube Shorts", ("youtube", "yt", "youtube-shorts"), layout="crop", style="bounce",
        template="b-bounce", min_len=15, max_len=60, max_clips=6, description_max=5000,
        hashtags=("shorts", "youtubeshorts"),
        notes="Shorts must be 3 minutes or less. 30-60 seconds is the safest range.",
    ),
    "facebook": Platform(
        "facebook", "Facebook Reels", ("fb", "facebook-reels"), layout="crop", style="bounce",
        template="b-bounce", min_len=15, max_len=90, max_clips=6, description_max=2200,
        hashtags=("reels", "facebookreels"),
        notes="Vertical 9:16 avoids black bars in the Reels player.",
    ),
    "douyin": Platform(
        "douyin", "Douyin", ("dy",), layout="blur", style="hype", template="b-hype",
        min_len=15, max_len=90, max_clips=6, description_max=2000, hashtags=("douyin", "fyp"),
        notes="Blurred fill keeps the whole frame visible; burn captions for sound-off viewing.",
    ),
    "xiaohongshu": Platform(
        "xiaohongshu", "Xiaohongshu", ("xhs", "rednote", "little-red-book"), layout="blur", style="clean",
        template="b-clean", min_len=20, max_len=90, max_clips=6, description_max=1000,
        hashtags=("xiaohongshu", "rednote"),
        notes="A calmer caption style and a useful first line work better than a loud hook.",
    ),
    "vertical": Platform(
        "vertical", "Vertical (generic)", ("default", "auto", "9:16"), layout="crop", style="bounce",
        template="b-bounce", min_len=15, max_len=90, max_clips=6, description_max=2200,
        hashtags=(), notes="Generic vertical preset when the destination is not one of the known apps.",
    ),
}

ALIASES = {a: p.id for p in PLATFORMS.values() for a in (p.id, *p.aliases)}

# The preset ids this build can actually render. A caller asking for anything else gets `vertical`.
RENDERABLE = tuple(PLATFORMS)


def get(name: str = "vertical") -> Platform:
    key = str(name or "vertical").strip().lower().replace("_", "-").replace(" ", "-")
    return PLATFORMS[ALIASES.get(key, "vertical")]


def all_public() -> list:
    return [p.public() for p in PLATFORMS.values()]


def template_for(name: str = "vertical") -> str:
    """The built-in template a preset uses, so callers can hand the same look to the job queue."""
    return get(name).template


def options_for(name: str = "vertical", overrides: dict | None = None) -> dict:
    """Job options for a platform, with a small set of caller overrides.

    The overrides cannot escape the preset's own limits: a caller may ask for fewer or shorter
    clips, never for more than the platform allows. Only options the local job queue understands
    are returned; anything else in `overrides` is ignored rather than passed through.
    """
    p = get(name)
    over = overrides if isinstance(overrides, dict) else {}
    aliases = {"min_seconds": "min_len", "max_seconds": "max_len", "clip_count": "max_clips",
               "caption_style": "style"}

    def number(*keys, limit, low):
        for key in keys:
            if key in over and over[key] not in ("", None):
                try:
                    return max(low, min(limit, int(float(over[key]))))
                except (TypeError, ValueError, OverflowError):
                    break
        return None

    max_clips = number("max_clips", "clip_count", limit=p.max_clips, low=1) or p.max_clips
    max_len = number("max_len", "max_seconds", limit=p.max_len, low=5) or p.max_len
    min_len = number("min_len", "min_seconds", limit=p.min_len, low=5) or p.min_len
    if min_len >= max_len:
        min_len = max(5, max_len - 5)
    style = over.get("style") or over.get("caption_style")
    style = style if style in ("bounce", "hype", "clean") else p.style
    layout = over.get("layout")
    layout = layout if layout in ("blur", "zoom", "crop", "left", "right", "fit") else p.layout

    def yes_no(key, fallback):
        value = over.get(key)
        return value if isinstance(value, bool) else fallback

    out = {"max_clips": max_clips, "min_len": min_len, "max_len": max_len, "style": style,
           "layout": layout, "template": p.template, "captions": yes_no("captions", True)}
    if over.get("quality") not in ("", None):
        try:
            out["quality"] = max(360, min(2160, int(float(over["quality"]))))
        except (TypeError, ValueError, OverflowError):
            pass
    for key in ("range_start", "range_end"):
        if over.get(key) not in ("", None):
            try:
                out[key] = max(0.0, float(over[key]))
            except (TypeError, ValueError, OverflowError):
                pass
    return out
