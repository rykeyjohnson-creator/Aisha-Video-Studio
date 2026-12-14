"""Smart Attention: find what matters in a clip, decide what deserves a mark, and draw it.

The effect is deliberately small and optional. It never runs unless a clip's look asks for it, it never raises into the
render, and it uses what the studio already has: OpenCV's YuNet face finder (the one used for the streamer's cam), the
ffmpeg frame reader and shot cutter from studio/split.py, and the clip's own transcript words.

Green says "this is the important subject". Red is reserved for danger, threats or conflict, and only when the words
and the picture agree. Nothing is drawn for a low-confidence guess.

The picture is drawn as an ASS vector layer before the captions, so it needs no extra video pass and the captions stay
on top. See docs/ATTENTION-AUDIT.md for the design and limits.
"""
from __future__ import annotations

import math
import time
import traceback
from pathlib import Path

from . import config, split, templates

W, H = config.OUT_W, config.OUT_H
FACE_EVERY = 6              # faces are looked for about five times a second (30 fps clip)
MOTION_EVERY = 3            # action regions are looked for ten times a second
MOTION_SIDE = 160           # the small picture motion is measured on
CUTS_SIDE = 64              # the tiny picture shot changes are measured on
HOLD = 0.45                 # seconds a track may be missed and still be the same subject
MIN_TRACK = 0.55            # seconds a subject must be visible before it can be marked
MIN_CONF = 0.5              # a detection the model is not sure of is not marked, however big it is
MIN_EVENT = 0.7             # seconds a mark must last
MAX_EVENT = 7.0             # seconds one mark may last without a rest
COOLDOWN = 1.2              # seconds before the same subject can be marked again
BUDGET = 20.0               # seconds of analysis per clip; past this, the clip renders without the effect

# Words that suggest danger, a threat or a conflict. They are only a cue: red also needs the picture to agree.
DANGER = {
    "death": 1.0, "dead": 0.95, "died": 0.95, "dying": 1.0, "kill": 0.95, "killed": 0.95, "killing": 0.95,
    "danger": 0.9, "dangerous": 0.9, "warning": 0.85, "careful": 0.75, "watch out": 0.95, "behind you": 0.95,
    "trap": 0.8, "boss": 0.7, "low health": 0.85, "one shot": 0.8, "last alive": 0.9, "clutch": 0.6,
    "fight": 0.7, "fighting": 0.7, "attack": 0.7, "attacked": 0.75, "run": 0.65, "hurry": 0.6, "help": 0.5,
    "oh no": 0.75, "no no": 0.6, "what was that": 0.6, "get out": 0.7, "we're dead": 0.95, "im dead": 0.95,
}
# Words that make a moment worth looking at, without suggesting danger.
IMPORTANT = {
    "insane": 0.65, "crazy": 0.6, "unbelievable": 0.65, "impossible": 0.6, "record": 0.55, "win": 0.5,
    "won": 0.55, "clutch": 0.65, "look at this": 0.6, "wow": 0.5, "no way": 0.55, "what": 0.25,
    "best": 0.4, "first": 0.35, "last": 0.35, "finally": 0.45,
}


def _cv2():
    try:
        import cv2
        return cv2
    except Exception:  # noqa: BLE001 - no OpenCV: the clip is made exactly as before
        return None


def _bgr(rgb: str) -> str:
    """An ASS colour from an RGB hex string (ASS is &HBBGGRR&)."""
    rgb = str(rgb or "FFFFFF").lstrip("#")[-6:].upper()
    return rgb[4:6] + rgb[2:4] + rgb[0:2]


GREEN = _bgr("4ADE80")
RED = _bgr("FF5A5A")


def _even(v):
    return max(2, int(round(v / 2)) * 2)


def _ts(t: float) -> str:
    t = max(0.0, float(t))
    h, rest = divmod(t, 3600)
    m, s = divmod(rest, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def _text(words) -> list[tuple[float, float, str]]:
    out = []
    for w in words or []:
        try:
            out.append((float(w.get("s", 0)), float(w.get("e", w.get("s", 0))), str(w.get("w", "")).lower()))
        except (TypeError, ValueError):
            continue
    return out


def _cue(words, table) -> float:
    """The strongest cue in a run of words. A key with a space is a phrase ("watch out"), so the words are joined;
    a single word must stand on its own, so "win" is not found inside "window"."""
    if not words:
        return 0.0
    line = " " + " ".join(w for _a, _b, w in words).replace("-", " ") + " "
    best = 0.0
    for k, v in table.items():
        needle = " " + k.replace("-", " ") + " "
        if needle in line:
            best = max(best, v)
    return best


def _context(words, t: float) -> tuple[float, float, float]:
    """(danger, important, speech) around t: the last 1.6 seconds, and a third of a second ahead so a mark is already
    there when the word lands rather than chasing it."""
    near = [(a, b, w) for a, b, w in words if a - 0.35 <= t <= b + 1.6]
    return _cue(near, DANGER), _cue(near, IMPORTANT), min(1.0, len(near) / 5.0)


class _Face:
    """A face finder with the detector's own confidence, so a shaky detection is not marked like a sure one."""

    def __init__(self, aw: int, ah: int):
        import cv2
        from .facecam import YUNET
        self.cv2 = cv2
        self.det = cv2.FaceDetectorYN.create(str(YUNET), "", (aw, ah), 0.6, 0.3, 50)

    def __call__(self, img):
        _n, faces = self.det.detect(img)
        out = []
        for f in faces if faces is not None else []:
            x, y, w, h = (float(f[0]), float(f[1]), float(f[2]), float(f[3]))
            score = float(f[14]) if len(f) > 14 else 0.8
            out.append((x, y, w, h, max(0.0, min(1.0, score))))
        return out


def _motion_boxes(cv2, gray, prev):
    """Compact regions that changed a lot: the picture's own action cue. At most two, so it never becomes confetti."""
    if prev is None:
        return []
    diff = cv2.absdiff(gray, prev)
    _n, th = cv2.threshold(diff, 26, 255, cv2.THRESH_BINARY)
    th = cv2.dilate(th, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)), iterations=2)
    found = cv2.findContours(th, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    contours = found[0] if len(found) == 2 else found[1]
    ah, aw = gray.shape[:2]
    out = []
    for c in contours:
        x, y, w, h = cv2.boundingRect(c)
        share = (w * h) / float(aw * ah)
        if not 0.012 <= share <= 0.30 or not 0.3 <= w / max(1.0, h) <= 3.2:
            continue
        out.append((x, y, w, h, share))
    out.sort(key=lambda b: -b[4])
    return out[:2]


def _iou(a, b) -> float:
    ax, ay, aw, ah = a[:4]
    bx, by, bw, bh = b[:4]
    x0, y0 = max(ax, bx), max(ay, by)
    x1, y1 = min(ax + aw, bx + bw), min(ay + ah, by + bh)
    if x1 <= x0 or y1 <= y0:
        return 0.0
    inter = (x1 - x0) * (y1 - y0)
    return inter / max(1e-6, aw * ah + bw * bh - inter)


def _track(samples, hold: float, min_samples: int = 3):
    """Group detections over time into stable subjects. samples: [(t, [box...])] in source pixels.

    A subject keeps its box across a short miss (a hand, a turn, an occlusion), and its position is smoothed so the
    outline does not twitch. A new box far from every track starts a new subject, which is what stops target swapping.
    """
    tracks = []
    for t, boxes in samples:
        used = set()
        for x, y, w, h, conf in sorted(boxes, key=lambda b: -b[2] * b[3]):
            best = None
            for k, tr in enumerate(tracks):
                if k in used or t - tr["last"] > hold:
                    continue
                px, py = tr["cx"], tr["cy"]
                d = math.hypot((x + w / 2) - px, (y + h / 2) - py)
                if d > max(18.0, tr["w"] * 1.25):
                    continue
                i = _iou((x, y, w, h), (tr["x"], tr["y"], tr["w"], tr["h"]))
                score = i + max(0.0, 1.0 - d / max(1.0, tr["w"] * 2.0))
                if best is None or score > best[0]:
                    best = (score, k)
            if best is None:
                tracks.append({"x": x, "y": y, "w": w, "h": h, "cx": x + w / 2, "cy": y + h / 2,
                               "last": t, "first": t, "samples": [], "conf": conf})
                k = len(tracks) - 1
            else:
                k = best[1]
            used.add(k)
            tr = tracks[k]
            # smoothed position and size; the raw box is what gets drawn, but from the smoothed track
            a = 0.55
            tr["cx"] += a * ((x + w / 2) - tr["cx"])
            tr["cy"] += a * ((y + h / 2) - tr["cy"])
            tr["w"] += a * (w - tr["w"])
            tr["h"] += a * (h - tr["h"])
            tr["x"], tr["y"] = tr["cx"] - tr["w"] / 2, tr["cy"] - tr["h"] / 2
            tr["last"] = t
            tr["conf"] = max(tr["conf"], conf)
            tr["samples"].append((t, tr["x"], tr["y"], tr["w"], tr["h"], conf))
    out = []
    for tr in tracks:
        if len(tr["samples"]) >= min_samples and tr["last"] - tr["first"] >= MIN_TRACK * 0.6:
            out.append(tr)
    return out


def _map_cover(box, sw, sh, dw, dh, ox, oy):
    """A box on a picture scaled to cover dw x dh (centred), then put at ox, oy: the same crop ffmpeg makes."""
    x, y, w, h = box[:4]
    s = max(dw / max(1.0, sw), dh / max(1.0, sh))
    return (ox + x * s - (sw * s - dw) / 2.0, oy + y * s - (sh * s - dh) / 2.0, w * s, h * s)


def _map_podcast(box, t, p):
    if not p or not p.get("segments"):
        return None
    frame = t * p["fps"]
    seg = next((s for s in p["segments"] if s["a"] <= frame < s["b"]), p["segments"][-1])
    x, y, w, h = box[:4]
    cx, cy = x + w / 2, y + h / 2
    boxes = seg.get("boxes") or []
    if seg.get("mode") == "full" and boxes:
        b = boxes[0]
        return ((x - b["x"]) * W / max(1, b["w"]), (y - b["y"]) * H / max(1, b["h"]),
                w * W / max(1, b["w"]), h * H / max(1, b["h"]))
    if seg.get("mode") == "split" and len(boxes) >= 2:
        for i, b in enumerate(boxes[:2]):
            if b["x"] <= cx <= b["x"] + b["w"] and b["y"] <= cy <= b["y"] + b["h"]:
                return ((x - b["x"]) * W / max(1, b["w"]), (y - b["y"]) * (H / 2) / max(1, b["h"]) + i * H / 2,
                        w * W / max(1, b["w"]), h * (H / 2) / max(1, b["h"]))
        return None
    fg = min(H, _even(W * p["h"] / max(1, p["w"])))
    return (box[0] * W / max(1, p["w"]), box[1] * fg / max(1, p["h"]) + (H - fg) / 2,
            box[2] * W / max(1, p["w"]), box[3] * fg / max(1, p["h"]))


def _map_box(box, t, geom):
    """Where a source box sits in the finished 1080x1920 picture, or None when the layout does not show it."""
    sw, sh = geom.get("src_w") or geom.get("w") or 1, geom.get("src_h") or geom.get("h") or 1
    layout = geom.get("layout", "blur")
    fg = geom.get("fg_h") or H
    p = geom.get("podcast")
    if p:
        out = _map_podcast(box, t, p)
    elif geom.get("stack"):
        cam = geom.get("cam") or {}
        gy, gh = (cam.get("bh", 0), H - cam.get("bh", 0)) if cam.get("by") == 0 else (0, cam.get("by", H))
        out = _map_cover(box, sw, sh, W, gh, 0, gy)
    elif layout in ("crop", "left", "right"):
        if layout == "left":                    # the left edge of the picture, not its middle
            s = max(W / max(1.0, sw), H / max(1.0, sh))
            out = (box[0] * s, _map_cover(box, sw, sh, W, H, 0, 0)[1], box[2] * s, box[3] * s)
        elif layout == "right":
            s = max(W / max(1.0, sw), H / max(1.0, sh))
            out = (box[0] * s - (sw * s - W), _map_cover(box, sw, sh, W, H, 0, 0)[1], box[2] * s, box[3] * s)
        else:
            out = _map_cover(box, sw, sh, W, H, 0, 0)
    elif layout == "fit":
        out = (box[0] * W / max(1.0, sw), box[1] * fg / max(1.0, sh) + (H - fg) / 2,
               box[2] * W / max(1.0, sw), box[3] * fg / max(1.0, sh))
    elif layout == "split":
        half = sw / 2.0
        x, y, w, h = box[:4]
        top = (x + w / 2) < half
        lx = x if top else x - half
        out = _map_cover((lx, y, w, h), half, sh, W, H / 2, 0, 0)
        out = (out[0], out[1] + (0 if top else H / 2), out[2], out[3])
    else:                                   # blur, zoom, gameplay (game fills the frame)
        out = _map_cover(box, sw, sh, W, fg, 0, (H - fg) / 2)
    x, y, w, h = out
    if x + w < 0 or y + h < 0 or x > W or y > H or w < 4 or h < 4:
        return None
    # never put a mark where it would cover the words, the heading, the logo or the streamer's cam
    for ax, ay, aw, ah in geom.get("avoid") or []:
        ix0, iy0 = max(x, ax), max(y, ay)
        ix1, iy1 = min(x + w, ax + aw), min(y + h, ay + ah)
        if ix1 > ix0 and iy1 > iy0 and (ix1 - ix0) * (iy1 - iy0) > 0.22 * w * h:
            return None
    return (x, y, w, h)


def _score(track, sample, t, words, cuts, motion):
    _tt, x, y, w, h, conf = sample
    sw = track.get("sw") or 1.0
    size = min(1.0, (w * h) / (sw * sw) / 0.055)
    cxn, cyn = x + w / 2, y + h / 2
    centre = 1.0 - min(1.0, math.hypot(cxn - track.get("cw", 0), cyn - track.get("ch", 0)) / max(1.0, track.get("cd", 1)))
    persistence = min(1.0, (t - track["first"]) / 2.5)
    danger, important, speech = _context(words, t)
    cut = 1.0 if any(abs(c - t) < 0.9 for c in cuts) else 0.0
    action = min(1.0, motion / 3.0)
    score = (0.30 * size + 0.18 * persistence + 0.14 * (0.55 * centre + 0.45 * min(1.0, size + 0.2))
             + 0.14 * min(1.0, danger * 0.7 + important * 0.7 + speech * 0.25)
             + 0.10 * action + 0.07 * cut + 0.07 * conf)
    return score, danger


def _events(tracks, words, cuts, motion_at, a, geom, duration):
    """Turn scored samples into a short list of marks, one green and one red at a time."""
    sens = a["sensitivity"] / 100.0
    enter = 0.74 - 0.18 * sens
    exit_ = enter - 0.10
    red_at = 0.66 - 0.07 * sens
    candidates = []
    for tr in tracks:
        live = []
        for sample in tr["samples"]:
            t = sample[0]
            if t < 0 or t > duration or sample[5] < MIN_CONF or t - tr["first"] < MIN_TRACK:
                continue                     # too unsure, or too new: a subject has to be on screen a moment first
            dest = _map_box(sample[1:5], t, geom)
            if not dest:
                continue
            score, danger = _score(tr, sample, t, words, cuts, motion_at(t))
            colour = None
            if a["red"] and danger >= red_at and score >= enter + 0.01:
                colour = "red"
            elif a["green"] and score >= enter:
                colour = "green"
            if colour:
                live.append({"t": t, "box": dest, "score": score, "danger": danger, "colour": colour})
        if not live:
            continue
        # hysteresis: once on, a mark stays through a brief dip; once off, it needs a real rise to come back
        runs, cur = [], None
        for p in live:
            if cur and p["colour"] == cur["colour"] and p["t"] - cur["last"] <= 0.55 and p["score"] >= exit_:
                cur["parts"].append(p)
                cur["last"] = p["t"]
                cur["score"] = max(cur["score"], p["score"])
            else:
                if cur:
                    runs.append(cur)
                cur = {"track": tr, "colour": p["colour"], "first": p["t"], "last": p["t"],
                       "score": p["score"], "parts": [p]}
        if cur:
            runs.append(cur)
        for r in runs:
            if r["last"] - r["first"] >= MIN_EVENT * 0.8:
                candidates.append(r)
    # keep the strongest mark of each colour where marks overlap, and never two marks on one subject at once
    accepted = []
    for r in sorted(candidates, key=lambda x: -x["score"]):
        if any(x["track"] is r["track"] and x["first"] < r["last"] and r["first"] < x["last"] for x in accepted):
            continue
        if any(x["colour"] == r["colour"] and x["first"] < r["last"] and r["first"] < x["last"] for x in accepted):
            continue
        accepted.append(r)
    accepted.sort(key=lambda x: x["first"])
    # One subject keeps one colour while it is marked. A colour change needs a short rest first, or the same face
    # would flicker green-red-green around a single word.
    rested = []
    for r in accepted:
        same = [x for x in rested if x["track"] is r["track"]]
        if same:
            last = max(same, key=lambda x: x["last"])
            if last["colour"] != r["colour"] and r["first"] < last["last"] + COOLDOWN:
                if last["colour"] == "green" and r["colour"] == "red":
                    # danger takes over at once: cut the green short, and drop it if too little of it is left
                    keep = [p for p in last["parts"] if p["t"] < r["first"] - 0.02]
                    if len(keep) < 2 or keep[-1]["t"] - keep[0]["t"] < MIN_EVENT:
                        rested.remove(last)
                    else:
                        last["parts"], last["last"] = keep, keep[-1]["t"]
                else:                    # cooling from red back to green waits for a rest
                    keep = [p for p in r["parts"] if p["t"] >= last["last"] + COOLDOWN]
                    if len(keep) < 2 or keep[-1]["t"] - keep[0]["t"] < MIN_EVENT:
                        continue
                    r = {**r, "parts": keep, "first": keep[0]["t"], "last": keep[-1]["t"]}
        rested.append(r)
    out = []
    for r in rested:
        parts = r["parts"]
        # split a very long mark into rests, and never let the same subject blink back immediately
        while parts:
            first = parts[0]["t"]
            stop = first + MAX_EVENT
            chunk = [p for p in parts if p["t"] <= stop]
            if len(chunk) < 2 or chunk[-1]["t"] - chunk[0]["t"] < MIN_EVENT:
                break
            samples = [(p["t"], *p["box"]) for p in chunk]
            out.append({"from": first, "to": chunk[-1]["t"], "colour": r["colour"], "score": round(r["score"], 3),
                        "track": id(r["track"]), "samples": samples, "arrow": bool(a["arrows"]),
                        "spotlight": bool(a["spotlight"])})
            rest = [p for p in parts if p["t"] > stop + COOLDOWN]
            parts = rest
            if parts and parts[0]["t"] - chunk[-1]["t"] < COOLDOWN:
                parts = parts[1:]
    return out


def _round_path(x, y, w, h, r):
    r = max(0, min(r, w / 2, h / 2))
    if r < 0.5:
        return f"m {x:.1f} {y:.1f} l {x + w:.1f} {y:.1f} {x + w:.1f} {y + h:.1f} {x:.1f} {y + h:.1f}"
    return (f"m {x + r:.1f} {y:.1f} l {x + w - r:.1f} {y:.1f} "
            f"b {x + w:.1f} {y:.1f} {x + w:.1f} {y:.1f} {x + w:.1f} {y + r:.1f} "
            f"l {x + w:.1f} {y + h - r:.1f} b {x + w:.1f} {y + h:.1f} {x + w:.1f} {y + h:.1f} {x + w - r:.1f} {y + h:.1f} "
            f"l {x + r:.1f} {y + h:.1f} b {x:.1f} {y + h:.1f} {x:.1f} {y + h:.1f} {x:.1f} {y + h - r:.1f} "
            f"l {x:.1f} {y + r:.1f} b {x:.1f} {y:.1f} {x:.1f} {y:.1f} {x + r:.1f} {y:.1f}")


def _ass(head: str, look) -> str:
    glow = int(look.get("glow", 55))
    border = max(2, round(2 + glow / 18))
    blur = max(0, round(4 + glow / 4))
    return f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Attn,DejaVu Sans,40,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
{head}"""


def _event_lines(ev, look):
    """The crisp outline, soft glow, and optional arrow/spotlight for one mark."""
    col = GREEN if ev["colour"] == "green" else RED
    glow = int(look.get("glow", 55))
    border = max(3, round(3 + glow / 12))          # a line you can see at a glance, without boxing the picture in
    blur = max(0, round(4 + glow / 4))
    arrows = bool(look.get("arrows", ev.get("arrow")))
    spotlight = bool(look.get("spotlight", ev.get("spotlight")))
    parts = ev["samples"]
    lines = []
    for i in range(len(parts) - 1):
        t0, x0, y0, w0, h0 = parts[i]
        t1, x1, y1, w1, h1 = parts[i + 1]
        if t1 - t0 < 0.03:
            continue
        w, h = (w0 + w1) / 2, (h0 + h1) / 2
        pad = max(8.0, min(w, h) * 0.10)
        x, y = x0 - pad, y0 - pad
        gw, gh = w + 2 * pad, h + 2 * pad
        path = _round_path(0, 0, gw, gh, max(8.0, min(gw, gh) * 0.16))
        fade = "\\fad(140,160)" if i == 0 or i == len(parts) - 2 else ""
        ms = max(1, round((t1 - t0) * 1000))
        move = f"\\move({x:.1f},{y:.1f},{x1 - pad:.1f},{y1 - pad:.1f},0,{ms})"
        # The shape is only an outline: its inside is made fully transparent, so the face or the action stays visible
        # and the mark never looks like a coloured sticker over the video.
        if glow > 0:
            lines.append(f"Dialogue: 1,{_ts(t0)},{_ts(t1)},Attn,,0,0,0,,{{\\an7\\p1\\bord{max(8, blur)}\\blur{blur}"
                         f"\\1a&HFF&\\3c&H{col}&\\3a&H{max(30, 120 - glow // 2):02X}&{fade}{move}}}{path}{{\\p0}}")
        lines.append(f"Dialogue: 2,{_ts(t0)},{_ts(t1)},Attn,,0,0,0,,{{\\an7\\p1\\bord{border}\\shad0"
                     f"\\1a&HFF&\\3c&H{col}&\\3a&H00&{fade}{move}}}{path}{{\\p0}}")
        if arrows and i in (0, max(0, len(parts) - 2)):
            ax, ay = x + gw / 2, y - 34
            arrow = f"m {ax:.1f} {ay - 24:.1f} l {ax - 16:.1f} {ay:.1f} l {ax + 16:.1f} {ay:.1f}"
            lines.append(f"Dialogue: 3,{_ts(t0)},{_ts(t1)},Attn,,0,0,0,,{{\\an7\\p1\\bord1\\1c&H{col}&\\1a&H08&"
                         f"\\fad(120,160)\\move({ax:.1f},{ay - 28:.1f},{ax:.1f},{ay - 12:.1f},0,{max(1, round((t1 - t0) * 500))})}}"
                         f"{arrow}{{\\p0}}")
        if spotlight:
            sx0, sy0, sx1, sy1 = x - 24, y - 24, x + gw + 24, y + gh + 24
            for rx, ry, rw, rh in ((0, 0, W, sy0), (0, sy1, W, H - sy1), (0, sy0, sx0, sy1 - sy0), (sx1, sy0, W - sx1, sy1 - sy0)):
                if rw > 1 and rh > 1:
                    lines.append(f"Dialogue: 0,{_ts(t0)},{_ts(t1)},Attn,,0,0,0,,{{\\an7\\p1\\bord0\\blur24\\1c&H000000&"
                                 f"\\1a&H68&{move}}}{_round_path(rx - x, ry - y, rw, rh, 0)}{{\\p0}}")
    return lines


def analyse(src, start, end, src_w, src_h, prefilter="", look=None, words=None, geom=None) -> dict | None:
    """The attention plan for a clip, or None when the effect is off or cannot be made. Never raises."""
    a = templates.clean_attention((look or {}).get("attention"))
    if not a["on"]:
        return None
    cv2 = _cv2()
    if not cv2:
        return None
    try:
        from .facecam import YUNET
        if not YUNET.is_file():
            return None
        return _analyse(cv2, src, start, end, src_w, src_h, prefilter, a, words or [], geom or {})
    except Exception:  # noqa: BLE001 - an optional effect must never stop the clip
        traceback.print_exc()
        return None


def _scan(cv2, src, start, end, prefilter, aw, ah, fps, src_w, src_h, find):
    """Read the clip small, as the render will see it, and collect what the decision engine needs.

    faces about five times a second (and on a shot change), action regions ten times a second, and a measure of how
    much each frame differs from the one before, which gives both the shot cuts and the action score.
    """
    diffs, face_samples, motion_samples = [], [], []
    prev_tiny = prev_gray = None
    n = 0
    started = time.monotonic()
    frames = split._read(src, start, end - start, prefilter, aw, ah, fps, [])
    try:
        for img in frames:
            if time.monotonic() - started > BUDGET:
                break
            t = n / fps
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            tiny = cv2.resize(gray, (CUTS_SIDE, max(2, CUTS_SIDE * ah // max(1, aw))), interpolation=cv2.INTER_AREA)
            d = 0.0 if prev_tiny is None else float(cv2.absdiff(tiny, prev_tiny).mean())
            diffs.append(d)
            if n % FACE_EVERY == 0 or d > 14:                     # a shot change is a new subject
                got = [(x * src_w / aw, y * src_h / ah, bw * src_w / aw, bh * src_h / ah, sc)
                       for x, y, bw, bh, sc in find(img) if bw >= aw * 0.045 and bh >= ah * 0.045]
                face_samples.append((t, got))
            if n % MOTION_EVERY == 0:
                small = cv2.resize(gray, (MOTION_SIDE, max(2, MOTION_SIDE * ah // max(1, aw))), interpolation=cv2.INTER_AREA)
                got = [(x * src_w / small.shape[1], y * src_h / small.shape[0], bw * src_w / small.shape[1],
                        bh * src_h / small.shape[0], 0.65) for x, y, bw, bh, _s in _motion_boxes(cv2, small, prev_gray)]
                motion_samples.append((t, got))
                prev_gray = small
            prev_tiny = tiny
            n += 1
    finally:
        close = getattr(frames, "close", None)
        if close:                       # stops the frame reader now, not whenever the garbage collector gets to it
            close()
    return diffs, face_samples, motion_samples


def _analyse(cv2, src, start, end, src_w, src_h, prefilter, a, words, geom) -> dict | None:
    fps = config.OUT_FPS
    duration = max(0.1, float(end) - float(start))
    aw = min(480, _even(src_w))
    ah = _even(round(aw * src_h / max(1, src_w)))
    words = _text(words)
    diffs, face_samples, motion_samples = _scan(cv2, src, start, end, prefilter, aw, ah, fps, src_w, src_h, _Face(aw, ah))
    if not diffs:
        return None
    cuts = [i / fps for i in split.cuts(diffs)]
    # motion at a time, for the action part of the score
    motion = {i: v for i, v in enumerate(diffs)}
    def motion_at(t):
        i = int(round(t * fps))
        return motion.get(max(0, min(len(diffs) - 1, i)), 0.0)

    tracks = _track(face_samples, HOLD, 3)
    for tr in tracks:
        tr["kind"] = "face"
        tr.update(sw=max(1.0, src_w), cw=src_w / 2, ch=src_h / 2,
                  cd=max(1.0, math.hypot(src_w / 2, src_h / 2)))
    # Action regions are a fallback, never confetti on top of a face: only used when no face track is worth marking.
    if not tracks:
        tracks = _track(motion_samples, 0.3, 3)
        for tr in tracks:
            tr["kind"] = "action"
            tr.update(sw=max(1.0, src_w), cw=src_w / 2, ch=src_h / 2,
                      cd=max(1.0, math.hypot(src_w / 2, src_h / 2)))
    if not tracks:
        return None
    events = _events(tracks, words, cuts, motion_at, a, {**geom, "src_w": src_w, "src_h": src_h}, duration)
    if not events:
        return None
    return {"version": 1, "fps": fps, "duration": duration, "settings": a,
            "tracks": [{"id": i, "kind": t.get("kind"), "samples": t["samples"]} for i, t in enumerate(tracks)],
            "events": events, "cuts": [round(c, 2) for c in cuts[:200]]}


def ass(plan: dict, look) -> str:
    """The ASS text for a plan, or "" when there is nothing to draw."""
    if not plan or not plan.get("events"):
        return ""
    head = []
    for ev in plan["events"]:
        head += _event_lines(ev, templates.clean_attention((look or {}).get("attention")))
    if not head:
        return ""
    return _ass("\n".join(head) + "\n", templates.clean_attention((look or {}).get("attention")))


def make(src, start, end, src_w, src_h, prefilter="", look=None, words=None, geom=None):
    """(plan, ASS text) for a clip, or (None, "") when the effect is off or fails."""
    try:
        plan = analyse(src, start, end, src_w, src_h, prefilter, look, words, geom)
        text = ass(plan, look) if plan else ""
        return plan, text
    except Exception:  # noqa: BLE001 - never raise into the render
        traceback.print_exc()
        return None, ""
