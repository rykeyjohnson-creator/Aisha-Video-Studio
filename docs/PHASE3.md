# Phase 3 — publishing control UI

Status: implemented on top of Phase 2.1 (`6adf0c1`) on branch `fix/phase2-security-hardening`.
This phase is browser-only. It adds the missing controls for the Phase 2.1 APIs and changes no
server behaviour. Real social-media publishing remains disabled: there is no upload, OAuth,
credential or account change, and no API contract was altered.

## What the page now does

### Content and exact approval, per channel

Each of the five destination channels on **Channels** now shows its library, not just a count.

- **Add content** picks a finished clip from the user's library and assigns it to that channel with
  `POST /api/channels/{cid}/content`. The clip stays unapproved.
- **Approve** calls `POST /api/channels/{cid}/content/approve`. The server computes the
  fingerprints; the page sends only `kind` and `id`. The person sees which clip and source video
  they are approving before confirming.
- **Revoke** calls `DELETE /api/channels/{cid}/content/approve`.
- **Remove** calls `DELETE /api/channels/{cid}/content`, which also discards the approval.
- Approve is disabled until the channel has at least one bound account, matching the server rule.

An item shows one of:

- **Approved** — an approval with a server fingerprint exists;
- **Needs re-approval** — the clip changed after approval, with the server's reason
  (`post_text_changed`, `clip_rerendered`) or the channel's reason
  (`channel_settings_changed`, `account_binding_changed`);
- **Needs re-approval** for a legacy Phase 2 approval that has no fingerprint, because the Phase 2.1
  gate fails it closed;
- **Revoked** or **Not approved**.

The label says "Approve again" in the stale cases. No page-supplied fingerprint is ever trusted.

### Publishing safety card

The top of **Channels** has a **Publishing safety** card:

- the current server-wide pause, with reason, actor and time, or "Pause state unavailable" if the
  server cannot be asked (the page never assumes publishing is allowed);
- **Pause all publishing** / **Resume all publishing**, visible only to an administrator. Pausing
  asks for a reason. The button calls `POST /api/publishing/pause`; a non-admin only sees the state;
- a count of approvals that need a fresh decision and items not approved yet;
- **Your recent publishing decisions**, the signed-in person's own allow/refuse audit from
  `GET /api/publishing/audit`;
- **Blocked attempts across all accounts**, administrator-only, from
  `GET /api/admin/publishing/rejections`;
- an explicit note that an upload already in flight may finish and that new sends stop.

The existing per-user **Pause all posting** control on Home is unchanged and separate from this
server-wide emergency pause.

## Compatibility and limits

- No server route, payload or stored field changed. The UI reads the existing channel library and
  audit records.
- The page cannot enable a channel for publishing, start an upload or approve automatically. It only
  records a person's explicit decision (or revokes it).
- Approving applies to every account currently bound to that channel, which is the server's default
  when no `account_id` is sent.
- The audit files are per user; the admin view contains only publishing fields and the owning user
  id, never other account data.
- In-process pause/audit locking is still the Phase 2.1 limitation: multi-process writers are not
  supported and were not verified.

## Tests and rollback

- `tests/test_channels.py`, `tests/test_channels_api.py`, `tests/test_publishing.py`,
  `tests/test_publishing_api.py` and `tests/test_publishing_hardening.py` pass unchanged.
- The full suite's pre-existing environmental failures are unchanged from the Phase 2 baseline; this
  phase adds no server code and no dependency.
- The page was syntax-checked with `node --check`, its HTML structure was checked, and the new
  render functions were exercised in Node with approved, stale, legacy, revoked, paused and
  unavailable-pause fixtures.
- Rollback is a `git revert` of the Phase 3 commit. There is no schema, data or configuration
  migration, so reverting restores the previous page and leaves all approvals, audit files and the
  pause file intact.
