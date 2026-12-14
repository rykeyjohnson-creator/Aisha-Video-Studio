# Integration with the GitHub history

This branch, `integrate/main-and-smart-attention`, starts from the published Smart Attention tip and
records the GitHub repository's history as an ancestor without changing a single file. The fork-only
features are then ported one commit at a time. Nothing here is merged into `main` and nothing is
deployed.

## What the ancestry commit does

```
f42d7b9  Smart Attention (published)
   │
   ├── a50f725  merge -s ours origin/main   ← records the GitHub history, tree unchanged
   ├── 7d7a14b  packaged assets + attribution
   ├── 52da04d  publish kits
   ├── 0962833  platform presets
   └── 52c036a  automation API
```

`git merge --allow-unrelated-histories -s ours origin/main` declares the fork's `main` merged while
keeping this tree exactly as it was. Its purpose is to give the two lines a common ancestor so GitHub
can compare and review them normally. It is not a content import: every feature that exists on
`origin/main` and not here is ported deliberately in the commits above.

The tree is identical to `f42d7b9` immediately after the ancestry commit:

```bash
git diff f42d7b9 a50f725 --stat      # empty
```

## What was ported

| Commit | Feature | Notes |
|---|---|---|
| `7d7a14b` | Essential assets and attribution | Brand pictures, videos, music, the icon, 21 heading emoji and the YuNet face model are now in Git. `NOTICE.md` names PeakCut and AutoClip, and `LICENSE` keeps PeakCut's copyright line. A new test fails if a page or module points at an asset that is not in Git. |
| `52da04d` | Publish kits | `GET /api/publish/{jid}` (manifest) and `/bundle` (ZIP with `metadata.json`). A kit is a download: it never queues, approves or sends a post. |
| `0962833` | Platform presets | `GET /api/platforms`. Each preset maps to an existing built-in template and stays vertical 9:16. |
| `52c036a` | Automation API | `/api/aisha/v1` behind a bearer token, with owner scoping, job polling and downloads. |

## What was deliberately not ported

- **Landscape 16:9 (X/Twitter) rendering.** The renderer is fixed at 1080×1920. The preset is
  absent, and `x`/`twitter` falls back to `vertical`, so no endpoint claims support that does not
  exist. Landscape output is a separate rendering change.
- **YouTube cookies.** Upstream PeakCut removed them the day after adding them, in favour of the
  "download and upload in two clicks" route this app already has, plus `AISHA_YT_PROXIES`.
- **The loudness-only fallback** when no AI is available. Upstream removed it after the fork was
  made; this app keeps its explicit "an AI key is needed" behaviour.
- **The animated splash.** The local landing page has its own design; the fork's splash is obsolete.

## Turning the automation API on

The API is off until a token exists. Set one of:

```bash
AISHA_API_TOKEN=...          # in .env or the environment
# or
echo '...' > data/aisha_token
```

With accounts on, also name the one account the automation works as:

```bash
AISHA_API_USER=<account id>
```

Send the token as `Authorization: Bearer <token>` or `X-Aisha-Token: <token>`. Without a token the
API answers 503; a wrong token answers 401. With no accounts, there is one owner and
`AISHA_API_USER` is not needed.

The API has no publishing endpoints. A kit is a ZIP download; every real upload still goes through
`publishing.py` and its approval, pause and channel rules.

## Packaging rule

Git ignores pictures, videos, music and models by default so a person's own media is never
committed. The app's own assets are named as explicit exceptions in `.gitignore`
(`web/brand/`, `studio/emoji/`, `studio/models/`). `tests/test_packaging.py` checks both that the
files exist and that Git carries them; a fresh clone is tested in Phase 5.

## Tests

New tests added by this branch:

| Test | What it proves |
|---|---|
| `tests/test_packaging.py` | Every asset the pages and modules mention exists and is in Git; fonts, emoji, music, logo and face model included; `NOTICE.md` is present. |
| `tests/test_publish.py` | Kit contents, ZIP naming, owner scoping, missing captions, long descriptions, and that making a kit changes nothing in the publishing audit. |
| `tests/test_platforms.py` | Every preset uses an existing template, is vertical 9:16, clamps caller overrides, and falls back safely for unknown names and for `x`/`twitter`. |
| `tests/test_aisha_api.py` | Token 401/503, owner scoping, upload validation, polling, kit download, clip download, no publishing route, and deletion. |

## Rollback

- The published branch is untouched: `feat/smart-attention` = `f42d7b9`.
- The published rollback tag is `pre-push-smart-attention-20261214`, with a verified bundle in
  `aisha-studio-backups/smart-attention-20261214/`.
- `main` is untouched (`698a731` on GitHub).
- To abandon this integration branch, delete it: `git branch -D integrate/main-and-smart-attention`
  (only after confirming nothing else depends on it). No published ref is rewritten.
