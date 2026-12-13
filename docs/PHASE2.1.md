# Phase 2.1 — security hardening for publishing isolation

Status: implemented on top of Phase 2 (`42cdeb3`), branch `fix/phase2-security-hardening`. Real
social-media publishing remains disabled: no accounts are connected in this install, no platform
request is made by the tests, and no OAuth or credential setting was changed.

## What changed

### Approval is bound to exact content and destination

An approval is no longer a bare `approved_at` flag. It carries one or more server-computed
fingerprints. Each fingerprint is a SHA-256 over canonical JSON (sorted keys, rounded numbers, no
NaN/Infinity) of:

- the clip id and clip `version`;
- the SHA-256 of the rendered media file itself;
- title, description and hashtags;
- start and end positions;
- the clip's render settings (`style`, `layout`, `template`, `look`, `captions`, `hook`, `draft`,
  `src_offset`, `src_end`, `hashtags_in_description`, `fixed_description`, `privacy`);
- the channel snapshot (`id`, `name`, `description`, `rules`, `formats`, `platforms`, `schedule`,
  `daily_limit`, `publishing`, `copyright`, `updated`);
- every account binding on the channel (`account_id`, `platform`, `name`, `bound_at`);
- the destination account and platform.

The server computes the fingerprint when a person approves (`publishing.approve_content`) and
independently recomputes it in `publishing.check` / `check_content` immediately before queueing and
sending. A fingerprint supplied by the page is ignored. Any difference raises the stable code
`approval_stale`.

Approval is requested for every account currently bound to the channel, or for one named
`account_id`; there must be at least one bound account. Old Phase 2 approvals that have no
fingerprint fail closed as `approval_stale` and need one explicit new approval.

### Every mutation path invalidates the old approval

- `jobs.update_text` (title, description, hashtags, draft/start/end/style) marks the clip stale.
- `jobs.save_post_text` marks it stale.
- `jobs.request_render` marks it stale and queues the new version.
- `channels.bind_account` / `unbind_account` invalidate every approval in that channel.
- `channels.update` (channel settings) invalidates every approval in that channel.
- Reassigning content to the same channel keeps the record but the gate re-compares fingerprints;
  changing channel still requires unassigning first, and unassigning removes the approval.
- Replacing the media file on disk changes the file hash, so the gate refuses it even without an
  explicit invalidation call. The same is true for a version bump.
- A copy is a new clip id and starts unapproved.

### Rejections are audited everywhere, once

Rejections now include `planner` refusals, unknown/foreign account ids sent to the manual route,
manual, queue, send and retry refusals. Identical refusals from the same entry point for the same
job/clip/account/code within five seconds are written once. The owner is notified; other people
are not.

If the audit file cannot be written:

- publishing stays denied: a queue start whose `allow` event cannot be written is failed with
  `audit_unavailable`, and no upload thread starts;
- `publishing.last_audit_error()` holds the failure for support and tests;
- an application error is printed to stderr;
- active administrators get an in-app notice;
- the event is never reported as recorded (`record_rejection` returns `False`, the post records
  `audit_recorded: false`).

### Emergency pause fails closed

`data/publishing-pause.json` is still the one central switch and is still written atomically with
mode `0600`.

- Missing file (fresh install): not paused.
- Valid file: its `paused` value is used.
- Existing file that is unreadable, not JSON, or not an object: **paused**, with the stable code
  `emergency_pause`, an application error and an administrator notice. The notice is throttled so
  a broken file cannot flood the bell.

Audit and pause temporary files are explicitly chmodded to `0600` before the atomic replace.

## Known limitations

- **In-flight uploads are not cancelled.** The gate runs immediately before the platform function is
  called. An upload that has already started when an admin enables the pause can finish; multi-step
  platform helpers may make further internal requests. This is a time-of-check/time-of-use window,
  not a way to make the gate return “allowed” after the pause is visible.
- The audit lock and pause lock are in-process. The supported deployment is one server process; a
  future multi-process deployment would need a file lock for audit appends and trimming.
- Approval by fingerprint means a clip must be rendered (`done`, with its file present) before it can
  be approved. A queued re-render therefore needs a new approval after it finishes.
- Generic non-clip content has a destination/channel fingerprint but no media fingerprint; only clips
  are published by the current posting code.
- There is still no approval or pause control in the page; Phase 2.1 hardens the server APIs.

## Compatibility and rollback

- No database schema change and no data migration. Existing JSON is read as before; the new
  `approvals`, `stale_at` and `stale_reason` fields are optional.
- Existing Phase 2 approvals without fingerprints are refused as `approval_stale` (fail closed) and
  need one new explicit approval.
- Approving now needs at least one account bound to the channel (the fingerprint names a destination).
- `POST /api/posts` now answers 400 when any requested account id is unknown or belongs to another
  person, instead of dropping that id silently; the attempt is audited as `account_missing`.
- The channel-content record gains `approvals`, `stale_at` and `stale_reason`; older readers ignore
  them.
- Rollback: revert this commit. Phase 2 reads the extra fields as unknown data; delete the new
  `publish-audit.jsonl` / `publishing-pause.json` files only if desired.
- Backup before the work: `aisha-studio-backups/phase2.1-20261213-215521` (app, settings, user JSON,
  consistent SQLite snapshot; `tar --compare` and `integrity_check` verified).

## Tests

- `tests/test_publishing_hardening.py` — caption, media, re-render, hashtag, account rebinding and
  channel-setting invalidation; old fingerprint and legacy approval refusal; planner audit and
  de-duplication; unknown/foreign account auditing; audit failure keeping publishing denied; corrupt
  pause failing closed with an admin notice; concurrent pause flips and checks; cross-user and
  cross-channel isolation.
- `tests/test_publishing.py` — the Phase 2 gate suite, updated to approve through the
  fingerprint-aware API.
- `tests/test_publishing_api.py` — the HTTP suite, including a server-made fingerprint on approval.
