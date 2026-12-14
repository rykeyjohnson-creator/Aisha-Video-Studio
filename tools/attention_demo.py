"""Make the Smart Attention demo clip and screenshots in docs/attention/.

This is a development tool, not part of Aisha Studio. It draws a simple vertical two-person scene, feeds the drawn
faces to the same tracker and decision engine the studio uses, and renders the clip through the real renderer, so
the pictures show what the effect layer actually draws. It is a demonstration of the drawing and timing, not of face
detection: the boxes come from the scene that was drawn, because the machine used to make these pictures has no
OpenCV. On a machine with OpenCV, studio/attention.py finds the faces itself.

    python tools/attention_demo.py
"""
from __future__ import annotations

import math
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from studio import attention, render, templates   # noqa: E402

OUT = ROOT / "docs" / "attention"
W, H, FPS, SECS = 1080, 1920, 30, 6

# Two people on a vertical frame, like a podcast or a two-person stream. The right one is a little larger, so the
# decision engine has a clear first choice when both could be marked.
HEADS = {"left": (290, 700, 230), "right": (800, 660, 260)}   # centre x, centre y, radius


def head(size: int, tone: tuple[int, int, int]) -> np.ndarray:
    """A simple face, drawn once: a head, two eyes and a mouth."""
    s = size * 2
    yy, xx = np.mgrid[0:s, 0:s]
    rr = np.hypot(xx - size, yy - size)
    img = np.zeros((s, s, 3), np.uint8)
    inside = rr <= size * 0.94
    img[inside] = tone
    shade = np.clip(1.0 - (yy / s - 0.25) * 0.7, 0.55, 1.0)[..., None]
    img = (img * shade).astype(np.uint8)
    for ex in (-0.32, 0.32):
        e = np.hypot(xx - size * (1 + ex), yy - size * 0.86)
        img[e <= size * 0.11] = (28, 24, 22)
        g = np.hypot(xx - size * (1 + ex), yy - size * 0.86)
        img[g <= size * 0.036] = (240, 240, 235)
    m = np.hypot((xx - size) / 0.42, (yy - size * 1.32) / 0.18)
    img[(m <= size) & (yy > size * 1.2)] = (40, 30, 32)
    edge = (rr > size * 0.90) & (rr <= size * 0.94)
    img[edge] = (tone[0] * 0.55, tone[1] * 0.55, tone[2] * 0.55)
    return img


def scene_png(path: Path):
    """One still background: a soft studio gradient with a light on each person."""
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    base = np.zeros((H, W, 3), np.float32)
    base[..., 0] = 38 + 26 * (yy / H)
    base[..., 1] = 30 + 20 * (yy / H)
    base[..., 2] = 46 + 30 * (yy / H)
    for cx, cy, r in HEADS.values():
        d = np.hypot(xx - cx, yy - cy) / (r * 2.6)
        glow = np.clip(1.4 - d, 0, 1)[..., None] ** 2
        base += glow * np.array([46, 40, 30], np.float32)
    np.clip(base, 0, 255, out=base)
    (OUT / "scene.ppm").write_bytes(b"P6\n%d %d\n255\n" % (W, H) + base.astype(np.uint8).tobytes())


def make_source(path: Path):
    scene_png(path)
    bg = np.frombuffer((OUT / "scene.ppm").read_bytes()[len(b"P6\n1080 1920\n255\n"):], np.uint8).reshape(H, W, 3).copy()
    (OUT / "scene.ppm").unlink()
    pictures = {k: head(r, tone) for k, ((_x, _y, r), tone) in zip(
        HEADS, zip(HEADS.values(), [(214, 168, 132), (168, 132, 214)]))}
    masks = {k: art.any(axis=2) for k, art in pictures.items()}      # the head, not the black around it
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS),
           "-i", "pipe:0", "-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo", "-shortest",
           "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k", str(path)]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    boxes = {"left": [], "right": []}
    for i in range(SECS * FPS):
        t = i / FPS
        frame = bg.copy()
        for (name, (cx, cy, r)) in HEADS.items():
            bob = 10 * math.sin(t * 2.0 + (0 if name == "left" else 1.4))
            sway = 8 * math.sin(t * 1.3 + (0 if name == "left" else 2.1))
            art = pictures[name]
            a = art.shape[0]
            x0, y0 = int(cx + sway - a / 2), int(cy + bob - a / 2)
            x1, y1 = min(W, x0 + a), min(H, y0 + a)
            sx, sy = max(0, -x0), max(0, -y0)
            if x1 > 0 and y1 > 0:
                on = frame[max(0, y0):y1, max(0, x0):x1]
                cut = art[sy:sy + (y1 - max(0, y0)), sx:sx + (x1 - max(0, x0))]
                keep = masks[name][sy:sy + (y1 - max(0, y0)), sx:sx + (x1 - max(0, x0))]
                on[keep] = cut[keep]
        p.stdin.write(frame.tobytes())
        if i % 3 == 0:                                     # five looks a second, as the studio's scanner does
            for (name, (cx, cy, r)) in HEADS.items():
                box = r * 2 * 0.94
                boxes[name].append((t, [(cx - box / 2, cy - box / 2, box, box, 0.94)]))
    p.stdin.close()
    p.wait()
    return boxes


def plan_for(boxes) -> dict:
    tracks = []
    for name, samples in boxes.items():
        for tr in attention._track(samples, attention.HOLD, 3):
            tr["kind"] = "face"
            tr.update(sw=W, cw=W / 2, ch=H / 2, cd=math.hypot(W / 2, H / 2), name=name)
            tracks.append(tr)
    said = attention._text([{"w": "watch", "s": 2.9, "e": 3.15}, {"w": "out", "s": 3.15, "e": 3.4},
                            {"w": "behind", "s": 3.4, "e": 3.6}, {"w": "you", "s": 3.6, "e": 3.85},
                            {"w": "insane", "s": 0.9, "e": 1.2}, {"w": "clutch", "s": 1.2, "e": 1.5}])
    geom = {"layout": "crop", "fg_h": H, "src_w": W, "src_h": H, "avoid": [(0, 1260, W, 260)]}
    a = templates.clean_attention({"on": True, "glow": 30, "sensitivity": 55})
    motion = {0.6: 1.2, 3.0: 4.0}
    events = attention._events(tracks, said, [], lambda t: motion.get(round(t, 1), 0.8), a, geom, SECS)
    return {"version": 1, "fps": FPS, "duration": SECS, "settings": a,
            "tracks": [{"id": i, "kind": tr.get("kind"), "samples": tr["samples"]} for i, tr in enumerate(tracks)],
            "events": events}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="attn-demo-") as tmp:
        tmp = Path(tmp)
        source = tmp / "source.mp4"
        boxes = make_source(source)
        plan = plan_for(boxes)
        print("events:", [(e["colour"], round(e["from"], 2), round(e["to"], 2), e["score"]) for e in plan["events"]])
        if not plan["events"]:
            raise SystemExit("nothing was marked: the demo needs a subject that scores above the threshold")

        look_off = templates.clean_look({"layout": "crop", "attention": {"on": False}})
        look_on = templates.clean_look({"attention": {**plan["settings"], "glow": 30}})
        clip = {"start": 0.0, "end": SECS, "look": look_off, "captions": False, "hook": ""}
        render.render_clip(source, tmp, "before", dict(clip), [], W, H)

        made = attention.ass(plan, look_on)
        real = attention.make
        attention.make = lambda *a, **k: (plan, made)     # the boxes are known: skip detection, keep the drawing
        try:
            clip = {"start": 0.0, "end": SECS, "look": look_on, "captions": False, "hook": ""}
            got = render.render_clip(source, tmp, "after", dict(clip), [], W, H)
        finally:
            attention.make = real

        ffmpeg = ["ffmpeg", "-y", "-v", "error"]
        subprocess.run([*ffmpeg, "-i", str(tmp / "before.mp4"), "-c", "copy", str(OUT / "before.mp4")], check=True)
        subprocess.run([*ffmpeg, "-i", str(tmp / got["file"]), "-c", "copy", str(OUT / "after.mp4")], check=True)
        for name, at in (("green", 1.6), ("red", 4.4)):
            for src, out in ((tmp / "before.mp4", f"before-{name}.jpg"), (tmp / got["file"], f"{name}.jpg")):
                subprocess.run([*ffmpeg, "-ss", str(at), "-i", str(src), "-frames:v", "1", "-q:v", "2",
                                str(OUT / out)], check=True)
        print("wrote", sorted(p.name for p in OUT.iterdir()))


if __name__ == "__main__":
    main()
