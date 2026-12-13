# Phase 1 — five-channel domain model

Status: implemented as the smallest safe change on top of the existing Aisha Studio. Phase 2 (publishing
validation) has not started.

## What a channel is

A channel is a destination: where a finished piece of content is published. A streamer/creator is a source.
They are deliberately separate records and are never linked by guessing.

The five permanent IDs are:

| ID | Display name |
|---|---|
| `gaming` | Gaming |
| `gta6` | GTA 6 |
| `pubg` | PUBG |
| `films` | Films |
| `comedy` | Comedy & Trending |

IDs are permanent. Display names and settings may change. Each record carries:

- description and content category rules (`categories`, include/exclude keywords);
- allowed content formats;
- allowed publishing platforms (YouTube, Instagram, Facebook by default; TikTok is optional and off);
- publishing schedule (days, times, timezone) and daily limit;
- bound publishing accounts (one account can belong to one channel);
- an explicit content library (only what a person assigned);
- approval history, analytics snapshots and copyright records (empty until later phases fill them);
- channel AI settings (niche, tone, topics, avoid, language; AI is off by default);
- a publishing switch that defaults to **off**.

## Storage and JSON compatibility

No SQL migration is needed. The existing SQLite database keeps authentication, sessions, usage and notices; the
existing product data stays in JSON. Phase 1 adds two optional per-user files:

```
data/users/<user>/channels.json          five channel records
data/users/<user>/channel-content.json   explicit content → channel assignments
```

- The files are created on first use. A user with no file gets the five defaults.
- A partial or older file is filled in from the defaults; saved fields win.
- Unknown fields inside a channel record and unknown channel IDs are preserved when the file is rewritten, so a
  later version can add data without this version deleting it.
- Writes are atomic (`*.tmp` then replace) and private (`0600`).
- User isolation comes from the existing `ctx.uid()` + `config.user_dir(uid)` convention. Every read/write is inside
  that user's folder.
- Nothing in `creators/*/creator.json`, `jobs`, `posts.json`, accounts or settings is rewritten. Existing creators
  stay unassigned.

## Migration and rollback

- **Migration:** none required. First access seeds the five channels.
- **Rollback:** remove `data/users/<uid>/channels.json` and `data/users/<uid>/channel-content.json`, then revert the
  code commit. Existing creators, clips, posts and accounts are untouched.
- A backup was taken in Phase 0 before any of this work.

## Backend API

| Method | Route | Purpose |
|---|---|---|
| GET | `/api/channels` | the five channels for the signed-in user |
| GET | `/api/channels/{cid}` | one channel, with its explicit library |
| PUT | `/api/channels/{cid}` | edit name, description, rules, formats, platforms, schedule, limit, AI, rights |
| POST | `/api/channels/{cid}/accounts` | bind a connected account (`account_id`) |
| DELETE | `/api/channels/{cid}/accounts/{aid}` | unbind |
| POST | `/api/channels/{cid}/content` | explicitly assign content (`kind`, `id`) |
| DELETE | `/api/channels/{cid}/content` | unassign content (`kind`, `id`) |

The five channels are fetched by the Channels page through `GET /api/channels`. They are deliberately not added to
the `/api/sync` polling payload, which stays small and keeps its existing contract.

`studio/channels.py` is the single domain service. Later phases call `channels.content_channel(kind, id)` and the
channel's bindings to reject unassigned or cross-channel publishing. Phase 1 does not change any publishing path.

## Frontend

A new **Channels** item appears in the existing sidebar. The page lists the five cards with description, niche,
formats, schedule, daily limit, rights rule, bound accounts and publishing state. From there a person can edit a
channel or bind/unbind a connected account. It uses the existing design tokens, cards, pills, dialogs and
mobile-first layout; no new dependency was added.

## Tests added

- `tests/test_channels.py` — direct domain checks: fixed IDs, defaults, per-user isolation, edits, account binding
  rules, explicit content ownership, partial/old files, unknown fields, no creator auto-assignment.
- `tests/test_channels_api.py` — HTTP checks: signed-out refusal, cross-site write refusal, 404s, edits, bindings,
  unassignment, two-user isolation.
- Both are registered in `tests/run.py`.

## Risks / open points

- **UI is wired but the publishing worker still uses the old account list.** That is intentional: Phase 2 is the
  server-side isolation gate. Until then, channel settings do not change how a post is sent.
- **One account → one channel** is enforced now to prevent duplicate destinations. If the product later needs the same
  account on two channels, that is a deliberate policy change with its own migration. The same rule protects edits:
  a platform cannot be removed from a channel while an account of that platform is still bound, so a binding can
  never point at a platform the channel no longer allows.
- **Existing creators are not mapped.** They remain unassigned; assigning content is explicit.
- **TikTok is allowed by the model but off in every default platform list**, matching the “primary publishing”
  requirement.
- The channel JSON files contain settings, not OAuth tokens; tokens stay in `users/<uid>/accounts/` with the existing
  permissions.
