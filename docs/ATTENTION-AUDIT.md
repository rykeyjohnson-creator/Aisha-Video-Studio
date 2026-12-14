*Status: approved and implemented. What was built, and the limits that remain, are in [ATTENTION.md](ATTENTION.md).*

# Smart Attention: architecture audit and implementation plan

Status: written before the work, as the plan; it is what was built. Base commit `8617fb5`
(`fix/phase2-security-hardening`).

## 1. Executive summary

Smart Attention can be added without a new dependency and without a second video pipeline.

The project already has:

- a YuNet face detector, already shipped and used for the streamer's cam (`studio/facecam.py`);
- a frame reader, shot cutter, subject tracker, occlusion hold and flicker filter (`studio/split.py`);
- word-level transcript timings (`studio/transcribe.py`);
- one ffmpeg composition stage per clip with ASS captions (`studio/render.py`);
- a template/look schema shared by the server, renderer and style editor (`studio/templates.py`, `web/index.html`).

The proposed effect layer is a **second ASS drawing layer** rendered by the same ffmpeg `ass` filter, placed **before** the captions so text stays on top. The installed FFmpeg uses libass 0.17.5, which supports vector drawings (`\p1`), `\move`, `\fad`, `\blur`, borders and alpha. That was verified with a local probe.

The feature will be **off by default**, so every existing clip, template, API caller and render remains byte-for-byte on the current path. Turning it on is additive.

No new model, package, service or API version is required for the first version. Optional AI context and advanced effects are separate, opt-in phases.

## 2. Current pipeline, end to end

```
upload / URL / live recording
  -> studio/jobs.py  job creation, download, audio, transcript, clip decisions
  -> studio/transcribe.py  word timings
  -> studio/brain.py + studio/ai.py  clip choice, captions, optional vision questions
  -> studio/jobs.py render_one()
       -> studio/render.py render_clip()
            -> studio/templates.py look (caption, heading, layout, cam)
            -> studio/split.py podcast plan (optional)
            -> studio/facecam.py cam discovery (optional)
            -> ffmpeg filter_complex
                 layout / cam / crop
                 -> [v0]
                 -> ASS captions
                 -> logo overlay
                 -> emoji overlays
                 -> H.264 + AAC
  -> web/index.html clip card, preview, approval
  -> export / publishing gate
```

### 2.1 Job and clip stage

`studio/jobs.py`

- `create()` / `clean_options()` validate upload options.
- `_run_job()` gets media, audio and transcript, chooses clips, and calls `render_one()`.
- `render_one()` builds the final word list and calls `render.render_clip(src, ..., clip, words, src_w, src_h, extras)`.
- `request_render()` accepts the existing fields (`captions`, `start`, `end`, `hook`, `title`, `description`, `style`, `layout`, `template`, `hashtags`) and queues a re-render.
- Every render exception becomes a failed clip (`status="error"`). Therefore an optional effect **must fail inside `render_clip`**, never bubble out.

### 2.2 Render stage

`studio/render.py`

- `render_clip()` resolves the look, crop, layout, cam, heading and caption positions.
- `build_ass()` writes the caption/heading ASS file.
- `_render_in()` builds one `filter_complex`:
  - `[0:v]` -> layout/cam graph -> `[v0]`
  - `[v0]ass=captions[v1]`
  - optional logo overlays
  - optional emoji overlays
  - encode with `libx264` or `h264_qsv`
- `[v0]` is the correct insertion point for attention: after layout/crop/cam, before captions.

### 2.3 Look and template stage

`studio/templates.py`

- `clean_look()` is a whitelist. Unknown keys are dropped. Any new attention settings must be added there or they will never reach the renderer.
- A clip stores its own `look`, so changing a template later does not alter clips already made.
- Built-in templates are immutable; user templates are stored per account.

### 2.4 UI stage

`web/index.html` is the single-page app. Relevant pieces:

- `tplPrev()` / `tplCap()` render live style previews in HTML/CSS.
- `drawTplEditor()` has three tabs: Captions, Heading, Layout.
- `tplCtl()` builds the controls; `tplSet()` mutates the draft look.
- `drawClipDlg()` has the per-clip Style picker and re-make controls.
- Clip re-renders post to `/api/jobs/{jid}/clips/{cid}/render`.

`web/editor.js` is the separate VN-style timeline editor. It is not the clip pipeline and does not need to change for this feature.

## 3. Existing detection, tracking and context assets

### 3.1 Face detection: reusable

`studio/facecam.py`

- `YUNET` is `studio/models/face_detection_yunet_2023mar.onnx` (228 KB, MIT).
- OpenCV is already in `requirements.txt` as optional (`opencv-python-headless`).
- `facecam.detect()` is a fallback static-border search. `facecam.find()` tries AI, then YuNet, then borders.
- The model is tiny, CPU-only and already deployed.

### 3.2 Subject tracking: reusable, the most important find

`studio/split.py` already contains a real tracker:

- `_read()` decodes frames once at 480 px wide through ffmpeg.
- `cuts()` finds camera cuts from frame-to-frame differences.
- `_finder()` wraps YuNet and returns face boxes.
- `_tracks()` groups faces by nearest centre, so a person keeps one identity across looks.
- `_presence()` fills short misses, drops flickers, and requires a person to be seen in a share of the stretch.
- `_alive()` rejects static faces (posters, screens) by checking patch variation.
- `_shot()` and `build()` convert tracks into stable shots with median boxes.

This is exactly the foundation Smart Attention needs. It is currently private and podcast-specific. The plan is to **extract or import the reusable primitives** rather than write a second tracker.

### 3.3 Scene motion and static detection: reusable

`studio/quality.py`

- `motion_map()` and `static_ranges()` already measure per-second motion with ffmpeg.
- Useful as a second signal for action moments and to avoid treating frozen screens as important.
- For a clip, the same information can be derived cheaply from the frame-diff pass, so `quality.py` does not need to be called again.

### 3.4 Dialogue context: reusable

- `render_clip()` already receives the final word list for the clip, with start/end timestamps.
- `clip["hook"]`, `clip["title"]` and the transcript are available.
- A local danger/conflict lexicon can run with no AI.
- An optional text-only or vision AI call can add semantic labels if a provider is configured. It must be bounded, cached and optional.

### 3.5 What does not exist

- No generic object detector (`person`, `car`, `weapon`, `ball`, etc.).
- No pose model, optical flow, re-identification embedding or audio event classifier.
- No speaker diarization (who spoke when).
- No per-frame segmentation.

This is the main scope constraint. Version 1 can reliably detect and track **faces / characters**, **motion-heavy action regions**, **scene changes**, and **dialogue danger cues**. Generic object recognition needs either an added model or an optional AI vision tier; that is a separate decision.

## 4. Rendering constraints and opportunities

### 4.1 Filter insertion point

Current:

```
[v0]ass=captions[v1] -> logo -> emoji -> encode
```

Proposed:

```
[v0]ass=attention[v1] -> ass=captions[v2] -> logo -> emoji -> encode
```

Consequences:

- Attention is under captions, so captions remain readable.
- Attention is above the layout and cam, so it follows the final geometry.
- If the attention ASS file is empty or missing, the chain falls back to the current graph.
- Logo and emoji stay above everything, as today.

### 4.2 What ASS can draw

Verified locally with libass 0.17.5:

- vector paths with `\p1` (rounded rectangles, arrows, brackets);
- `\bord` for a crisp outline;
- `\blur` for a soft glow;
- `\fad(in,out)` for appear/disappear;
- `\move(x1,y1,x2,y2,t1,t2)` for motion between samples;
- `\1a` / `\c` for alpha and colour;
- multiple layers for glow + outline + arrow.

This means no frame-by-frame PNG generation and no per-frame Python compositing. The effect layer costs one extra ASS parse and a handful of vector events per second.

### 4.3 What ASS cannot do cleanly

- A true soft-edged spotlight hole. It can be approximated with four dim rectangles around the target, or deferred.
- A real camera zoom. That belongs in the layout graph, not the ASS layer, and needs careful testing against captions, logo and cam. It should be a later opt-in phase.
- Arbitrary non-rectangular masks. Rounded rectangles and arrows are the safe vocabulary.

## 5. Proposed design

### 5.1 Look schema

Add one key to every look:

```json
"attention": {
  "on": false,
  "green": true,
  "red": true,
  "arrows": false,
  "glow": 55,
  "sensitivity": 50,
  "spotlight": false,
  "zoom": false
}
```

Rules:

- `on` is the master switch.
- `green` and `red` are independent only when `on`.
- `glow` is 0-100, mapped to blur radius and alpha.
- `sensitivity` is 0-100, mapped to decision thresholds.
- `arrows`, `spotlight`, `zoom` are opt-in and default off.
- Old looks get these defaults when cleaned. Old looks remain visually identical because `on` is false.

### 5.2 Analysis and tracking

New module `studio/attention.py`.

**Read once**

- Decode the clip region at low resolution (about 480 px wide, 30 fps) using the same ffmpeg seek/filter pattern as `split._read()`, so frame numbers match the render.
- Compute frame differences for cuts and motion.
- Sample face detection at about 5 fps and on cut frames.
- If the source is vertical or the face model is unavailable, skip faces and use motion regions only.

**Faces / characters**

- Reuse YuNet through the same wrapper as `split._finder()`.
- Filter out tiny faces, static faces and faces inside known UI/scoreboard corners.
- Track by IoU plus centre distance with a small velocity predictor.
- Hold through occlusion for up to about 0.45 s, then fade instead of jumping.
- Smooth positions with an exponential filter; bridge short gaps.
- Reject tracks shorter than the minimum visibility.

**Action / gameplay moments**

- Use compact, high-motion regions from the frame-difference map as secondary "action" boxes.
- Only promote them when no stable face is present or when the action is clearly dominant.
- Require size, compactness and duration thresholds; never highlight every moving blob.

**Scene changes**

- Cuts from the existing `cuts()` logic.
- A cut resets target continuity but not the shot's importance. A subject that survives a cut and stays central gets a continuity bonus.
- A very short shot (under about 0.6 s) is not highlighted on its own; it can contribute to a montage/action score.

**Dialogue context**

- Local lexicon, grouped by severity:
  - danger/threat/conflict: death, died, killed, kill, boss, trap, warning, watch out, behind you, run, low health, one shot, clutch, last alive, fight, attack, danger;
  - excitement/importance: unbelievable, insane, crazy, impossible, record, win, clutch, no way, look at this.
- Speech density and caption emphasis are secondary signals.
- A subject speaking while on screen gets a small boost; the largest stable face is the default speaker proxy.
- Optional AI tier (separate approval): one bounded call per clip with 3-5 sampled frames and a short transcript excerpt, returning `{subjects, danger_moments, confidence}`. If it fails or is unavailable, the local result is used.

### 5.3 Decision engine

A transparent score per candidate, 0-1:

```
score =
    0.32 * visual_prominence
  + 0.18 * persistence
  + 0.14 * centre_and_size
  + 0.14 * dialogue_context
  + 0.10 * action_context
  + 0.07 * scene_context
  + 0.05 * detector_confidence
```

Hard rules:

- Only high-confidence candidates are drawn.
- At most **one green** and **one red** target at a time.
- A target cannot be both green and red in the same interval.
- Red requires **both** a danger cue and visual corroboration. A dangerous word alone is not enough.
- Green is for important/stable subjects and objects, never for random motion.
- Exclude the caption band, heading band, logo corner and streamer-cam box from candidate boxes.
- Minimum visible duration: about 0.8 s. Maximum continuous highlight: about 6-8 s, then rest.
- Cooldown after a target leaves: about 1.5 s.
- Hysteresis: enter at a higher score than exit; confirmation delay before a new target; minimum time between target switches.
- Sensitivity shifts enter/exit thresholds, not the hard safety rules.

Output is a plan:

```json
{
  "version": 1,
  "fps": 30,
  "duration": 12.4,
  "tracks": [
    {"id": "s1", "kind": "face", "samples": [[t, x, y, w, h, conf], ...]}
  ],
  "events": [
    {"from": 1.2, "to": 4.8, "track": "s1", "color": "green", "score": 0.81,
     "arrow": false, "spotlight": false}
  ]
}
```

The plan is deterministic for the same input and settings, and can be cached by `(source path, mtime, start, end, crop, settings)`.

### 5.4 Effect rendering

`studio/attention.py` also writes `attention.ass` from the plan.

Per event:

- **Crisp outline**: rounded rectangle, 3-6 px border, 200-235 alpha.
- **Soft glow**: same shape, thick border, `\blur` 8-22 px, 35-90 alpha, drawn on a lower layer.
- **Appear/disappear**: `\fad` 120-180 ms.
- **Motion**: `\move` between smoothed samples, at 6-10 samples per second. Linear interpolation is enough at that rate; smoothing hides the joints.
- **Animated arrows**: a chevron/polygon that eases toward the target and fades; only for red or high-score targets.
- **Spotlight** (optional): four dim rectangles around a padded target box with soft edges. Off by default; no promise of a perfect circular hole.
- **Zoom** (optional, later): a conservative punch-in in the layout graph, only when one target dominates for at least about 2 s, max about 1.15x, eased. Off by default.

Colors:

- Green: `&H66FF00&` in ASS BGR (bright green with a slight mint bias), glow at lower alpha.
- Red: `&H3C3CFF&` in ASS BGR (soft red, not pure alarm red).

Caption/heading avoidance uses the same `cap_y` and `hook_y` values `render_clip` already computes.

### 5.5 UI

**Style editor: new "Attention" tab**

- Master toggle: Smart Attention.
- Toggles: Green highlights, Red highlights, Animated arrows, Spotlight, Zoom.
- Sliders: Glow intensity, Sensitivity.
- A live effect preview on the sample frame:
  - green outline + glow around a face-like box;
  - red pulse around a danger-like box;
  - optional arrow;
  - respects all toggles and sliders;
  - no detection call, so it is instant and cannot fail.
- A short explanation: green = important subject; red = danger/threat/conflict only.
- A "Preview on this video" button can be added later with a real detection endpoint.

**Clip dialog**

- A compact "Attention" row:
  - "Use the style's setting" (default);
  - "On";
  - "Off".
- Changing it re-renders the clip through the existing render endpoint, with an additive `attention` field.
- The clip keeps its own copy, like every other look value.

**Template cards**

- No visual clutter. Attention is shown only in the editor and, optionally, as a small badge on the style detail.

### 5.6 API and compatibility

- No breaking change. `clean_look()` gains a key; unknown keys still drop.
- `POST/PUT /api/templates` already accepts `look`, so the new key flows through.
- `POST /api/jobs/{jid}/clips/{cid}/render` gains an optional `attention` object. Existing callers are unchanged.
- Optional later: `GET /api/attention/preview?job=...&clip=...` returns a plan and sampled boxes for a real preview. Additive and auth-gated like the rest of the API.
- Publishing, approvals, audit, live data and accounts are untouched.

### 5.7 Failure isolation and performance

- All analysis is inside `try/except` in `render_clip`.
- If OpenCV, the model, ffmpeg decode or the plan fails, the clip renders exactly as today.
- If the attention ASS file is empty, the filter is skipped.
- Analysis budget: about 20 s per clip; over budget, skip and log once.
- One low-resolution decode pass; face detection at about 5 fps; no per-frame neural inference.
- Plan cache avoids repeating analysis on caption-only re-renders.
- If AI context is enabled, one bounded call per clip, cached, and ignored on failure.
- Encoding cost is a few vector events per second, negligible against H.264.

## 6. Files and change surface

| File | Change | Risk |
| --- | --- | --- |
| `studio/attention.py` | New: analysis, tracker, decision engine, ASS writer, plan cache | Contained |
| `studio/templates.py` | Add `attention` defaults to `_look()` and `clean_look()` | Low, whitelist only |
| `studio/render.py` | Call attention inside `render_clip`; add attention ASS stage in `_render_in` | Medium, isolated by try/except |
| `studio/jobs.py` | Accept optional `attention` in `request_render`; optionally cache the plan on the clip | Low, additive |
| `web/index.html` | New Attention tab, preview, clip override | Medium, UI only |
| `tests/test_attention.py` | New unit and integration tests | None |
| `docs/ATTENTION.md` | Design and limitations | None |
| `docs/ATTENTION-REPORT.md` | Delivery report after implementation | None |

No changes to `studio/split.py` are required for the first version; it can be imported. If extraction becomes cleaner, a small shared `vision.py` can be introduced later, but that is not necessary to ship.

No changes to `requirements.txt`, Docker, publishing, approvals, accounts, storage or schema.

## 7. Test plan

New `tests/test_attention.py`:

- `clean_look` defaults, clamps and backward compatibility.
- Old looks remain visually identical (attention off).
- Tracker: IoU matching, occlusion hold, gap bridging, flicker suppression, track deletion, target switching.
- Decision: green vs red, danger requires corroboration, sensitivity monotonicity, max one green + one red, minimum duration, cooldown, caption/logo exclusion.
- ASS: valid header, colours, blur/fade/move, arrows, spotlight, empty when off, bounded event count, no caption overlap.
- Graceful degradation: missing OpenCV, missing model, decode failure, plan exception, over-budget analysis; the clip still renders.
- Render integration: tiny synthetic clip with attention on and off; both produce a playable MP4 of the right duration.
- Template round-trip through the HTTP API preserves attention settings.
- Clip-level override validates and re-renders.
- Static UI check: tab, toggles, sliders, preview hooks present.

Regression:

- `tests/test_templates.py`
- `tests/test_render.py`
- `tests/test_split.py`
- `tests/test_quality.py`
- `tests/test_captions.py`
- `tests/test_style_parts.py`
- full `tests/run.py` against the known environmental baseline.

Manual verification:

- Before/after screenshots of the Attention tab.
- A sample clip with green highlights, one with red danger, one with arrows.
- A clip with attention off to prove no visual change.
- Verify captions, hook, logo, cam, audio and export duration are unchanged when attention is off.

## 8. Rollback

- Work on a branch (`feat/smart-attention`) from `8617fb5`.
- Create a backup archive of the repo before implementation, like `aisha-studio-backups/phase2.1-...`.
- The feature is additive and default off.
- Rolling back is `git revert` or checking out the previous commit. No data migration, no schema change, no account or publishing change.
- Existing clips keep their look; a missing `attention` key behaves as off.

## 9. Phases and acceptance criteria

**Phase 0: safety**
- Branch, backup, baseline test log.
- Acceptance: tree clean, baseline recorded.

**Phase 1: analysis core**
- `studio/attention.py` with frame reading, cuts, face tracks, motion regions, dialogue cues, scoring, plan output.
- Unit tests for tracker and decision engine.
- Acceptance: deterministic plan on synthetic and real sample clips; no render integration yet.

**Phase 2: effect rendering**
- ASS writer and `render_clip` integration behind `attention.on`.
- Failure isolation and budget.
- Acceptance: attention on produces outlines/glow; attention off is unchanged; forced failures still render.

**Phase 3: template schema and UI**
- `clean_look` defaults, Attention tab, live preview, save/load.
- Acceptance: API round-trip; preview matches toggles; old templates unaffected.

**Phase 4: per-clip override**
- Clip dialog control and `request_render` support.
- Acceptance: override stored, validated and re-rendered; posts wait for the new version as today.

**Phase 5: optional context and advanced effects**
- Optional AI context tier, spotlight, zoom.
- Only if approved separately.
- Acceptance: all optional paths fail closed; no effect on clips with them off.

**Phase 6: delivery**
- Full regression, screenshots, sample video, implementation report, limitations.
- Acceptance: no new failures beyond the known baseline; live service healthy; no live data changed.

## 10. Decisions needed before implementation

1. **Default state**: off for all existing and new looks (safest), or on for newly created styles only, or on by default everywhere.
2. **Detection scope for v1**: faces + motion + dialogue only (no new dependency), or add a lightweight object model, or rely on an optional AI vision tier for objects/threats.
3. **AI context**: keep v1 fully local, or include an optional bounded AI call per clip.
4. **Advanced effects**: ship spotlight/zoom with v1, or defer them to Phase 5.

## 11. Expected limitations

- No generic object recognition in the local-only version. Faces and action regions are reliable; named objects and weapons are not.
- No speaker diarization. The speaking subject is inferred from the largest/central stable face.
- Fast motion can lag between samples; smoothing and 6-10 samples per second mitigate it.
- Red is intentionally conservative. It depends on a danger lexicon or optional AI context, plus visual corroboration.
- Spotlight is a soft approximation, not a perfect cut-out.
- Heavy occlusion or a subject leaving frame fades the effect rather than guessing.
- Low-end CPUs may hit the analysis budget on very long clips; the effect is skipped rather than delaying the render.
- Vertical or square sources have no podcast split; attention still works on faces and motion.
- The effect is stylistic: always green for importance, red only for danger, never random outlines.
