# Smart Attention

A small, optional effect that marks what matters in a clip: a green outline around the important subject, and a red
one only when something in the clip is a danger, a threat or a conflict. It is off by default, so every clip and every
style made before it existed looks exactly as it did. The design and the reasons behind it are in
[ATTENTION-AUDIT.md](ATTENTION-AUDIT.md); this page is the implementation report.

## Switching it on

- **For a style**: Styles → a style → **Attention** tab → *Find what matters and mark it*. Green, red, arrows and
  spotlight, plus Glow and Sensitivity, appear underneath, and the preview on the left shows the effect live.
- **For one clip**: the clip dialog (after the clip is made) → **Attention: Style / On / Off**. *Style* follows the
  style it was made from; *On* and *Off* apply to that clip only.
- The clip is made again straight away, and anything already scheduled to post waits for the new version, exactly as
  with every other change to a clip.

Defaults: off; green on; red on; arrows off; spotlight off; glow 55; sensitivity 50.

## Where it sits

```
video → analysis and transcript (unchanged) → clip chosen (unchanged)
      → render_clip
          → attention analysis (this feature, only if the look asks for it)
          → decision plan: a short list of marks, each with a colour, a time and a moving box
          → attention.ass  ── drawn UNDER the captions
          → captions (.ass) and heading
          → logo, emoji, encode (unchanged)
```

One extra ASS layer in the same ffmpeg command. No second pass over the video, no extra file, no change to the
picture pipeline itself. The layer is written only when there is something to draw.

**It can never break a clip.** The analysis, the decision and the writing are wrapped on both sides: a missing
OpenCV, a broken frame read, a malformed transcript or a plan error leaves `attn = ""` and the clip renders exactly
as it would have without the feature. `render_one()` turns any render exception into a failed clip, so this had to be
caught inside `render_clip`.

## What it looks at

| Clue | How | Rate |
|---|---|---|
| Faces | OpenCV's YuNet, the same model the studio already uses to find a streamer's cam (`studio/facecam.YUNET`), with its own confidence | about 5 times a second, and on every shot change |
| Action | frame-difference regions, at most two, only used when no face track qualifies | 10 times a second |
| Words | the clip's own transcript: danger and excitement phrases | every candidate moment |
| Shot changes | `split.cuts()`, already used by the podcast split | per analysed frame |

Everything is read through `split._read()`, so the analysis sees the same frames, crop and frame rate as the render.

If OpenCV is not installed — it is an optional dependency, `opencv-python-headless` — the face finder is skipped and
the effect draws nothing. That is deliberate: it never becomes a worse-looking guess.

## How it decides

Each tracked subject, at each moment, gets a score:

| Part | Weight |
|---|---|
| size in frame (up to 5.5% of the frame's area counts as full) | 0.30 |
| how long it has been on screen (2.5 s counts as full) | 0.18 |
| closeness to the middle of the frame | 0.14 |
| dialogue: danger, excitement and how much is being said | 0.14 |
| how much the picture is moving | 0.10 |
| how close a shot change is | 0.07 |
| the detector's own confidence | 0.07 |

Green is drawn from `enter = 0.74 − 0.18 × sensitivity` (0.65 at the default 50) and stays until the score falls
below `enter − 0.10`, so a mark does not blink on and off around the threshold. Red needs a spoken danger cue of at
least `0.66 − 0.07 × sensitivity` **and** a subject that would be worth a green mark anyway: words alone never make a
red mark, and a speck in the corner never becomes "the danger".

The rules that keep it calm:

- at most **one green and one red** mark at any moment;
- a mark lasts at least **0.7 s** and at most **7 s**, then rests for at least **1.2 s**;
- one spoken word cannot flicker a face green-red-green: green waits for its rest before it may follow red, while a
  real danger cue cuts a green mark short and takes over at once (the green is dropped entirely if less than 0.7 s of
  it would be left);
- a subject must be seen for **0.55 s** and its detections must be at least **0.5** confident before it can be
  marked;
- a box is followed by nearest-centre matching with a short hold for a miss (a hand, a turn), and a box that jumps
  across the frame starts a *new* subject instead of dragging the old outline across the picture;
- a mark is dropped, not clipped, when it would sit over the captions, the heading, the logo or the streamer's cam,
  or when it maps outside the visible picture. That is why a face low in a cropped frame is simply not marked.

## How it is drawn

One ASS file, `attention.ass`, chained before `clip.ass`:

- outline only — the inside of the shape is fully transparent, so the face or the action stays visible;
- rounded corners, padding of 10% around the box, a border of about 3–11 px depending on Glow;
- a soft halo behind the line, made with libass `\blur` (no second picture, no glow render);
- a 140/160 ms fade in and out at the start and end of each mark, and `\move` between samples so the outline follows
  the subject between detections instead of stepping;
- green `#4ADE80`, red `#FF5A5A`;
- arrows above the box, and a spotlight (the rest of the frame darkened by 60%) when those are switched on.

The captions are drawn after this layer, so they are always on top.

## Files changed

| File | Change |
|---|---|
| `studio/attention.py` | New: analysis, tracking, decision engine and the ASS writer |
| `studio/templates.py` | `attention` defaults, `clean_attention()`, and the key added to `_look()`/`clean_look()` |
| `studio/render.py` | Build the layer in `render_clip()`, pass it to `_render_in()`, chain the ASS filter before the captions |
| `studio/jobs.py` | Per-clip override in `request_render()`, cleared when the clip is re-made with another style |
| `web/index.html` | Attention tab, live preview, per-clip Style/On/Off control |
| `tests/test_attention.py` | New: 57 checks |
| `tests/run.py` | The new test group |
| `tools/attention_demo.py` | New: makes the demo clip and screenshots below |

No API was removed or changed. `request_render` accepts one new optional field, `attention`; everything else keeps
its shape. No new dependency was added: OpenCV and libass were already part of a normal install (libass 0.17.5 on the
machine used here), and none of the feature runs without them.

## Tests

`python tests/test_attention.py` — 65 checks:

- the settings: off by default, old looks unchanged, ranges clamped, broken values take the default;
- the layer: colours in ASS order, outline above glow, fades, movement, vector drawing, arrows and spotlight only
  when asked, glow 0 keeps the line and drops the halo;
- tracking: one steady subject, a subject through a short miss, a jump starting a new subject, a single look
  rejected;
- decisions: a big subject marked green, a small one not, red only with a danger phrase, red off when switched off,
  a low-confidence detection not marked, one green at a time, no overlapping marks, no colour flicker;
- one clip's own setting: on, back to its style, tidied, and dropped when the clip is made in another style;
- mapping: middle of the frame, caption band dropped, off-crop dropped, blurred, split and podcast layouts;
- fail-closed: off, no decoder, bad transcript words;
- a real render: one clip with no attention layer and one with it, then a pixel read to prove the green line is
  drawn where the plan asked and nothing is drawn without it.

`python tests/run.py` — 79 groups. The Smart Attention group passes; the rest is unchanged, including the failures
this machine already had (permissions, YouTube connection, update check, limits, robustness/monitor, admin totals,
podcast split, upgrade). None of them involve this feature.

## The demo pictures

`python tools/attention_demo.py` writes to `docs/attention/` (that folder is not kept in Git: the project never
commits media):

- `green.jpg` — a green mark around the more prominent of two people;
- `red.jpg` — a red mark after "watch out" is spoken;
- `before-green.jpg`, `before-red.jpg` — the same two moments with the effect off;
- `after.mp4`, `before.mp4` — the two 6-second clips.

The faces in the demo are drawn by the tool and fed to the real tracker and decision engine, because the machine used
to make the pictures has no OpenCV; the clip itself goes through `render.render_clip`, so the layer, its position and
the encode are the real ones. On a machine with OpenCV the same code finds the faces itself.

## Limits worth knowing

- **Faces and action only.** There is no general object detector, no pose model, no optical flow and no re-identification,
  so "the important object" is a face or a moving region, not a specific sword or a car. Adding a detector is a later
  phase and would need a new dependency.
- **No speaker diarisation.** A danger phrase is applied to the most prominent subject, not necessarily the one being
  spoken about. "Behind you" does not resolve *who* is behind whom.
- **Dialogue cues need a transcript.** A clip with no words still gets green marks from faces and action, but red
  needs the words.
- **A cut ends a subject.** Tracking does not carry a person across a shot change; a new shot starts new tracks. That
  is safer than dragging an outline to the wrong person, but a fast-cut conversation is marked less often.
- **The mark is a rounded rectangle**, not a cut-out around the subject. A mask would need a segmentation model.
- **Analysis has a budget** of 20 seconds per clip. A very long clip that runs past it is drawn only for the part
  that was analysed; the clip still finishes.
- **Spotlight is heavy**: four darkened, blurred rectangles per sample. It is off by default for that reason.
- **No zoom yet.** A gentle push-in would change the picture pipeline (the layout, the captions and the heading all
  move with it), so it is left for a later phase rather than half-done here.

## Rolling it back

- Turn it off in the style or per clip: the whole feature is skipped and no file is written.
- Remove the feature: delete `studio/attention.py`, the three call sites in `studio/render.py`, the `attention` key in
  `studio/templates.py`, the block in `studio/jobs.py` and the tab/preview in `web/index.html`. Old looks keep an
  ignored `attention` key, which is harmless.
- `git revert` of the feature commit does all of the above at once.
