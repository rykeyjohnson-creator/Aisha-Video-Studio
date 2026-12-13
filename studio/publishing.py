"""Server-side publishing isolation.

Every social-media upload in Aisha Studio goes through this one gate. It does not trust the page, the
schedule or an older post's stored text: at the moment of sending it asks the same questions again.

A post may only go out when all of these are true, in this order:

1. the whole studio is not under the emergency publishing pause;
2. the post belongs to the signed-in person's own account;
3. its clip was explicitly assigned to one destination channel;
4. that channel has been explicitly enabled for publishing;
5. the destination account exists and is explicitly bound to that same channel;
6. the content was explicitly approved for that channel.

Anything else is refused with a short code and a plain message. Every refusal is written to the owner's
own audit file and shown in that person's notifications; an admin can read the refusal summary, but a
person never sees another person's events.

The state that makes this work lives with the rest of the user's data:

    users/<user>/channels.json           the five channels (Phase 1)
    users/<user>/channel-content.json    assignment and approval per piece of content
    users/<user>/publish-audit.jsonl     this person's structured allow/refuse events
    publishing-pause.json                the central emergency pause, for every user
"""
import json
import threading
import time
from pathlib import Path

from . import accounts, channels, config, ctx, jobs, notices

PAUSE_FILE = config.DATA_DIR / "publishing-pause.json"
AUDIT_NAME = "publish-audit.jsonl"
AUDIT_MAX_BYTES = 512 * 1024
AUDIT_KEEP_LINES = 500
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
    "not_found": "That post does not exist.",
}


class Denied(Exception):
    """A publishing attempt was refused. `code` is stable; `message` is for a person."""

    def __init__(self, code: str, message: str = ""):
        self.code = code
        self.message = message or CODES.get(code, "Publishing was refused.")
        super().__init__(self.message)


# ---------------------------------------------------------------- emergency pause
def emergency() -> dict:
    """The central pause: one switch for every user, every channel and every entry point."""
    try:
        raw = json.loads(PAUSE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = {}
    if not isinstance(raw, dict):
        raw = {}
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
    if not item or not item.get("approved_at"):
        raise Denied("unapproved", f"This clip has not been approved for {channel['name']}.")
    return channel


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
    _check_account(channel, str(post.get("account") or ""), account)
    item = channels.assignment("clip", key)
    if not item or not item.get("approved_at"):
        raise Denied("unapproved", f"This clip has not been approved for {channel['name']}.")
    return channel


# ---------------------------------------------------------------- audit
def _audit_path(uid: str = "") -> Path:
    return config.user_dir(uid or ctx.uid()) / AUDIT_NAME


def _clean(v, limit: int = 160):
    if v is None:
        return ""
    return str(v)[:limit]


def audit(event: str, *, code: str = "", where: str = "", job: str = "", clip: str = "", account: str = "",
          platform: str = "", title: str = "", detail: str = "") -> dict:
    """Append one structured event to the current person's own file. Never another person's file."""
    try:
        uid = ctx.uid()
    except Exception:  # noqa: BLE001 - no signed-in person: there is nobody to write about
        return {}
    row = {"t": round(time.time(), 3), "event": _clean(event, 20), "code": _clean(code, 40),
           "where": _clean(where, 30), "job": _clean(job, 80), "clip": _clean(clip, 80),
           "account": _clean(account, 80), "platform": _clean(platform, 20),
           "title": _clean(title, 120), "detail": _clean(detail, 300)}
    try:
        path = _audit_path(uid)
        path.parent.mkdir(parents=True, exist_ok=True)
        with _lock:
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
                tmp.replace(path)
    except OSError:
        pass        # an audit file that cannot be written must not change the decision
    return row


def record_rejection(post: dict, denied: Denied, where: str) -> None:
    """Log and notify for a post that was refused. The caller marks the post failed."""
    audit("reject", code=denied.code, where=where, job=post.get("job"), clip=post.get("clip"),
          account=post.get("account"), platform=post.get("platform"), title=post.get("title"),
          detail=denied.message)
    owner = post.get("user")
    if owner:
        try:
            notices.add(owner, "post", "Publishing blocked", denied.message,
                        ref=f"publish-deny:{post.get('id')}:{denied.code}")
        except Exception:  # noqa: BLE001
            pass


def record_request_rejection(job, clip, denied: Denied, where: str, account_id: str = "") -> None:
    """Log a refusal that happened while queueing or planning, before a post exists."""
    audit("reject", code=denied.code, where=where, job=(job or {}).get("id", ""),
          clip=(clip or {}).get("id", ""), account=account_id,
          title=(clip or {}).get("title") or (clip or {}).get("hook") or "", detail=denied.message)
    try:
        notices.add(ctx.uid(), "post", "Publishing blocked", denied.message,
                    ref=f"publish-deny:{where}:{(job or {}).get('id')}:{(clip or {}).get('id')}:{denied.code}")
    except Exception:  # noqa: BLE001
        pass


def record_allowed(post: dict, channel: dict, where: str) -> None:
    audit("allow", where=where, job=post.get("job"), clip=post.get("clip"), account=post.get("account"),
          platform=post.get("platform"), title=post.get("title"), detail=channel.get("name", ""))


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
