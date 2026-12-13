"""The Edit Studio: a VN-style timeline that renders with ffmpeg, and a Gemini edit plan.

The browser keeps the timeline smooth and instant (CSS looks, WebAudio voices). Nothing is encoded until the person
presses Export: then the same look, voice, on-screen text and cut markers are made into one 9:16 MP4 here.

    POST /api/editor/plan    a plan from Gemini (falls back to a good local plan when no key is saved)
    POST /api/editor/render  make the MP4
    GET  /editmedia/<name>   play or download the MP4
"""
from __future__ import annotations

import json
import re
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

from . import brain, config

EDIT_DIR = config.DATA_DIR / "edits"
FONT = config.ROOT / "studio" / "fonts" / "LuckiestGuy-Regular.ttf"

# Every look is a real ffmpeg filter chain. "strength" (0..2) makes it heavier or lighter; the browser uses the same
# names with CSS filters, so what the timeline shows is what comes out.
LOOKS = {
    "clean":     "Clean, true colour",
    "hype":      "Hype, punchy colour and sharp edges",
    "funny":     "Funny, loud colour and a comic wobble",
    "vhs":       "VHS, soft tape grain",
    "cinematic": "Cinematic, teal shadows and a vignette",
    "neon":      "Neon, electric colour",
    "bw":        "Black and white, high contrast",
    "warm":      "Warm gold, filmic",
}
VOICES = {
    "normal":   "Natural voice",
    "chipmunk": "Chipmunk, high and fast",
    "deep":     "Deep, slowed down",
    "echo":     "Echo, big room",
    "robot":    "Robot, metallic",
    "radio":    "Radio, small speaker",
}
# Music beds that ship with the studio. They are mixed under the clip at a low level, the same in the preview and the
# export. A key maps to (file under web/brand, the name people see).
MUSIC = {
    "lofi": (config.ROOT / "web" / "brand" / "music-lofi.m4a", "Lo-fi"),
    "hype": (config.ROOT / "web" / "brand" / "music-hype.m4a", "Hype"),
    "soft": (config.ROOT / "web" / "brand" / "music-soft.m4a", "Soft"),
}
QUALITIES = {"1080": (1080, 1920), "720": (720, 1280)}
# Frame shapes VN offers, at the vertical HD size; 720p is two thirds of each.
ASPECTS = {
    "9:16": (1080, 1920),
    "4:5": (1080, 1350),
    "1:1": (1080, 1080),
    "16:9": (1920, 1080),
}
SPEEDS = (0.5, 0.75, 1.0, 1.25, 1.5, 2.0)
MAX_FADE = 3.0
MAX_SECONDS = 90


def _num(v, lo, hi, default=None):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return default
    if f != f:  # NaN
        return default
    return max(lo, min(hi, f))


def _ffpath(p) -> str:
    """A path that ffmpeg's filter parser will read as one value."""
    return str(p).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")


def look_filter(name: str, strength=1.0) -> str:
    s = _num(strength, 0.0, 2.0, 1.0)
    c = 1 + 0.18 * s
    sat = 1 + 0.35 * s
    if name == "hype":
        return (f"eq=contrast={c:.3f}:saturation={sat:.3f}:gamma=1.02,"
                f"unsharp=5:5:{0.7 * s:.2f}:3:3:0.25")
    if name == "funny":
        return (f"eq=contrast={1 + 0.12 * s:.3f}:saturation={1 + 0.65 * s:.3f}:gamma=1.04,"
                f"hue=h={6 * s:.2f},unsharp=5:5:{0.5 * s:.2f}:5:5:0")
    if name == "vhs":
        return (f"eq=contrast={1 - 0.06 * s:.3f}:saturation={1 - 0.2 * s:.3f}:brightness={0.02 * s:.3f},"
                f"noise=alls={int(6 * s)}:allf=t+u,vignette=PI/{5.6 - 0.7 * s:.2f}")
    if name == "cinematic":
        return (f"eq=contrast={1 + 0.14 * s:.3f}:saturation={1 - 0.12 * s:.3f}:gamma=0.98,"
                f"colorbalance=bs={0.18 * s:.3f}:bm={0.06 * s:.3f}:rs={-0.03 * s:.3f},"
                f"vignette=PI/{4.6 - 0.3 * s:.2f}")
    if name == "neon":
        return (f"eq=contrast={1 + 0.12 * s:.3f}:saturation={1 + 0.55 * s:.3f},"
                f"colorbalance=rs={0.16 * s:.3f}:bs={0.24 * s:.3f}:gm={-0.05 * s:.3f},"
                f"unsharp=5:5:{0.5 * s:.2f}:3:3:0")
    if name == "bw":
        return f"hue=s=0,eq=contrast={1 + 0.22 * s:.3f}:brightness=0.01"
    if name == "warm":
        return (f"eq=saturation={1 + 0.14 * s:.3f}:contrast={1 + 0.06 * s:.3f},"
                f"colorbalance=rs={0.15 * s:.3f}:gs={0.04 * s:.3f}:bs={-0.12 * s:.3f}")
    return f"eq=contrast={1 + 0.05 * s:.3f}:saturation={1 + 0.06 * s:.3f}"


def voice_filter(name: str) -> str:
    if name == "chipmunk":
        return "asetrate=48000*1.42,aresample=48000,atempo=0.7042,volume=1.08"
    if name == "deep":
        return "asetrate=48000*0.80,aresample=48000,atempo=1.25,volume=1.12"
    if name == "echo":
        return "aecho=0.8:0.9:420|760:0.32|0.2,volume=1.1"
    if name == "robot":
        return "tremolo=f=22:d=0.62,acompressor=threshold=0.07:ratio=5:attack=4:release=90,aecho=0.8:0.86:14:0.18,volume=1.1"
    if name == "radio":
        return "highpass=f=420,lowpass=f=2900,acompressor=threshold=0.06:ratio=5:attack=5:release=80,volume=1.35"
    return "volume=1.0"


def grade_filter(brightness=0.0, contrast=1.0, saturation=1.0, warmth=0.0) -> str:
    """The colour adjustment sliders, stacked on top of whichever look is chosen."""
    b = _num(brightness, -0.5, 0.5, 0.0)
    c = _num(contrast, 0.5, 1.8, 1.0)
    sat = _num(saturation, 0.0, 2.0, 1.0)
    w = _num(warmth, -1.0, 1.0, 0.0)
    out = f"eq=brightness={b:.3f}:contrast={c:.3f}:saturation={sat:.3f}"
    if abs(w) > 0.001:
        out += f",colorbalance=rs={0.28 * w:.3f}:gs={0.04 * w:.3f}:bs={-0.28 * w:.3f}"
    return out


def audio_chain(name: str, volume=1.0, speed=1.0, fade_in=0.0, fade_out=0.0, length=0.0) -> str:
    """Voice effect, clip speed, level and the fades, in one filter chain."""
    parts = [voice_filter(name)]
    sp = _num(speed, 0.5, 2.0, 1.0)
    if abs(sp - 1.0) > 0.001:
        parts.append(f"atempo={sp:.4f}")
    parts.append(f"volume={_num(volume, 0.0, 2.0, 1.0):.3f}")
    fi = _num(fade_in, 0.0, MAX_FADE, 0.0)
    fo = _num(fade_out, 0.0, MAX_FADE, 0.0)
    if fi > 0.001:
        parts.append(f"afade=t=in:st=0:d={fi:.3f}")
    if fo > 0.001 and length > 0:
        parts.append(f"afade=t=out:st={max(0.0, length - fo):.3f}:d={fo:.3f}")
    return ",".join(parts)


def _probe(src: Path) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration:stream=codec_type,width,height", "-of", "json", str(src)],
        capture_output=True, text=True, timeout=30,
    )
    try:
        data = json.loads(out.stdout or "{}")
    except ValueError:
        data = {}
    streams = data.get("streams") or []
    dur = _num((data.get("format") or {}).get("duration"), 0, 10_000, 0) or 0
    return {"duration": dur, "audio": any(s.get("codec_type") == "audio" for s in streams),
            "video": any(s.get("codec_type") == "video" for s in streams)}


def source_path(body: dict, uid: str) -> Path:
    """Only files this person may edit: a demo clip, or one of their own finished clips."""
    src = str(body.get("source") or "")
    m = re.fullmatch(r"/brand/([\w.-]{1,80}\.mp4)", src)
    if m:
        p = (config.ROOT / "web" / "brand" / m.group(1)).resolve()
        if p.is_file() and p.parent == (config.ROOT / "web" / "brand").resolve():
            return p
    jid, cid = str(body.get("job") or ""), str(body.get("clip") or "")
    if re.fullmatch(r"[\w-]{8,60}", jid) and re.fullmatch(r"[\w-]{1,60}", cid):
        from . import jobs
        job = jobs.get(jid)
        if job and job.get("user") == uid:
            clip = next((c for c in job.get("clips", []) if str(c.get("id")) == cid), None)
            if clip and clip.get("file"):
                p = Path(job["dir"]) / "clips" / Path(str(clip["file"])).name
                if p.is_file():
                    return p
    raise ValueError("Choose a clip to edit first.")


def _segments(zones, start: float, end: float, base_look: str):
    """Sorted, gap-free stretches that cover exactly the part being exported."""
    clean = []
    for z in list(zones or [])[:8]:
        if not isinstance(z, dict):
            continue
        a = _num(z.get("from"), start, end, None)
        b = _num(z.get("to"), start, end, None)
        look = str(z.get("look") or base_look)
        if a is None or b is None or b - a < 0.08:
            continue
        if look not in LOOKS:
            look = base_look
        clean.append((a, b, look))
    clean.sort()
    out, at = [], start
    for a, b, look in clean:
        a, b = max(a, at), min(b, end)
        if b - a < 0.08:
            continue
        if a - at > 0.08:
            out.append((at, a, base_look))
        out.append((a, b, look))
        at = b
    if end - at > 0.08:
        out.append((at, end, base_look))
    if not out:
        out = [(start, end, base_look)]
    return out


def _text_lines(text: str) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).strip()[:80]
    if not text:
        return ""
    words, lines, line = text.split(" "), [], ""
    for w in words:
        if len(line) + len(w) + 1 > 16 and line:
            lines.append(line)
            line = w
        else:
            line = f"{line} {w}".strip()
    if line:
        lines.append(line)
    return "\n".join(lines[:3])


def _sticker_list(items, start: float, end: float):
    """Short text badges with a start and end, kept inside the part being exported."""
    out = []
    for s in list(items or [])[:6]:
        if not isinstance(s, dict):
            continue
        words = re.sub(r"\s+", " ", str(s.get("text") or "")).strip()[:24]
        if not words:
            continue
        a = _num(s.get("from"), start, end, None)
        b = _num(s.get("to"), start, end, None)
        if a is None or b is None or b - a < 0.2:
            continue
        out.append({"text": words, "from": max(start, a), "to": min(end, b)})
    return out


def render(body: dict, uid: str) -> dict:
    src = source_path(body, uid)
    info = _probe(src)
    if not info["video"] or info["duration"] < 0.2:
        raise ValueError("That file has no video in it.")
    dur = min(info["duration"], MAX_SECONDS)
    start = _num(body.get("start"), 0, max(0, dur - 0.15), 0) or 0
    end = _num(body.get("end"), start + 0.2, dur, dur) or dur
    if end - start < 0.2:
        raise ValueError("The clip is too short to edit.")
    look = str(body.get("look") or "clean")
    look = look if look in LOOKS else "clean"
    voice = str(body.get("voice") or "normal")
    voice = voice if voice in VOICES else "normal"
    strength = _num(body.get("strength"), 0.2, 2.0, 1.0)
    text = _text_lines(body.get("text"))
    zones = _segments(body.get("zones"), start, end, look)
    stickers = _sticker_list(body.get("stickers"), start, end)
    fit = "blur" if str(body.get("fit") or "") == "blur" else "fill"
    quality = str(body.get("quality") or "1080").replace("p", "").strip()
    quality = quality if quality in QUALITIES else "1080"
    aspect = str(body.get("aspect") or "9:16")
    aspect = aspect if aspect in ASPECTS else "9:16"
    out_w, out_h = ASPECTS[aspect]
    if quality == "720":
        out_w = max(2, round(out_w * 2 / 3 / 2) * 2)
        out_h = max(2, round(out_h * 2 / 3 / 2) * 2)
    music = str(body.get("music") or "")
    music = music if music in MUSIC else ""
    speed = _num(body.get("speed"), 0.5, 2.0, 1.0)
    brightness = _num(body.get("brightness"), -0.5, 0.5, 0.0)
    contrast = _num(body.get("contrast"), 0.5, 1.8, 1.0)
    saturation = _num(body.get("saturation"), 0.0, 2.0, 1.0)
    warmth = _num(body.get("warmth"), -1.0, 1.0, 0.0)
    volume = _num(body.get("volume"), 0.0, 2.0, 1.0)
    music_volume = _num(body.get("music_volume"), 0.0, 1.0, 0.22)
    clip_len = max(0.2, (end - start) / speed)
    fade_in = min(_num(body.get("fade_in"), 0.0, MAX_FADE, 0.0), clip_len / 2)
    fade_out = min(_num(body.get("fade_out"), 0.0, MAX_FADE, 0.0), clip_len / 2)
    grade = grade_filter(brightness, contrast, saturation, warmth)

    EDIT_DIR.mkdir(parents=True, exist_ok=True)
    _prune()
    name = f"{uuid.uuid4().hex[:16]}.mp4"
    final = EDIT_DIR / name
    tmp = Path(tempfile.mkdtemp(prefix="edit-", dir=str(config.TMP_DIR if config.TMP_DIR.is_dir() else EDIT_DIR)))
    try:
        seg_files = []
        if fit == "blur":
            # A soft, darkened copy of the video fills the frame; the real picture sits contained on top.
            blur = max(16, round(46 * out_w / 1080))
            base = (
                "split=2[bga][fga];"
                f"[bga]scale={out_w}:{out_h}:force_original_aspect_ratio=increase,crop={out_w}:{out_h},"
                f"boxblur={blur}:2,eq=brightness=-0.14[bgb];"
                f"[fga]scale={out_w}:{out_h}:force_original_aspect_ratio=decrease[fgs];"
                f"[bgb][fgs]overlay=(W-w)/2:(H-h)/2,setsar=1,fps=30"
            )
        else:
            base = (f"scale={out_w}:{out_h}:force_original_aspect_ratio=increase,"
                    f"crop={out_w}:{out_h},setsar=1,fps=30")
        for i, (a, b, zl) in enumerate(zones):
            seg = tmp / f"seg{i}.mp4"
            speed_filter = "" if abs(speed - 1.0) < 0.001 else f"setpts=PTS/{speed:.6f},"
            cmd = ["ffmpeg", "-y", "-v", "error", "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", str(src),
                   "-an", "-vf", f"{speed_filter}{look_filter(zl, strength)},{grade},{base}",
                   "-c:v", "libx264", "-preset", "veryfast", "-crf", "20" if quality == "1080" else "22",
                   "-pix_fmt", "yuv420p", str(seg)]
            _run(cmd)
            seg_files.append(seg)
        body_file = tmp / "body.mp4"
        if len(seg_files) == 1:
            body_file = seg_files[0]
        else:
            list_file = tmp / "list.txt"
            list_file.write_text("".join(f"file '{s.as_posix()}'\n" for s in seg_files), encoding="utf-8")
            _run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(list_file),
                  "-c", "copy", str(body_file)])

        scale = out_w / 1080
        draws = []
        if text:
            txt = tmp / "text.txt"
            txt.write_text(text, encoding="utf-8")
            draws.append(
                "drawtext=" + ":".join([
                    f"fontfile='{_ffpath(FONT)}'",
                    f"textfile='{_ffpath(txt)}'",
                    "fontcolor=0xF4D3A0", f"fontsize={round(86 * scale)}", f"line_spacing={round(16 * scale)}",
                    f"borderw={max(3, round(9 * scale))}", "bordercolor=0x1A0D00",
                    "x=(w-text_w)/2", "y=h*0.13",
                ])
            )
        for i, s in enumerate(stickers):
            stxt = tmp / f"sticker{i}.txt"
            stxt.write_text(s["text"], encoding="utf-8")
            a, b = (s["from"] - start) / speed, (s["to"] - start) / speed
            draws.append(
                "drawtext=" + ":".join([
                    f"fontfile='{_ffpath(FONT)}'",
                    f"textfile='{_ffpath(stxt)}'",
                    "fontcolor=0xF4D3A0", f"fontsize={max(24, round(54 * scale))}",
                    f"box=1", "boxcolor=0x0B0614@0.74", f"boxborderw={max(8, round(16 * scale))}",
                    f"borderw={max(2, round(3 * scale))}", "bordercolor=0x1A0D00",
                    "x=(w-text_w)/2", f"y=h*{0.66 + 0.12 * i:.2f}",
                    f"enable='between(t,{max(0.0, a):.3f},{max(0.2, b):.3f})'",
                ])
            )
        draw = ",".join(draws)
        vpost = []
        if fade_in > 0.001:
            vpost.append(f"fade=t=in:st=0:d={fade_in:.3f}")
        if fade_out > 0.001:
            vpost.append(f"fade=t=out:st={max(0.0, clip_len - fade_out):.3f}:d={fade_out:.3f}")
        if draw:
            vpost.append(draw)
        cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(body_file)]
        if info["audio"]:
            # The source stretch, not the finished length: the speed filter shortens or lengthens it afterwards.
            cmd += ["-ss", f"{start:.3f}", "-t", f"{end - start:.3f}", "-i", str(src)]
        music_index = None
        if music:
            cmd += ["-stream_loop", "-1", "-t", f"{clip_len:.3f}", "-i", str(MUSIC[music][0])]
            music_index = 2 if info["audio"] else 1

        if music:
            # One filtergraph for video text and the music mix, so the audio and the picture stay in step.
            graph, vmap, amap = [], "0:v", None
            if vpost:
                graph.append(f"[0:v]{','.join(vpost)}[v]")
                vmap = "[v]"
            if info["audio"]:
                graph.append(f"[1:a]{audio_chain(voice, volume, speed, fade_in, fade_out, clip_len)}[va]")
                mfade = ""
                if fade_in > 0.001:
                    mfade += f",afade=t=in:st=0:d={fade_in:.3f}"
                if fade_out > 0.001:
                    mfade += f",afade=t=out:st={max(0.0, clip_len - fade_out):.3f}:d={fade_out:.3f}"
                graph.append(f"[{music_index}:a]volume={music_volume:.3f},atrim=duration={clip_len:.3f},"
                             f"asetpts=N/SR/TB{mfade}[ma]")
                graph.append("[va][ma]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
                             "alimiter=limit=0.95[a]")
                amap = "[a]"
            else:
                mfade = ""
                if fade_in > 0.001:
                    mfade += f",afade=t=in:st=0:d={fade_in:.3f}"
                if fade_out > 0.001:
                    mfade += f",afade=t=out:st={max(0.0, clip_len - fade_out):.3f}:d={fade_out:.3f}"
                graph.append(f"[{music_index}:a]volume={music_volume:.3f},atrim=duration={clip_len:.3f}{mfade}[a]")
                amap = "[a]"
            cmd += ["-filter_complex", ";".join(graph), "-map", vmap, "-map", amap]
        else:
            cmd += ["-map", "0:v"]
            if info["audio"]:
                cmd += ["-map", "1:a:0", "-af",
                        audio_chain(voice, volume, speed, fade_in, fade_out, clip_len)]
            if vpost:
                cmd += ["-vf", ",".join(vpost)]

        cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20" if quality == "1080" else "22",
                "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k" if quality == "1080" else "128k",
                "-shortest", "-movflags", "+faststart", str(final)]
        _run(cmd, timeout=240)
        if not final.is_file() or final.stat().st_size < 1000:
            raise RuntimeError("The video came out empty. Try a shorter cut.")
        return {"url": f"/editmedia/{name}", "name": name, "seconds": round(clip_len, 2),
                "look": look, "voice": voice, "zones": len(zones), "stickers": len(stickers),
                "fit": fit, "quality": f"{quality}p", "size": [out_w, out_h], "aspect": aspect,
                "speed": speed, "fade_in": round(fade_in, 2), "fade_out": round(fade_out, 2),
                "colour": {"brightness": brightness, "contrast": contrast,
                           "saturation": saturation, "warmth": warmth},
                "volume": volume, "music_volume": music_volume,
                "music": MUSIC[music][1] if music else "", "music_key": music,
                "size_mb": round(final.stat().st_size / 1048576, 1)}
    finally:
        for f in tmp.glob("*"):
            try:
                f.unlink()
            except OSError:
                pass
        try:
            tmp.rmdir()
        except OSError:
            pass


def _run(cmd, timeout=120):
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if r.returncode:
        reason = (r.stderr or "").strip().splitlines()
        raise RuntimeError(reason[-1][:240] if reason else "ffmpeg could not make the video.")


def _prune():
    """Keep the edit folder small: the newest 40 exports, and nothing older than a week."""
    try:
        files = sorted(EDIT_DIR.glob("*.mp4"), key=lambda f: f.stat().st_mtime, reverse=True)
        cutoff = time.time() - 7 * 86400
        for i, f in enumerate(files):
            if i >= 40 or f.stat().st_mtime < cutoff:
                f.unlink(missing_ok=True)
    except OSError:
        pass


# ------------------------------------------------------------------ the plan
PLAN_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "look": {"type": "STRING"},
        "voice": {"type": "STRING"},
        "text": {"type": "STRING"},
        "strength": {"type": "NUMBER"},
        "zones": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "from": {"type": "NUMBER"}, "to": {"type": "NUMBER"},
                    "look": {"type": "STRING"}, "why": {"type": "STRING"},
                },
                "required": ["from", "to", "look", "why"],
            },
        },
        "reason": {"type": "STRING"},
    },
    "required": ["look", "voice", "text", "strength", "zones", "reason"],
}

PLAN_HEAD = """You are Aisha, an editor for short vertical clips (TikTok, Reels, Shorts). Choose the cut's look,
its voice effect, one short on-screen line, and 2 to 4 colour-coded stretches ("zones") that cover the clip.
Be bold but readable. Funny moments get "funny" or "hype"; quiet moments "cinematic" or "clean".
Voice effects: normal, chipmunk, deep, echo, robot, radio. Looks: """ + ", ".join(LOOKS) + """.
Times are in seconds from the start of the clip. Zones must not overlap. Keep the on-screen line under 6 words.
Answer as JSON that follows the schema."""


def plan(body: dict) -> dict:
    dur = _num(body.get("duration"), 0.5, MAX_SECONDS, 8) or 8
    title = str(body.get("title") or "Untitled clip")[:120]
    started = time.time()
    if config.ai_ready():
        prompt = (PLAN_HEAD + f"\n\nClip title: {title}\nClip length: {dur:.2f} seconds\n"
                  "Cut it for a viewer who has never seen the stream. Reply with the JSON only.")
        try:
            out, model, used = brain.ask_ai(prompt, PLAN_SCHEMA, purpose="Edit studio plan", timeout=60, cheap=True)
            zones = []
            for z in list(out.get("zones") or [])[:4]:
                a = _num(z.get("from"), 0, dur, None)
                b = _num(z.get("to"), 0, dur, None)
                lk = str(z.get("look") or "")
                if a is not None and b is not None and b > a and lk in LOOKS:
                    zones.append({"from": round(a, 2), "to": round(b, 2), "look": lk,
                                  "why": str(z.get("why") or "")[:80]})
            look = str(out.get("look") or "clean")
            voice = str(out.get("voice") or "normal")
            return {"look": look if look in LOOKS else "clean",
                    "voice": voice if voice in VOICES else "normal",
                    "strength": round(_num(out.get("strength"), 0.4, 1.8, 1.0), 2),
                    "text": _text_lines(out.get("text") or title).replace("\n", " ")[:60],
                    "zones": zones, "reason": str(out.get("reason") or "")[:220],
                    "engine": "Gemini", "model": model, "seconds": round(time.time() - started, 1)}
        except Exception:  # noqa: BLE001 - a local plan is always better than an error in the editor
            pass
    return _local_plan(dur, title)


def _local_plan(dur: float, title: str) -> dict:
    words = [w for w in re.findall(r"[A-Za-z0-9']+", title)][:4]
    clip = max(1.2, dur / 3)
    looks = ["hype", "funny", "cinematic"] if dur >= 5 else ["hype", "cinematic"]
    zones = []
    at = 0.0
    for i, lk in enumerate(looks):
        to = dur if i == len(looks) - 1 else min(dur, at + (dur / len(looks)))
        if to - at > 0.3:
            zones.append({"from": round(at, 2), "to": round(to, 2), "look": lk,
                          "why": ["the hook", "the reaction", "the payoff"][i] if i < 3 else "the beat"})
        at = to
    return {"look": looks[0], "voice": "normal", "strength": 1.1,
            "text": (" ".join(words) or "WATCH THIS").upper()[:48],
            "zones": zones, "reason": "A quick local plan: strong hook, funny reaction, cinematic payoff. "
                                     "Add a Gemini key for a plan that reads the moment.",
            "engine": "Local", "model": "", "seconds": 0.0}
