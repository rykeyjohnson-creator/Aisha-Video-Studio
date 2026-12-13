# Phase 2 — server-side publishing isolation

Status: implemented on top of Phase 1 (`6c8402a`), then hardened in Phase 2.1
(`docs/PHASE2.1.md`). Real social-media publishing remains disabled: no accounts are connected in
this install and no platform request is made by the tests.

## The one gate

`studio/publishing.py` is the only place that decides whether a post may be published. It is asked
twice for every upload — once when the queue is about to start it, and again inside `posting._post`
immediately before the platform function is called — and once more by the planner and the manual
queue route before anything is written to the calendar.

A post may go out only when **all** of these are true, in this order:

1. the central emergency pause is off;
2. the post belongs to the signed-in person;
3. its clip is explicitly assigned to one of the five channels;
4. that channel has publishing explicitly enabled;
5. the destination account exists and is explicitly bound to that same channel;
6. that exact content is explicitly approved for that channel.

Anything else raises a `Denied` with a stable code: `emergency_pause`, `not_yours`,
`content_missing`, `unassigned`, `channel_disabled`, `account_missing`, `account_not_bound`,
`unapproved`, `approval_stale`, `audit_unavailable`.

Content identity is `clip:<job id>/<clip id>`, the same key used by the Phase 1 content API, so a clip
id that repeats in another job can never be confused with it.

## Protected entry points

| Entry point | Where the gate runs |
|---|---|
| Manual “post this clip” (`POST /api/posts`) | `publishing.check_content` per account before `posting.enqueue`, then the queue gate |
| Scheduler / queue worker | `posting._dispatch` → `publishing.check`, every time a post is due |
| Post now | The post keeps the existing “now” flag; `_dispatch` and `_post` run the same checks, so the pause and approvals still apply |
| Retry | `posting.retry` refuses immediately when the post would not pass; the queue gate runs again before sending |
| Planner (`POST /api/schedule/plan`) | `publishing.check_content` for each proposed account; unassigned/disabled/unbound/unapproved clips are skipped with their reason |
| Auto-post and campaigns | They fill the queue as before, but no upload starts unless the gate passes |
| Live workflow | A recording’s clips become ordinary jobs/posts, so the same `_dispatch` and `_post` gate applies |
| Direct send | `posting._post` calls the gate before any `accounts.*_upload`; a refusal makes no network request |

No frontend input is trusted. The page is not consulted for the assignment, the approval, the binding
or the pause.

## Approval

Phase 1 assignments carry `approved_at`, `approved_by` and `revoked_at`; Phase 2.1 adds server-made
fingerprints. A new assignment starts unapproved; re-assigning the same content to the same channel
keeps the record, but the gate compares the exact content and destination fingerprint and refuses a
changed clip or binding as `approval_stale`; unassigning removes it. See `docs/PHASE2.1.md`.

| Method | Route | Purpose |
|---|---|---|
| POST | `/api/channels/{cid}/content/approve` | approve `{kind, id}` for this channel |
| DELETE | `/api/channels/{cid}/content/approve` | withdraw the approval |

Approving content through a different channel is refused. Publishing also requires the channel’s
existing `publishing.enabled` switch to be on; it is off by default in every channel.

## Emergency pause

One file controls every account and entry point: `data/publishing-pause.json` (atomic write, `0600`).
It is off until an admin turns it on. While on, even a fully approved clip cannot be queued or sent,
including “Post now” and retries.

| Method | Route | Who |
|---|---|---|
| GET | `/api/publishing/pause` | any signed-in person (read only) |
| POST | `/api/publishing/pause` | admin only; `{paused, reason}` |

Turning it on or off writes an `emergency_on` / `emergency_off` audit event and puts one notification in
every account’s bell, with no personal data in it.

## Audit and notifications

Every refusal is appended as one JSON line to the owner’s own
`data/users/<uid>/publish-audit.jsonl`:

```json
{"t": 1797171479.1, "event": "reject", "code": "unapproved", "where": "queue",
 "job": "20261213-...", "clip": "clip01", "account": "acc_yt", "platform": "youtube",
 "title": "Clip title", "detail": "This clip has not been approved for GTA 6."}
```

Allowed sends are recorded as `allow`; an admin pause as `emergency_on`/`emergency_off`. Files are
private (`0600`), trimmed to the newest ~500 lines past 512 KB, and written under the acting person’s
id only — a cross-user attempt is logged in the actor’s file as `not_yours`, never in the owner’s.

The owner also gets an in-app notification titled “Publishing blocked”, de-duplicated per post and
code. Other users get nothing. Admins can read a cross-account refusal summary with no other personal
data:

- `GET /api/publishing/audit` — the signed-in person’s own events;
- `GET /api/admin/publishing/rejections` — admin only, newest refusals with `user` (id) and the event
  fields above.

## Compatibility

- No database or user-data migration. Existing creators, clips, settings, accounts, posts and OAuth
  credentials are untouched.
- `/api/sync`, `/api/status`, the scheduler response and all platform credentials keep their shape.
- Two deliberate behaviour changes, both required by this phase:
  - `POST /api/posts` now answers 400 for unassigned, disabled, unbound or unapproved content instead
    of queueing a post that could never succeed;
  - `POST /api/schedule/plan` skips such clips and says why (and raises the existing “Nothing could be
    planned” error when nothing is eligible);
  - `POST /api/posts/{pid}/retry` refuses immediately when the post would be blocked.
- Auto-post still fills the queue even when a clip has no channel yet; those posts fail at send time
  with a visible reason and a notification, rather than being silently dropped at queue time.

## Rollback

- Turn the emergency pause on (admin) to stop all publishing at once.
- Revert the Phase 2 commit. Phase 1, its routes and its JSON stay valid.
- Optionally delete `data/users/<uid>/publish-audit.jsonl` and `data/publishing-pause.json`; they are
  new, optional files. Assignments keep their `approved_*` fields, which Phase 1 ignores.

Backup before this work: `aisha-studio-backups/phase2-20261213-205908` (app, settings, DB snapshot,
all user JSON; verified with `tar --compare` and SQLite `integrity_check`).

## Tests

- `tests/test_publishing.py` — the gate itself: unassigned, disabled, unbound, wrong-channel account,
  unapproved, revoked approval, emergency pause, queue and send refusal, no upload call, retry refusal,
  planner refusal, live clips, cross-user refusal, audit and notification isolation.
- `tests/test_publishing_api.py` — over HTTP: manual route refusal and audit, approval/revocation,
  channel enable and account binding, queueing an approved clip, admin-only pause and refusal summary,
  pause blocking the route, cross-user retry, per-user audit visibility.
- `tests/test_publishing_hardening.py` — Phase 2.1: fingerprint invalidation, complete auditing, audit
  failure, fail-closed pause and concurrency.
- `tests/test_yt_limits.py` stubs the gate because that test is about YouTube’s own quotas; the gate has
  its own tests above.

## Limitations

- There is no approval or pause control in the page yet; Phase 2 exposes the server APIs, and the
  page still shows the existing schedule and channel screens.
- Approval is per exact content and destination (channel plus bound accounts), not per scheduled time;
  any content or binding change needs a new approval.
- Auto-post can queue posts that will be refused later if the clip is not assigned yet (by design:
  queueing is not publishing), so the queue can contain posts that need attention.
- Existing data has no assignments, so on this install every post is refused until a person assigns,
  enables, binds and approves. That is the intended fail-closed default.
