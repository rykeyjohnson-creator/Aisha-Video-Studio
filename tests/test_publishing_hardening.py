"""Phase 2.1 hardening: approval fingerprints, complete refusal auditing, fail-closed emergency pause.

Every check here runs in a throwaway data folder. Nothing contacts a social platform and no upload
function is given a real account: the tests prove the gate, the audit trail and the pause switch.
"""
import json
import os
import sys
import tempfile
import threading
import time
import types

os.environ["AISHA_DATA"] = tempfile.mkdtemp(prefix="pc-publish-hard-")
os.environ.update(DATABASE_URL="", AISHA_ACCOUNTS="1", AISHA_VERIFY_EMAIL="0",
                  AISHA_PUBLIC_URL="https://clips.example.com", AISHA_FETCH_MODEL="0", AISHA_UPDATE_CHECK="0",
                  GOOGLE_CLIENT_ID="", GOOGLE_CLIENT_SECRET="", GOOGLE_CLIENT_FILE="",
                  AISHA_AI_KEY="", AISHA_AI_KEY_FILE="", AISHA_AI_MODELS="")
sys.path.insert(0, ".")
from fastapi import HTTPException  # noqa: E402
import sqlalchemy as sa  # noqa: E402
from studio import accounts, auth, channels, ctx, db, jobs, notices, planner, posting, publishing, server  # noqa: E402

db.init()
fails = []


def check(name, ok, extra=""):
    print(("PASS " if ok else "FAIL ") + name + (f"  {extra}" if extra and not ok else ""))
    ok or fails.append(name)


def code_of(fn, *a, **k):
    try:
        fn(*a, **k)
    except publishing.Denied as e:
        return e.code
    except ValueError:
        return "value-error"
    return ""


a, _ = auth._create("hard-a@example.com", "A", password_hash="x")
b, _ = auth._create("hard-b@example.com", "B", password_hash="x")
admin, _ = auth._create("hard-admin@example.com", "Admin", password_hash="x")
with db.engine.begin() as c:
    c.execute(db.users.update().where(db.users.c.id == admin.id).values(is_admin=True))

real_threading = posting.threading
started = []


class FakeThread:
    def __init__(self, *args, **kwargs):
        self.args = args

    def start(self):
        started.append(1)


posting.threading = types.SimpleNamespace(Thread=FakeThread)


def clip_job(tag):
    j = jobs.create({"type": "file", "path": "", "name": f"{tag}.mp4"}, {}, enqueue=False)
    j["clips"] = [{"id": "clip1", "status": "done", "file": "clip1.mp4", "title": f"{tag} clip",
                   "start": 0.0, "end": 30.0, "hashtags": ["one"]}]
    j["status"] = "done"
    jobs.save(j)
    d = jobs.job_dir(j["id"]) / "clips"
    d.mkdir(parents=True, exist_ok=True)
    (d / "clip1.mp4").write_bytes(b"video " + tag.encode())
    return j, j["clips"][0]


def key(j, c):
    return f"{j['id']}/{c['id']}"


def post_for(j, c, aid="acc_yt", **k):
    return {"id": f"p{time.time_ns()}", "user": a.id, "job": j["id"], "clip": c["id"], "account": aid,
            "account_name": "Test account", "platform": "youtube", "status": "scheduled",
            "due_at": time.time(), "title": "Test clip", "tries": 0, **k}


def fresh(tag):
    j, c = clip_job(tag)
    with ctx.as_user(a.id):
        channels.assign_content("clip", key(j, c), "gta6")
        publishing.approve_content("clip", key(j, c), "gta6", by=a.id)
        assert publishing.check(post_for(j, c))["id"] == "gta6", "the test clip should start approved"
    return j, c


def audit_rows(uid, where="", code=""):
    return [r for r in publishing.read_audit(uid, 2000)
            if (not where or r.get("where") == where) and (not code or r.get("code") == code)]


with ctx.as_user(a.id):
    accounts._put({"id": "acc_yt", "platform": "youtube", "name": "YouTube A", "added": time.time()})
    accounts._put({"id": "acc_yt2", "platform": "youtube", "name": "YouTube A2", "added": time.time()})
    accounts._put({"id": "acc_ig", "platform": "instagram", "name": "Instagram A", "added": time.time()})
    channels.update("gta6", {"publishing": {"enabled": True}})
    channels.bind_account("gta6", "acc_yt")
    channels.bind_account("films", "acc_ig")

# 1. a caption (title) edit invalidates the approval
with ctx.as_user(a.id):
    j, c = fresh("caption")
    jobs.update_text(j["id"], c["id"], {"title": "Completely different title"})
    check("a title edit invalidates the approval", code_of(publishing.check, post_for(j, c)) == "approval_stale")
    check("...and the assignment says why", (channels.assignment("clip", key(j, c)) or {}).get("stale_reason")
          == "post_text_changed")
    publishing.approve_content("clip", key(j, c), "gta6", by=a.id)
    check("...and a fresh approval lets it through again", publishing.check(post_for(j, c))["id"] == "gta6")

# 2. replacing the rendered media invalidates the approval
with ctx.as_user(a.id):
    j, c = clip_job("media")
    channels.assign_content("clip", key(j, c), "gta6")
    publishing.approve_content("clip", key(j, c), "gta6", by=a.id)
    check("media replaced: starts approved", publishing.check(post_for(j, c))["id"] == "gta6")
    (jobs.job_dir(j["id"]) / "clips" / "clip1.mp4").write_bytes(b"a different video")
    check("replacing the video invalidates the approval", code_of(publishing.check, post_for(j, c)) == "approval_stale")

# 3. re-rendering invalidates the approval
with ctx.as_user(a.id):
    j, c = fresh("rerender")
    real_q = jobs._q
    jobs._q = types.SimpleNamespace(put=lambda *x: None)
    try:
        jobs.request_render(j["id"], c["id"], {})
    finally:
        jobs._q = real_q
    check("a re-render invalidates the approval", code_of(publishing.check, post_for(j, c)) == "approval_stale")

# 4. hashtag changes invalidate the approval
with ctx.as_user(a.id):
    j, c = fresh("hashtags")
    jobs.save_post_text(j, c, {"hashtags": ["two", "three"]})
    check("a hashtag change invalidates the approval", code_of(publishing.check, post_for(j, c)) == "approval_stale")

# 5. rebinding the channel to another account invalidates the approval
with ctx.as_user(a.id):
    j, c = fresh("rebind")
    channels.bind_account("gta6", "acc_yt2")
    check("rebinding an account invalidates the approval",
          code_of(publishing.check, post_for(j, c, "acc_yt")) == "approval_stale")
    check("...the new account needs its own approval too",
          code_of(publishing.check, post_for(j, c, "acc_yt2")) == "approval_stale")
    publishing.approve_content("clip", key(j, c), "gta6", by=a.id)
    check("...and a fresh approval covers both bound accounts",
          publishing.check(post_for(j, c, "acc_yt"))["id"] == "gta6"
          and publishing.check(post_for(j, c, "acc_yt2"))["id"] == "gta6")

# 6. channel settings and unbinding invalidate the approval
with ctx.as_user(a.id):
    j, c = fresh("settings")
    channels.update("gta6", {"description": "A newly worded channel description"})
    check("a channel settings change invalidates the approval",
          code_of(publishing.check, post_for(j, c)) == "approval_stale")
    publishing.approve_content("clip", key(j, c), "gta6", by=a.id)
    channels.unbind_account("gta6", "acc_yt2")
    check("unbinding an account invalidates the approval",
          code_of(publishing.check, post_for(j, c)) == "approval_stale")
    check("the unbound account is refused as unbound",
          code_of(publishing.check, post_for(j, c, "acc_yt2")) == "account_not_bound")

# 7. an old fingerprint can never authorize changed content, even if an approval looks fresh
with ctx.as_user(a.id):
    j, c = clip_job("oldfp")
    channels.assign_content("clip", key(j, c), "gta6")
    check("a bare approval without any fingerprint is refused",
          code_of(channels.approve_content, "clip", key(j, c), "gta6", a.id) == "value-error")
    publishing.approve_content("clip", key(j, c), "gta6", by=a.id)
    old = publishing.fingerprint(j, c, channels.get("gta6"), "acc_yt")
    jobs.update_text(j["id"], c["id"], {"description": "A materially different description"})
    # Simulate a bug or bypass that leaves an approval in place: the gate itself must still refuse it.
    fresh_job = jobs.get(j["id"])
    fresh_clip = next(x for x in fresh_job["clips"] if x["id"] == c["id"])
    channels.approve_content("clip", key(j, c), "gta6", by=a.id,
                             approvals=[{"fingerprint": old, "account": "acc_yt", "platform": "youtube"}])
    check("an old fingerprint cannot authorize changed content",
          code_of(publishing.check, post_for(fresh_job, fresh_clip)) == "approval_stale")
    # A Phase 2 style record (approved_at set, no fingerprints) must fail closed.
    data = channels._assignments()
    item = data["clip:" + key(j, c)]
    item.update(approved_at=time.time(), approved_by=a.id, approvals=[], stale_at=None)
    channels._write("channel-content.json", data)
    check("a legacy approval without a fingerprint fails closed",
          code_of(publishing.check, post_for(fresh_job, fresh_clip)) == "approval_stale")

# 8. planner refusals are audited, once
with ctx.as_user(a.id):
    j, c = clip_job("planner-audit")
    real_cands, real_local, real_ai = planner._candidates, planner._local_plan, planner.config.ai_ready
    planner._candidates = lambda creator_ids=None: [{"job": j, "clip": c, "creator": ""}]
    planner._local_plan = lambda cands, days, by_creator, accs, per_day: [
        {"job_id": j["id"], "clip_id": c["id"], "creator_id": "", "day": 0, "hour": 12, "minute": 0,
         "platforms": ["youtube"]}]
    planner.config.ai_ready = lambda: False
    try:
        try:
            planner.plan(time.time(), 1, None, ["acc_yt"], 1)
        except ValueError:
            pass
        rows = audit_rows(a.id, "planner", "unassigned")
        check("a planner refusal is audited", len(rows) == 1 and rows[0].get("job") == j["id"])
        try:
            planner.plan(time.time(), 1, None, ["acc_yt"], 1)
        except ValueError:
            pass
        check("the same planner refusal is not audited twice",
              len(audit_rows(a.id, "planner", "unassigned")) == 1)
    finally:
        planner._candidates, planner._local_plan, planner.config.ai_ready = real_cands, real_local, real_ai

# 9. unknown and foreign account ids are audited on the manual route
with ctx.as_user(b.id):
    accounts._put({"id": "acc_b_private", "platform": "youtube", "name": "B private", "added": time.time()})
with ctx.as_user(a.id):
    j, c = clip_job("accounts-audit")
    before_posts = len(posting._posts)
    try:
        server.add_posts({"job": j["id"], "clip": c["id"],
                          "accounts": ["acc_b_private", "no_such_account"], "now": True})
        refused = ""
    except HTTPException as e:
        refused = str(e.detail)
    rows = audit_rows(a.id, "manual", "account_missing")
    seen = {r.get("account") for r in rows}
    check("an unknown or foreign account is refused", "not found" in refused.lower())
    check("...the foreign account id is audited", "acc_b_private" in seen)
    check("...the unknown account id is audited", "no_such_account" in seen)
    check("...nothing was queued", len(posting._posts) == before_posts)

# 10. audit storage failure is visible and publishing is refused, not silently allowed
with ctx.as_user(a.id):
    j, c = fresh("audit-fail")
    p = post_for(j, c)
    real_path = publishing._audit_path
    publishing._audit_path = lambda uid="": __import__("pathlib").Path("/proc/self/no-such-dir/publish-audit.jsonl")
    publishing._LAST_AUDIT_ERROR.clear()
    calls = []
    real_upload = accounts.youtube_upload
    accounts.youtube_upload = lambda *x, **k: calls.append(1)
    before_threads = len(started)
    try:
        recorded = publishing.record_rejection(p, publishing.Denied("unassigned"), "failure-test")
        check("an audit write failure is reported, not hidden", recorded is False and publishing.last_audit_error())
        sent = posting._dispatch(p)
        check("...publishing stays denied when the audit cannot be written", sent is False and len(started) == before_threads)
        check("...the post says auditing failed", p.get("denied") == "audit_unavailable" and p.get("audit_recorded") is False)
        check("...no upload function was called", not calls)
    finally:
        publishing._audit_path = real_path
        publishing._LAST_AUDIT_ERROR.clear()
        accounts.youtube_upload = real_upload

# 10b. audit trimming keeps the newest event and the file stays private
with ctx.as_user(a.id):
    real_max = publishing.AUDIT_MAX_BYTES
    publishing.AUDIT_MAX_BYTES = 200
    try:
        for n in range(6):
            publishing.audit("reject", code=f"trim-{n}", where="trim")
    finally:
        publishing.AUDIT_MAX_BYTES = real_max
    path = publishing._audit_path(a.id)
    check("the audit file stays private while trimming", (path.stat().st_mode & 0o777) == 0o600)
    check("trimming keeps the newest audit event", any(r.get("code") == "trim-5" for r in publishing.read_audit(a.id, 2000)))

# 11. an existing corrupt pause file fails closed and tells an admin
with ctx.as_user(a.id):
    j, c = fresh("pause-corrupt")
    p = post_for(j, c)
    publishing.PAUSE_FILE.write_text("{this is not json", encoding="utf-8")
    state = publishing.emergency()
    check("a corrupt pause file means paused", state.get("paused") is True)
    check("...with the stable emergency_pause code", code_of(publishing.check, p) == "emergency_pause")
    with ctx.as_user(admin.id):
        titles = [n.get("title") for n in notices.mine()["items"]]
    check("...and an administrator is told", "Publishing pause unreadable" in titles)
    publishing.set_emergency(False)
    check("an admin can clear the corrupt state by writing a valid pause file",
          publishing.emergency()["paused"] is False)
    check("the pause file stays private", (publishing.PAUSE_FILE.stat().st_mode & 0o777) == 0o600)

# 12. pause flips and publishing checks run concurrently without corrupt reads or crashes
with ctx.as_user(a.id):
    j, c = fresh("pause-race")
    p = post_for(j, c)
    real_tell = publishing.tell_everyone
    publishing.tell_everyone = lambda *x, **k: None
    errors = []

    def worker(i):
        ctx.set_uid(a.id)
        try:
            for n in range(12):
                if i % 2 == 0:
                    publishing.set_emergency(bool((i + n) % 3 == 0), "race test")
                else:
                    state = publishing.emergency()
                    assert isinstance(state.get("paused"), bool)
                    try:
                        publishing.check(p)
                    except publishing.Denied:
                        pass
        except Exception as e:  # noqa: BLE001 - any exception is the failure
            errors.append(repr(e))

    try:
        threads = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(20)
        check("concurrent pause flips and checks do not crash", not errors, str(errors[:2]))
        check("...and every reader saw a complete state", all(t.is_alive() is False for t in threads))
    finally:
        publishing.set_emergency(False)
        publishing.tell_everyone = real_tell
    check("the pause ends in a known, complete state", publishing.emergency()["paused"] is False)

# 13. existing cross-user and cross-channel isolation still holds
with ctx.as_user(a.id):
    j, c = fresh("isolation")
    theirs = post_for(j, c)
    theirs["user"] = b.id
    check("another person's post is refused as not_yours", code_of(publishing.check, theirs) == "not_yours")
    check("an account bound to another channel is refused",
          code_of(publishing.check, post_for(j, c, "acc_ig")) == "account_not_bound")
    check("approval through another channel is refused",
          code_of(publishing.approve_content, "clip", key(j, c), "films", a.id) == "value-error")
with ctx.as_user(b.id):
    check("another person cannot approve my clip",
          code_of(publishing.approve_content, "clip", key(j, c), "gta6", b.id) == "value-error")

posting.threading = real_threading
print("\n" + ("FAILED: " + ", ".join(fails) if fails else "All Phase 2.1 hardening checks passed."))
sys.exit(1 if fails else 0)
