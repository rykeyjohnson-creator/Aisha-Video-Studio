"""Smart Attention: what is marked, what is never marked, and that the effect can never break a clip.

The decisions are tested without a video: a subject is a run of boxes over time, so a face track can be written down
by hand and the engine asked what it would do. The drawing is tested by rendering a real clip with a plan written by
hand and looking at the pixels, which is the only way to know libass drew the layer where it was asked to.
"""
import math
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

os.environ["AISHA_DATA"] = tempfile.mkdtemp(prefix="pc-attn-")
os.environ["DATABASE_URL"] = ""
sys.path.insert(0, ".")

from studio import attention, auth, config, ctx, db, jobs, render, templates   # noqa: E402

fails = []


def check(name, ok, extra=""):
    print(("PASS " if ok else "FAIL ") + name + (f"  {extra}" if extra and not ok else ""))
    ok or fails.append(name)


def track(x, y, w, h, secs=6.0, hz=10.0, drift=20.0, conf=0.9):
    """A subject that stays where it is: what a tracked face looks like to the decision engine."""
    samples = [(i / hz, x + drift * math.sin(i / hz), y, w, h, conf) for i in range(int(secs * hz) + 1)]
    return {"kind": "face", "samples": samples, "first": 0.0, "last": samples[-1][0], "sw": 1920.0,
            "cw": x + w / 2, "ch": y + h / 2, "cd": 500.0}


def words(*pairs):
    return attention._text([{"w": w, "s": s, "e": e} for w, s, e in pairs])


GEOM = {"layout": "crop", "fg_h": 1920, "src_w": 1920, "src_h": 1080, "avoid": []}
ON = templates.clean_attention({"on": True})
FLAT = lambda t: 2.0        # noqa: E731 - a steady amount of action

# ---- the settings: off unless asked for, and old looks keep their old behaviour -------------------------------
d = templates.clean_look({})["attention"]
check("Smart Attention is off in a new look", d["on"] is False, str(d))
check("its switches have sensible defaults",
      (d["green"], d["red"], d["arrows"], d["spotlight"], d["glow"], d["sensitivity"]) ==
      (True, True, False, False, 55, 50), str(d))
check("a look made before templates draws exactly as it did", templates.legacy()["attention"]["on"] is False)
check("a look with no attention at all still has the safe defaults", templates.clean_look({"cap": {}})["attention"] == d)
check("made-up switches are dropped", "bogus" not in templates.clean_attention({"on": True, "bogus": 1}))
check("glow is kept between 0 and 100", templates.clean_attention({"glow": 500})["glow"] == 100 and
      templates.clean_attention({"glow": -4})["glow"] == 0)
check("sensitivity is kept between 0 and 100", templates.clean_attention({"sensitivity": 1e9})["sensitivity"] == 100)
check("a broken value takes the default, not the render down", templates.clean_attention({"glow": "lots"})["glow"] == 55)
check("switches are true or false", templates.clean_attention({"on": 1, "red": 0})["on"] is True and
      templates.clean_attention({"red": 0})["red"] is False)
check("a fresh look carries the effect switched off", templates._look()["attention"] == d)

# ---- colours and the ASS layer ------------------------------------------------------------------------------
check("green is written in ASS order", attention.GREEN == "80DE4A", attention.GREEN)
check("red is written in ASS order", attention.RED == "5A5AFF", attention.RED)

plan = {"events": [{"from": 0.2, "to": 0.4, "colour": "green", "score": 0.8, "arrow": False, "spotlight": False,
                    "samples": [(0.2, 200, 300, 300, 300), (0.4, 210, 300, 300, 300)]}]}
text = attention.ass(plan, {"attention": ON})
check("a plan with nothing to mark draws nothing", attention.ass({"events": []}, {"attention": ON}) == "")
check("the layer has the clip's size", "PlayResX: 1080" in text and "PlayResY: 1920" in text)
check("a green mark is drawn in green", f"&H{attention.GREEN}&" in text)
check("the outline sits above the glow", "Dialogue: 2," in text and "Dialogue: 1," in text)
check("a mark fades in and out", "\\fad(" in text)
check("a mark moves with its subject", "\\move(" in text)
check("it is vector-drawn, not text", "\\p1" in text and "\\p0" in text)
check("nothing is drawn twice on one line", text.count("\\p1") == text.count("\\p0"))

hot = attention.ass(plan, {"attention": templates.clean_attention({"on": True, "arrows": True, "spotlight": True})})
check("arrows only when asked", hot.count("Dialogue: 3,") >= 1)
check("the spotlight only when asked", hot.count("Dialogue: 0,") >= 4 and
      "Dialogue: 0," not in text)
soft = attention.ass(plan, {"attention": templates.clean_attention({"on": True, "glow": 0})})
check("glow 0 keeps the outline and drops the halo", "\\blur" not in soft and soft.count("Dialogue:") < text.count("Dialogue:"))
red = attention.ass({"events": [{**plan["events"][0], "colour": "red"}]}, {"attention": ON})
check("a red mark is drawn in red", f"&H{attention.RED}&" in red and f"&H{attention.GREEN}&" not in red)

# ---- following a subject ------------------------------------------------------------------------------------
one = attention._track([(i / 10, [(100 + i, 100, 200, 200, 0.9)]) for i in range(20)], 0.45, 3)
check("a steady subject is one track", len(one) == 1, str(len(one)))
miss = [(i / 10, [(100 + i, 100, 200, 200, 0.9)]) for i in range(5)]
miss += [(i / 10, []) for i in range(5, 8)]                       # a hand or a turn: a third of a second missed
miss += [(i / 10, [(108 + i, 102, 200, 200, 0.9)]) for i in range(8, 16)]
kept = attention._track(miss, 0.45, 3)
check("a subject keeps its track through a short miss", len(kept) == 1, str(len(kept)))
check("a missed subject's outline is smoothed, not left behind", kept and abs(kept[0]["samples"][-1][1] - 123) < 6,
      str(kept and kept[0]["samples"][-1][1]))
far = attention._track([(i / 10, [(100, 100, 200, 200, 0.9)]) for i in range(5)]
                       + [(1.1 + i / 10, [(800, 700, 200, 200, 0.9)]) for i in range(5)], 0.45, 2)
check("a box that jumps across the frame is a new subject, not the old one moving", len(far) == 2, str(len(far)))
noise = attention._track([(0.0, [(100, 100, 200, 200, 0.9)])], 0.45, 3)
check("a single look is not a subject", noise == [])

# ---- what deserves a mark -----------------------------------------------------------------------------------
big, small = track(700, 200, 500, 500), track(40, 40, 110, 110)
check("a face that fills the frame scores higher than a speck in the corner",
      attention._score(big, big["samples"][30], 3.0, [], [], 2.0)[0] >
      attention._score(small, small["samples"][30], 3.0, [], [], 2.0)[0])
events = attention._events([big], [], [], FLAT, ON, GEOM, 6.0)
check("an important subject is marked green", [e["colour"] for e in events] == ["green"], str(events))
check("a mark lasts long enough to see", events and events[0]["to"] - events[0]["from"] >= attention.MIN_EVENT)
check("a mark never runs forever", all(e["to"] - e["from"] <= attention.MAX_EVENT + 0.5 for e in events))
check("nothing is marked when no colour is asked for",
      attention._events([big], [], [], FLAT, templates.clean_attention({"on": True, "green": False, "red": False}),
                        GEOM, 6.0) == [])
check("red is never drawn without a danger cue", all(e["colour"] != "red" for e in events))

danger = words(("watch", 1.5, 1.7), ("out", 1.7, 1.9))
reds = attention._events([big], danger, [], FLAT, ON, GEOM, 6.0)
check("a spoken danger phrase is marked red", any(e["colour"] == "red" for e in reds), str([e["colour"] for e in reds]))
check("red appears with the words, not long before them",
      any(e["colour"] == "red" and e["from"] > 1.0 for e in reds))
check("red is off when red is switched off",
      all(e["colour"] != "red" for e in attention._events([big], danger, [], FLAT,
                                                          templates.clean_attention({"on": True, "red": False}), GEOM, 6.0)))
corner = attention._events([small], danger, [], FLAT, ON, GEOM, 6.0)
check("a speck in the corner is not made the danger of the clip", all(e["colour"] != "red" for e in corner))
weak = attention._events([track(700, 200, 500, 500, conf=0.2)], danger, [], FLAT, ON, GEOM, 6.0)
check("a shaky detection is not marked on a couple of words", all(e["colour"] != "red" for e in weak), str(weak))

both = attention._events([big, small], [], [], FLAT, templates.clean_attention({"on": True, "sensitivity": 100}), GEOM, 6.0)
check("at most one green is marked at a time",
      all(sum(1 for x in both if x["colour"] == "green" and x["from"] < e["to"] and e["from"] < x["to"]) == 1 for e in both),
      str([(e["colour"], round(e["from"], 2), round(e["to"], 2)) for e in both]))
check("two marks of one colour never overlap",
      not any(a["colour"] == b["colour"] and a["from"] < b["to"] and b["from"] < a["to"]
              for a in both for b in both if a is not b))
check("a face does not flicker between colours", not any(
      a is not b and a["from"] < b["to"] and b["from"] < a["to"] and a["colour"] != b["colour"] for a in both for b in both))
check("its mark is removed when the subject leaves", all(e["to"] <= 6.2 for e in events))

# ---- where a subject ends up on screen ---------------------------------------------------------------------
mapped = attention._map_box((760, 300, 400, 400), 0.0, GEOM)
check("a subject in the middle lands in the middle",
      mapped and 0 <= mapped[0] and mapped[0] + mapped[2] <= config.OUT_W + 1 and 0 < mapped[1] < config.OUT_H, str(mapped))
check("the picture is 1080 wide", config.OUT_W == 1080)
band = attention._map_box((700, 760, 380, 380), 0.0, {**GEOM, "avoid": [(0, 1260, 1080, 240)]})
check("a mark is dropped rather than drawn over the captions", band is None, str(band))
off = attention._map_box((3000, 300, 400, 400), 0.0, GEOM)
check("a subject outside the crop is not drawn", off is None)
blurred = attention._map_box((760, 300, 400, 400), 0.0, {"layout": "blur", "fg_h": 1000, "src_w": 1920, "src_h": 1080})
check("a subject in the blurred layout stays inside its band",
      blurred and (config.OUT_H - 1000) / 2 - 2 <= blurred[1] and blurred[1] + blurred[3] <= (config.OUT_H + 1000) / 2 + 2,
      str(blurred))
split = attention._map_box((100, 300, 400, 400), 0.0, {"layout": "split", "fg_h": 1920, "src_w": 1920, "src_h": 1080})
check("each side of a split screen shows only its own half", split and split[1] + split[3] <= config.OUT_H / 2 + 2, str(split))

pod = {"fps": 30, "w": 1920, "h": 1080, "segments": [
    {"a": 0, "b": 30, "mode": "full", "boxes": [{"x": 400, "y": 100, "w": 800, "h": 800}]},
    {"a": 30, "b": 60, "mode": "split", "boxes": [{"x": 0, "y": 0, "w": 960, "h": 1080},
                                                  {"x": 960, "y": 0, "w": 960, "h": 1080}]}]}
full = attention._map_box((600, 200, 400, 400), 0.0, {**GEOM, "layout": "podcast", "podcast": pod})
check("a podcast close-up maps inside the frame", full and 0 <= full[0] and 0 <= full[1] and full[1] + full[3] <= config.OUT_H,
      str(full))
top = attention._map_box((300, 300, 200, 200), 1.2, {**GEOM, "layout": "podcast", "podcast": pod})
bottom = attention._map_box((1200, 300, 200, 200), 1.2, {**GEOM, "layout": "podcast", "podcast": pod})
check("each person in a podcast split is marked in their own half",
      top and bottom and top[1] + top[3] <= config.OUT_H / 2 and bottom[1] >= config.OUT_H / 2, str((top, bottom)))

# ---- it can never break a clip ------------------------------------------------------------------------------
check("off means nothing runs", attention.make(None, 0, 1, 1920, 1080, "", {"attention": {"on": False}}) == (None, ""))
plan, text = attention.make(None, 0, 1, 1920, 1080, "", {"attention": {"on": True}})
check("with no video decoder it draws nothing and says nothing", (plan, text) == (None, ""))
try:
    attention.make(None, 0, 1, 1920, 1080, "", {"attention": {"on": True}}, words=[{"bad": "word"}])
    check("bad transcript words are ignored, not raised", True)
except Exception as e:                                          # noqa: BLE001
    check("bad transcript words are ignored, not raised", False, repr(e))

# ---- one clip can say yes or no on its own ------------------------------------------------------------------
db.init()
owner, _ = auth._create("attention@example.com", "A", password_hash="x")
with ctx.as_user(owner.id):
    job = jobs.create({"type": "file", "path": "", "name": "v.mp4"}, {"template": "b-bounce"}, enqueue=False)
    job["clips"].append({"id": "clip01", "status": "done", "start": 0, "end": 10,
                         "look": job["options"]["look"], "template": job["options"]["template"]})
    jobs.request_render(job["id"], "clip01", {"attention": {"on": True}})
    clip = jobs._jobs[job["id"]]["clips"][0]
    check("a clip can be given attention of its own", clip["look"]["attention"]["on"] is True and clip["attention_override"])
    jobs.request_render(job["id"], "clip01", {"attention": None})
    clip = jobs._jobs[job["id"]]["clips"][0]
    check("a clip can go back to its style's attention", clip["look"]["attention"]["on"] is False and not clip["attention_override"])
    jobs.request_render(job["id"], "clip01", {"attention": {"on": True, "glow": 900}})
    clip = jobs._jobs[job["id"]]["clips"][0]
    check("a clip's own attention is tidied like a style's", clip["look"]["attention"]["glow"] == 100)
    jobs.request_render(job["id"], "clip01", {"template": "b-hype"})
    clip = jobs._jobs[job["id"]]["clips"][0]
    check("making it again in another style drops the clip's own attention",
          not clip.get("attention_override") and clip["look"]["attention"]["on"] is False)

# ---- drawn where it was asked, in a real render -------------------------------------------------------------
ffmpeg = shutil.which("ffmpeg")
if not ffmpeg:
    check("ffmpeg is here for the render test", False)
else:
    with tempfile.TemporaryDirectory(prefix="pc-attn-render-") as data:
        root = Path(data)
        work, out_dir = root / "w", root / "out"
        (work / "plain").mkdir(parents=True)
        (work / "attn").mkdir(parents=True)
        out_dir.mkdir()
        source = root / "grey.mp4"
        subprocess.run([ffmpeg, "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=0x404040:s=320x568:r=15:d=2",
                        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=2",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(source)],
                       check=True)
        config.FONTS_DIR.mkdir(parents=True, exist_ok=True)
        empty = ("[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\n\n[V4+ Styles]\nFormat: Name, "
                 "Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
                 "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
                 "MarginL, MarginR, MarginV, Encoding\nStyle: Default,Arial,48,&H00FFFFFF,&H000000FF,&H00000000,"
                 "&H00000000,0,0,0,0,100,100,0,0,1,2,0,2,20,20,30,1\n\n[Events]\nFormat: Layer, Start, End, Style, "
                 "Name, MarginL, MarginR, MarginV, Effect, Text\n")
        mark = {"events": [{"from": 0.1, "to": 1.9, "colour": "green", "score": 0.9, "arrow": False, "spotlight": False,
                            "samples": [(0.1, 260, 500, 560, 900), (1.0, 260, 500, 560, 900),
                                        (1.9, 260, 500, 560, 900)]}]}
        layer = attention.ass(mark, {"attention": templates.clean_attention({"on": True, "glow": 0})})
        got = render._render_in(work / "plain", source, out_dir, "plain", 0.0, 1.5, "crop", config.OUT_H, empty,
                                look={}, cam=None, crop="", face=None, info={"emoji": []}, extras={}, meta={})
        check("a clip without attention renders as before", (out_dir / got["file"]).is_file())

        got = render._render_in(work / "attn", source, out_dir, "attn", 0.0, 1.5, "crop", config.OUT_H, empty,
                                look={}, cam=None, crop="", face=None, info={"emoji": []}, extras={}, meta={}, attn=layer)
        rendered = out_dir / got["file"]
        check("a clip with attention renders", rendered.is_file() and rendered.stat().st_size > 0)

        def frame_at(video, t=0.8):
            import numpy as np
            raw = subprocess.run([ffmpeg, "-v", "error", "-ss", f"{t}", "-i", str(video), "-frames:v", "1",
                                  "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"], capture_output=True, check=True).stdout
            return np.frombuffer(raw, np.uint8).reshape(config.OUT_H, config.OUT_W, 3).astype(int)

        def green_pixels(img, y0=0, y1=config.OUT_H, x0=0, x1=config.OUT_W):
            crop = img[y0:y1, x0:x1]
            return int(((crop[:, :, 1] > crop[:, :, 0] + 40) & (crop[:, :, 1] > 90)).sum())

        marked = frame_at(rendered)
        check("the mark is drawn in its box and is green", green_pixels(marked, 400, 1500, 150, 930) > 20,
              str(green_pixels(marked, 400, 1500, 150, 930)))
        check("the mark is an outline, not a block over the subject", green_pixels(marked, 900, 1000, 500, 580) < 10,
              str(green_pixels(marked, 900, 1000, 500, 580)))
        check("nothing is drawn outside the box", green_pixels(marked, 0, 300) == 0)
        check("a clip without attention has no mark on it", green_pixels(frame_at(out_dir / "plain.mp4")) == 0)

# ---- the scan: reading the clip small and finding the faces -------------------------------------------------
class _FakeCV:
    """Just the three OpenCV calls the scanner makes, on numpy. The face finder is replaced below, so this only has to
    turn a frame grey, shrink it and difference two frames: enough to exercise the cadence, the cuts and the plan."""
    COLOR_BGR2GRAY, INTER_AREA = 6, 3

    def cvtColor(self, img, code):
        import numpy as np
        return img.mean(axis=2).astype(np.uint8)

    def resize(self, img, size, interpolation=None):
        import numpy as np
        w, h = size
        return img[np.linspace(0, img.shape[0] - 1, h).astype(int)][:, np.linspace(0, img.shape[1] - 1, w).astype(int)]

    def absdiff(self, a, b):
        import numpy as np
        return np.abs(a.astype(np.int16) - b.astype(np.int16)).astype(np.uint8)


class _FakeFace:
    """A face finder that always finds one big face where the scene says it is."""
    calls = 0

    def __init__(self, aw, ah):
        self.aw, self.ah = aw, ah

    def __call__(self, img):
        _FakeFace.calls += 1
        return [(150, 60, 180, 180, 0.92)]


def scan(frames, secs, words=(), cut_at=None, src_w=1920, src_h=1080):
    """Run the real scanner and decision engine over prepared frames, with the frame reader and the face finder
    replaced. Returns (plan, frames read, face looks)."""
    import numpy as np
    real = attention.split._read, attention._Face, attention._motion_boxes
    read = []

    def reader(*_a, **_k):
        for i, f in enumerate(frames):
            read.append(i)
            yield f

    _FakeFace.calls = 0
    attention.split._read = reader
    attention._Face = _FakeFace
    attention._motion_boxes = lambda *a, **k: []
    try:
        plan = attention._analyse(_FakeCV(), "/dev/null", 0.0, secs, src_w, src_h, "", ON, list(words),
                                  {**GEOM, "src_w": src_w, "src_h": src_h})
    finally:
        attention.split._read, attention._Face, attention._motion_boxes = real
    return plan, len(read), _FakeFace.calls


def scene(n, aw=480, ah=270, cut_at=None):
    import numpy as np
    out = []
    for i in range(n):
        f = np.full((ah, aw, 3), 50, np.uint8)
        f[:, (i * 4) % aw:(i * 4) % aw + 40] = 95          # something moving, so the frames differ a little
        if cut_at is not None and i >= cut_at:
            f[:] = 130                                     # a hard cut: the whole picture changes at once
        out.append(f)
    return out


frames = scene(120)
said = [{"w": "insane", "s": 0.5, "e": 0.9}, {"w": "watch", "s": 2.4, "e": 2.6}, {"w": "out", "s": 2.6, "e": 2.8}]
plan, n_read, looks = scan(frames, 4.0, said)
check("the clip is read once", n_read == 120, str(n_read))
check("faces are looked for about five times a second", 19 <= looks <= 21, str(looks))
check("a face that stays put is one subject", plan and len(plan["tracks"]) == 1, str(plan and len(plan["tracks"])))
check("the plan carries the marks the renderer draws", plan and plan["events"] and
      all(e["samples"] and all(s[3] >= 40 and s[4] >= 40 and s[1] < config.OUT_W and s[1] + s[3] > 0
                               and s[2] < config.OUT_H and s[2] + s[4] > 0 for s in e["samples"])
          for e in plan["events"]), str(plan and plan["events"]))
check("the plan is written for the clip's own frame rate and length",
      plan and plan["fps"] == config.OUT_FPS and abs(plan["duration"] - 4.0) < 0.01)
check("green and red are both used when the words and the face agree",
      plan and {e["colour"] for e in plan["events"]} == {"green", "red"}, str(plan and [e["colour"] for e in plan["events"]]))
check("the two marks on one face never overlap",
      plan and not any(a["from"] < b["to"] and b["from"] < a["to"] for a in plan["events"] for b in plan["events"] if a is not b))
check("a mark never outlives the clip", plan and all(e["to"] <= 4.05 for e in plan["events"]))

cut_plan, _n, _l = scan(scene(120, cut_at=60), 4.0)
check("a hard cut is found", cut_plan and any(abs(c - 2.0) < 0.1 for c in cut_plan["cuts"]), str(cut_plan and cut_plan["cuts"]))

empty, n_empty, _l = scan([], 4.0)
check("a clip that cannot be read makes no plan", empty is None and n_empty == 0)

print("\n" + (f"{len(fails)} failed" if fails else "All Smart Attention checks passed."))
sys.exit(1 if fails else 0)

shutil.rmtree(os.environ["AISHA_DATA"], ignore_errors=True)
print("\n" + (f"{len(fails)} failed" if fails else "All Smart Attention checks passed."))
sys.exit(1 if fails else 0)
