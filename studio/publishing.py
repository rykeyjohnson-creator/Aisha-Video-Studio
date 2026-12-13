"""Server-side publishing isolation.

Every social-media upload in Aisha Studio goes through this one gate. It does not trust the page, the
schedule or an older post's stored text: at the moment of sending it asks the same questions again.

A post may only go out when all of these are true, in this order:

1. the whole studio is not under the emergency publishing pause;
2. the post belongs to the signed-in person's own account;
3. its clip was explicitly assigned to one destination channel;
4. that channel has been explicitly enabled for publishing;
5. the destination account exists and is explicitly bound to that same channel;
6. the exact content and destination match an explicit approval fingerprint.

Anything else is refused with a short code and a plain message. Every refusal is written to the owner's
own audit file and shown in that person's notifications; an admin can read the refusal summary, but a
person never sees another person's events.

The state that makes this work lives with the rest of the user's data:

    users/<user>/channels.json           the five channels (Phase 1)
    users/<user>/channel-content.json    assignment, approval fingerprints and stale markers
    users/<user>/publish-audit.jsonl     this person's structured allow/refuse events
    publishing-pause.json                the central emergency pause, for every user
"""
import hashlib
import json
import sys
import threading
import time
from pathlib import Path

from . import accounts, channels, config, ctx, jobs, notices

PAUSE_FILE = config.DATA_DIR / "publishing-pause.json"
AUDIT_NAME = "publish-audit.jsonl"
AUDIT_MAX_BYTES = 512 * 1024
AUDIT_KEEP_LINES = 500
FINGERPRINT_VERSION = 1
_lock = threading.RLock()

CODES = {
    "emergency_pause": "Publishing is paused for the whole studio.",
    "not_yours": "That post belongs to a different account.",
    "content_missing": "The clip no longer exists or is not finished.",
    "unassigned": "This clip is not assigned to a destination channel.",
    "channel_disabled": "This channel is not enabled for publishing.",
    "account_missing": "That account was disconnected.",
    "account_not_bound": "That account is not bound to this clip's channel.",
    "unapproved": "This clip has not been approved for its channel.",
    "approval_stale": "This clip changed after it was approved. Approve it again.",
    "audit_unavailable": "Publishing was blocked because the audit log could not be written.",
    "not_found": "That post does not exist.",
}

_PAUSE_ALERT = {"key": None, "at": 0.0}
_LAST_AUDIT_ERROR: dict = {}
_AUDIT_RECENT: dict = {}
AUDIT_DEDUPE_SECONDS = 5.0


class Denied(Exception):
    """A publishing attempt was refused. `code` is stable; `message` is for a person."""

    def __init__(self, code: str, message: str = ""):
        self.code = code
        self.message = message or CODES.get(code, "Publishing was refused.")
        super().__init__(self.message)


# ---------------------------------------------------------------- canonical content fingerprints
def _canon(v):
    """A stable JSON shape: sorted keys, rounded numbers, no NaN/Infinity."""
    if isinstance(v, dict):
        return {str(k): _canon(x) for k, x in sorted(v.items(), key=lambda kv: str(kv[0]))}
    if isinstance(v, (list, tuple)):
        return [_canon(x) for x in v]
    if isinstance(v, float):
        if v != v or v in (float("inf"), float("-inf")):
            return None
        return round(v, 6)
    if isinstance(v, (str, int, bool)) or v is None:
        return v
    return str(v)


def _sha256_json(doc) -> str:
    raw = json.dumps(_canon(doc), ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                     allow_nan=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _media_path(job, clip) -> Path:
    name = Path(str((clip or {}).get("file") or "")).name
    if not name or not job or not job.get("dir"):
        raise Denied("content_missing")
    return Path(job["dir"]) / "clips" / name


def _media_sha256(path: Path) -> str:
    h = hashlib.sha256()
    try:
        with path.open("rb") as f:
            for block in iter(lambda: f.read(1024 * 1024), b""):
                h.update(block)
    except OSError:
        raise Denied("content_missing")
    return h.hexdigest()


def _bindings(channel: dict) -> list:
    return sorted([
        {"account_id": str(b.get("account_id") or ""), "platform": str(b.get("platform") or "").lower(),
         "name": str(b.get("name") or ""), "bound_at": b.get("bound_at")}
        for b in (channel.get("accounts") or []) if isinstance(b, dict) and b.get("account_id")
    ], key=lambda b: (b["account_id"], b["platform"], str(b["bound_at"])))


def _destination(channel: dict, account_id: str) -> dict:
    for b in channel.get("accounts") or []:
        if isinstance(b, dict) and b.get("account_id") == account_id:
            return {"account_id": account_id, "platform": str(b.get("platform") or "").lower(),
                    "name": str(b.get("name") or ""), "bound_at": b.get("bound_at")}
    raise Denied("account_not_bound")


def _channel_snapshot(channel: dict) -> dict:
    """The channel facts that decide what an approval means. `updated` changes on every channel edit."""
    keys = ("id", "name", "description", "rules", "formats", "platforms", "schedule", "daily_limit",
            "publishing", "copyright", "updated")
    return {k: channel.get(k) for k in keys}


def _clip_snapshot(job: dict, clip: dict) -> dict:
    render_keys = ("style", "layout", "template", "look", "captions", "hook", "draft",
                   "src_offset", "src_end", "hashtags_in_description", "fixed_description", "privacy")
    return {
        "id": clip.get("id"), "version": clip.get("version", 0),
        "file": _media_path(job, clip).name, "media_sha256": _media_sha256(_media_path(job, clip)),
        "title": clip.get("title") or "", "description": clip.get("description") or "",
        "hashtags": list(clip.get("hashtags") or []),
        "start": clip.get("start"), "end": clip.get("end"),
        "render": {k: clip.get(k) for k in render_keys if k in clip},
    }


def fingerprint(job: dict, clip: dict, channel: dict, account_id: str) -> str:
    """The exact approved content and destination, as a SHA-256 over canonical JSON.

    Recomputed on the server at approval time and again at publishing time. A caller can never supply it."""
    dest = _destination(channel, account_id)
    doc = {"v": FINGERPRINT_VERSION, "kind": "clip", "job": job.get("id"),
           "content": _clip_snapshot(job, clip), "channel": _channel_snapshot(channel),
           "bindings": _bindings(channel), "destination": dest}
    return _sha256_json(doc)


def generic_fingerprint(kind: str, content_id: str, channel: dict, account_id: str) -> str:
    """Fingerprint for assigned content that has no rendered clip (video, film, post...)."""
    dest = _destination(channel, account_id)
    doc = {"v": FINGERPRINT_VERSION, "kind": kind, "id": content_id,
           "channel": _channel_snapshot(channel), "bindings": _bindings(channel), "destination": dest}
    return _sha256_json(doc)


def _clip_content(content_id: str):
    jid, sep, cid = str(content_id or "").partition("/")
    if not sep or not jid or not cid:
        raise ValueError("That clip was not found.")
    job = jobs.get(jid)
    clip = next((c for c in job.get("clips", []) if c.get("id") == cid), None) if job else None
    if not job or not clip:
        raise ValueError("That clip was not found.")
    return job, clip


def approve_content(kind: str, content_id: str, channel_id: str, by: str = "", account_id: str = "") -> dict:
    """Approve exact content for every bound destination, or for one named account.

    The fingerprints are computed here from server-side data. A request body cannot supply one."""
    channel = channels.get(channel_id)
    if not channel:
        raise ValueError("There is no such channel.")
    job = clip = None
    if str(kind or "").lower() == "clip":
        job, clip = _clip_content(content_id)
        if clip.get("status") != "done":
            raise ValueError("Make the clip before approving it.")

    bound = [b for b in (channel.get("accounts") or []) if isinstance(b, dict) and b.get("account_id")]
    if account_id:
        chosen = [b for b in bound if b.get("account_id") == account_id]
        if not chosen:
            raise ValueError("Bind that account to this channel first.")
    else:
        chosen = bound
    if not chosen:
        raise ValueError("Bind at least one account to this channel before approving content.")

    approvals = []
    for b in chosen:
        aid = b["account_id"]
        acc = accounts.get(aid)
        if not acc or str(acc.get("platform") or "").lower() != str(b.get("platform") or "").lower():
            raise ValueError("That account is no longer connected to this channel.")
        try:
            fp = fingerprint(job, clip, channel, aid) if clip else generic_fingerprint(kind, content_id, channel, aid)
        except Denied as e:
            raise ValueError("The clip file is not ready yet." if e.code == "content_missing" else e.message)
        approvals.append({"fingerprint": fp, "account": aid,
                          "platform": str(b.get("platform") or "").lower(), "at": time.time()})
    return channels.approve_content(kind, content_id, channel_id, by=by, approvals=approvals)


def _approval(channel: dict, item, job, clip, account_id: str):
    if not item:
        raise Denied("unapproved", f"This clip has not been approved for {channel['name']}.")
    if item.get("stale_at"):
        raise Denied("approval_stale", f"This clip changed after it was approved for {channel['name']}. Approve it again.")
    if not item.get("approved_at") and not item.get("approvals"):
        raise Denied("unapproved", f"This clip has not been approved for {channel['name']}.")
    try:
        fp = fingerprint(job, clip, channel, account_id) if clip else ""
    except Denied:
        raise
    for a in item.get("approvals") or []:
        if isinstance(a, dict) and a.get("account") == account_id and a.get("fingerprint") == fp:
            return channel
    raise Denied("approval_stale", f"This clip changed after it was approved for {channel['name']}. Approve it again.")


# ---------------------------------------------------------------- emergency pause
def _pause_bad(exc: Exception) -> None:
    """An existing pause file that cannot be read must stop publishing, not silently allow it."""
    try:
        st = PAUSE_FILE.stat()
        key = (str(PAUSE_FILE), st.st_mtime, st.st_size)
    except OSError:
        key = (str(PAUSE_FILE), 0, 0)
    now = time.time()
    if _PAUSE_ALERT.get("key") == key and now - float(_PAUSE_ALERT.get("at") or 0) < 300:
        return
    _PAUSE_ALERT.update(key=key, at=now)
    print(f"  publishing pause file unreadable: {exc}", file=sys.stderr, flush=True)
    _notify_admins("Publishing pause unreadable",
                   "The central publishing pause file exists but could not be read. Publishing is stopped "
                   "until an administrator fixes it.", ref="publish-pause-unreadable")


def emergency() -> dict:
    """The central pause: one switch for every user, every channel and every entry point.

    A missing file on a fresh install means unpaused. An existing file that cannot be read fails closed."""
    if not PAUSE_FILE.exists():
        return {"paused": False, "reason": "", "by": "", "at": 0.0}
    try:
        raw = json.loads(PAUSE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        _pause_bad(e)
        return {"paused": True, "reason": "The publishing pause file could not be read; publishing is stopped "
                                           "until an administrator fixes it.", "by": "system", "at": time.time()}
    if not isinstance(raw, dict):
        _pause_bad(ValueError("pause file is not an object"))
        return {"paused": True, "reason": "The publishing pause file could not be read; publishing is stopped "
                                           "until an administrator fixes it.", "by": "system", "at": time.time()}
    try:
        at = float(raw.get("at") or 0)
    except (TypeError, ValueError):
        at = 0.0
    return {"paused": bool(raw.get("paused")), "reason": str(raw.get("reason") or "")[:300],
            "by": str(raw.get("by") or "")[:120], "at": at}


def set_emergency(paused: bool, reason: str = "", actor: str = "") -> dict:
    """Turn the central pause on or off. Only an admin route calls this."""
    state = {"paused": bool(paused), "reason": str(reason or "").strip()[:300],
             "by": str(actor or "")[:120], "at": time.time()}
    with _lock:
        PAUSE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = PAUSE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, indent=1), encoding="utf-8")
        try:
            tmp.chmod(0o600)
        except OSError:
            pass
        tmp.replace(PAUSE_FILE)
        _PAUSE_ALERT.update(key=None, at=0.0)
    title = "Publishing paused" if state["paused"] else "Publishing resumed"
    body = state["reason"] or ("An admin paused publishing for everyone." if state["paused"]
                               else "An admin allowed publishing again.")
    tell_everyone(title, body)
    audit("emergency_on" if state["paused"] else "emergency_off", where="admin",
          detail=state["reason"] or title)
    return state


def tell_everyone(title: str, body: str) -> None:
    """One notification per account, with no other person's data in it."""
    try:
        from . import auth
        for uid in auth.user_ids():
            try:
                notices.add(uid, "post", title, body, ref=f"publish-pause:{title}")
            except Exception:  # noqa: BLE001 - one bad row must not stop the others
                pass
    except Exception:  # noqa: BLE001 - no database (unit tests): the pause itself still works
        pass


# ---------------------------------------------------------------- the gate
def _content(job, clip):
    if not job or not clip:
        raise Denied("content_missing")
    key = f"{job['id']}/{clip['id']}"
    cid = channels.content_channel("clip", key)
    if not cid:
        raise Denied("unassigned")
    channel = channels.get(cid)
    if not channel:
        raise Denied("unassigned")
    return key, channel


def _check_account(channel: dict, account_id: str, account: dict = None) -> dict:
    acc = account or accounts.get(account_id)
    if not acc:
        raise Denied("account_missing")
    platform = str(acc.get("platform") or "").lower()
    bound = [b for b in channel.get("accounts", []) if b.get("account_id") == account_id]
    if not bound or str(bound[0].get("platform") or "").lower() != platform:
        raise Denied("account_not_bound")
    return acc


def check_content(job, clip, account_id: str, account: dict = None) -> dict:
    """The same checks used to queue and to plan, without a post record yet."""
    state = emergency()
    if state["paused"]:
        raise Denied("emergency_pause", "Publishing is paused for the whole studio" +
                     (f": {state['reason']}" if state["reason"] else "."))
    _key, channel = _content(job, clip)
    if not channel.get("publishing", {}).get("enabled"):
        raise Denied("channel_disabled", f"{channel['name']} is not enabled for publishing.")
    _check_account(channel, account_id, account)
    item = channels.assignment("clip", f"{job['id']}/{clip['id']}")
    return _approval(channel, item, job, clip, account_id)


def check(post: dict, account: dict = None) -> dict:
    """The gate a post must pass immediately before it is queued or sent. Returns its channel."""
    state = emergency()
    if state["paused"]:
        raise Denied("emergency_pause", "Publishing is paused for the whole studio" +
                     (f": {state['reason']}" if state["reason"] else "."))
    owner = post.get("user")
    if not owner or owner != ctx.uid():
        raise Denied("not_yours")
    job = jobs.get(post.get("job"))
    clip = next((c for c in job.get("clips", []) if c.get("id") == post.get("clip")), None) if job else None
    if not job or not clip or clip.get("status") not in ("done", "queued", "rendering"):
        # queued/rendering is allowed here: the send path waits for the new version to finish first
        raise Denied("content_missing")
    key, channel = _content(job, clip)
    if not channel.get("publishing", {}).get("enabled"):
        raise Denied("channel_disabled", f"{channel['name']} is not enabled for publishing.")
    account_id = str(post.get("account") or "")
    _check_account(channel, account_id, account)
    item = channels.assignment("clip", key)
    return _approval(channel, item, job, clip, account_id)


# ---------------------------------------------------------------- audit
def _audit_path(uid: str = "") -> Path:
    return config.user_dir(uid or ctx.uid()) / AUDIT_NAME


def _clean(v, limit: int = 160):
    if v is None:
        return ""
    return str(v)[:limit]


def _notify_admins(title: str, body: str, ref: str = "") -> None:
    """Safe, in-app notice to active administrators. No external service, no other user's data."""
    try:
        from . import auth
        for uid in auth.admin_ids():
            try:
                notices.add(uid, "post", title, body, ref=ref or None)
            except Exception:  # noqa: BLE001 - one bad row must not stop the others
                pass
    except Exception:  # noqa: BLE001 - no database: the application error below is still emitted
        pass


def last_audit_error() -> dict:
    """The most recent audit storage failure, for tests and support. Empty when none has happened."""
    return dict(_LAST_AUDIT_ERROR)


def audit(event: str, *, code: str = "", where: str = "", job: str = "", clip: str = "", account: str = "",
          platform: str = "", title: str = "", detail: str = "") -> dict:
    """Append one structured event to the current person's own file. Never another person's file.

    Returns the row on success and None on failure. A failure is loudly visible and sent to an admin; it is
    never reported as a recorded event."""
    try:
        uid = ctx.uid()
    except Exception:  # noqa: BLE001 - no signed-in person: there is nobody to write about
        return None
    row = {"t": round(time.time(), 3), "event": _clean(event, 20), "code": _clean(code, 40),
           "where": _clean(where, 30), "job": _clean(job, 80), "clip": _clean(clip, 80),
           "account": _clean(account, 80), "platform": _clean(platform, 20),
           "title": _clean(title, 120), "detail": _clean(detail, 300)}
    try:
        path = _audit_path(uid)
        path.parent.mkdir(parents=True, exist_ok=True)
        with _lock:
            if row["event"] == "reject":
                # The same refusal often reaches the gate from two places (queue and send). Record it once.
                key = (uid, row["event"], row["code"], row["where"], row["job"], row["clip"], row["account"])
                seen = _AUDIT_RECENT.get(key)
                if seen is not None and row["t"] - seen < AUDIT_DEDUPE_SECONDS:
                    return row
                _AUDIT_RECENT[key] = row["t"]
                if len(_AUDIT_RECENT) > 1000:
                    cutoff = row["t"] - AUDIT_DEDUPE_SECONDS
                    for k, t in list(_AUDIT_RECENT.items()):
                        if t < cutoff:
                            _AUDIT_RECENT.pop(k, None)
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            try:
                path.chmod(0o600)
            except OSError:
                pass
            if path.stat().st_size > AUDIT_MAX_BYTES:
                lines = path.read_text(encoding="utf-8", errors="replace").splitlines()[-AUDIT_KEEP_LINES:]
                tmp = path.with_suffix(".tmp")
                tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
                try:
                    tmp.chmod(0o600)
                except OSError:
                    pass
                tmp.replace(path)
    except OSError as e:
        _LAST_AUDIT_ERROR.clear()
        _LAST_AUDIT_ERROR.update({"t": round(time.time(), 3), "error": _clean(e, 300),
                                  "event": row["event"], "code": row["code"], "where": row["where"],
                                  "job": row["job"], "clip": row["clip"]})
        print(f"  publishing audit write failed: {e}", file=sys.stderr, flush=True)
        _notify_admins("Publishing audit failed",
                       "A publishing decision could not be written to the audit log. Publishing remains "
                       "blocked until an administrator fixes audit storage.",
                       ref=f"publish-audit-fail:{row['event']}:{row['where']}:{row['job']}:{row['clip']}:{row['code']}")
        return None
    return row


def _owner_notice(owner: str, denied: Denied, ref: str, recorded: bool) -> None:
    if not owner:
        return
    body = denied.message
    if not recorded:
        body += " The refusal was enforced, but it could not be written to the audit log."
    try:
        notices.add(owner, "post", "Publishing blocked", body, ref=ref)
    except Exception:  # noqa: BLE001
        pass


def record_rejection(post: dict, denied: Denied, where: str, write_audit: bool = True) -> bool:
    """Log and notify for a post that was refused. The caller marks the post failed."""
    row = audit("reject", code=denied.code, where=where, job=post.get("job"), clip=post.get("clip"),
                account=post.get("account"), platform=post.get("platform"), title=post.get("title"),
                detail=denied.message) if write_audit else None
    recorded = row is not None
    _owner_notice(post.get("user"), denied, f"publish-deny:{post.get('id')}:{denied.code}", recorded)
    return recorded


def record_request_rejection(job, clip, denied: Denied, where: str, account_id: str = "",
                             write_audit: bool = True) -> bool:
    """Log a refusal that happened while queueing, planning or checking an account."""
    row = audit("reject", code=denied.code, where=where, job=(job or {}).get("id", ""),
                clip=(clip or {}).get("id", ""), account=account_id,
                title=(clip or {}).get("title") or (clip or {}).get("hook") or "",
                detail=denied.message) if write_audit else None
    recorded = row is not None
    _owner_notice(ctx.uid_or_none(), denied,
                  f"publish-deny:{where}:{(job or {}).get('id')}:{(clip or {}).get('id')}:{account_id}:{denied.code}",
                  recorded)
    return recorded


def record_allowed(post: dict, channel: dict, where: str) -> bool:
    """Record an allowed send. Returns False when the audit log could not be written."""
    return audit("allow", where=where, job=post.get("job"), clip=post.get("clip"), account=post.get("account"),
                 platform=post.get("platform"), title=post.get("title"), detail=channel.get("name", "")) is not None


# ---------------------------------------------------------------- reading it back
def read_audit(uid: str, limit: int = 200) -> list:
    try:
        lines = _audit_path(uid).read_text(encoding="utf-8", errors="replace").splitlines()
    except (OSError, ValueError):
        return []
    out = []
    for line in lines[-max(1, min(2000, int(limit))):]:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            out.append(row)
    return out


def recent_rejections(limit: int = 200) -> list:
    """Admin view: refusals from every account, without exposing anything else about a person."""
    from . import auth
    out = []
    for uid in auth.user_ids():
        for row in read_audit(uid, 500):
            if row.get("event") == "reject":
                out.append({**row, "user": uid})
    out.sort(key=lambda r: r.get("t", 0), reverse=True)
    return out[:max(1, min(2000, int(limit)))]
