"""Server-side publishing isolation: the one gate every upload passes.

A post may only go out when its clip is assigned to a channel, that channel is enabled, the
destination account is bound to that same channel, the content is explicitly approved, and the
central emergency pause is off. Refusals are audited in the owner's own file and notified to the
owner only. Runs against the code with its own empty data folder; no network and no real account."""
import os
import sys
import tempfile
import time

os.environ["AISHA_DATA"] = tempfile.mkdtemp(prefix="pc-publish-")
os.environ["DATABASE_URL"] = ""
sys.path.insert(0, ".")
from studio import accounts, auth, channels, ctx, db, jobs, notices, planner, posting, publishing  # noqa: E402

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


a, _ = auth._create("pub-a@example.com", "A", password_hash="x")
b, _ = auth._create("pub-b@example.com", "B", password_hash="x")
stopped = []
real_thread = posting.threading.Thread
posting.threading.Thread = lambda *a, **k: type("T", (), {"start": lambda self: stopped.append(1)})()


def clip_job(tag):
    j = jobs.create({"type": "file", "path": "", "name": f"{tag}.mp4"}, {}, enqueue=False)
    j["clips"] = [{"id": "clip1", "status": "done", "file": "clip1.mp4", "title": f"{tag} clip"}]
    j["status"] = "done"
    jobs.save(j)
    (jobs.job_dir(j["id"]) / "clips").mkdir(parents=True, exist_ok=True)
    (jobs.job_dir(j["id"]) / "clips" / "clip1.mp4").write_bytes(b"test " + tag.encode())
    return j, j["clips"][0]


def key(j, c):
    return f"{j['id']}/{c['id']}"


def post_for(j, c, aid, **k):
    return {"id": f"p{time.time_ns()}", "user": a.id, "job": j["id"], "clip": c["id"], "account": aid,
            "account_name": "Test account", "platform": "youtube", "status": "scheduled",
            "due_at": time.time(), "title": "Test clip", "tries": 0, **k}


with ctx.as_user(a.id):
    accounts._put({"id": "acc_gta", "platform": "youtube", "name": "GTA channel", "added": time.time()})
    accounts._put({"id": "acc_gaming", "platform": "youtube", "name": "Gaming channel", "added": time.time()})
    j, c = clip_job("gta")
    p = post_for(j, c, "acc_gta")
    audits_at_start = len(publishing.read_audit(a.id))

    # ---- rule 1: unassigned content
    check("unassigned content is refused", code_of(publishing.check, p) == "unassigned")
    check("queueing refuses it too", code_of(publishing.check_content, j, c, "acc_gta") == "unassigned")
    channels.assign_content("clip", key(j, c), "gta6")
    check("assigned, but the channel is not enabled", code_of(publishing.check, p) == "channel_disabled")
    channels.update("gta6", {"publishing": {"enabled": True}})

    # ---- rule 2: the account must be bound to that channel
    check("an unbound account is refused", code_of(publishing.check, p) == "account_not_bound")
    channels.bind_account("gta6", "acc_gta")

    # ---- rule 4: explicit approval
    check("bound but unapproved content is refused", code_of(publishing.check, p) == "unapproved")
    check("approval for another channel is refused",
          code_of(publishing.approve_content, "clip", key(j, c), "gaming", a.id) == "value-error")
    item = publishing.approve_content("clip", key(j, c), "gta6", by=a.id)
    check("an approved clip passes", item.get("approved_at") and publishing.check(p)["name"] == "GTA 6")
    channels.revoke_approval("clip", key(j, c), "gta6")
    check("revoking approval closes the gate again", code_of(publishing.check, p) == "unapproved")
    publishing.approve_content("clip", key(j, c), "gta6", by=a.id)

    # ---- rule 3: a wrong-channel account (bound somewhere else) is not accepted
    j2, c2 = clip_job("second")
    channels.assign_content("clip", key(j2, c2), "gta6")
    publishing.approve_content("clip", key(j2, c2), "gta6", by=a.id)
    channels.update("gaming", {"publishing": {"enabled": True}})
    channels.bind_account("gaming", "acc_gaming")
    wrong = post_for(j2, c2, "acc_gaming")
    check("an account bound to another channel is refused", code_of(publishing.check, wrong) == "account_not_bound")

    # ---- rule 9: the central emergency pause blocks even a fully valid post
    publishing.set_emergency(True, "copyright review")
    check("the emergency pause refuses everything", code_of(publishing.check, p) == "emergency_pause")
    check("the pause is central, not per user",
          publishing.emergency()["paused"] is True and publishing.emergency()["reason"] == "copyright review")
    posting._dispatch(p)
    check("the queue obeys the pause", p["status"] == "failed" and p.get("denied") == "emergency_pause")
    publishing.set_emergency(False)
    check("turning it off allows publishing again", publishing.check(p)["id"] == "gta6")

    # ---- rejection handling: the post is stopped, audited, and only its owner is told
    before = len(publishing.read_audit(a.id))
    j3, c3 = clip_job("third")
    bad = post_for(j3, c3, "acc_gta")          # not assigned
    started = len(stopped)
    check("the queue refuses an unassigned post", posting._dispatch(bad) is False)
    check("...and never starts an upload", len(stopped) == started)
    check("...and marks it failed with the code", bad["status"] == "failed" and bad.get("denied") == "unassigned")
    rows = publishing.read_audit(a.id)
    check("...and writes a structured audit event",
          len(rows) == before + 1 and rows[-1]["event"] == "reject" and rows[-1]["code"] == "unassigned"
          and rows[-1]["job"] == j3["id"] and rows[-1]["where"] == "queue")
    with ctx.as_user(a.id):
        mine = notices.mine()["items"]
    with ctx.as_user(b.id):
        theirs = notices.mine()["items"]
    check("the owner is notified", any(n["title"] == "Publishing blocked" for n in mine))
    check("another person is not notified", not any(n["title"] == "Publishing blocked" for n in theirs))

    # the last gate also refuses before any upload function is called
    called = []
    real_upload = accounts.youtube_upload
    accounts.youtube_upload = lambda *x, **k: called.append(1)
    bad2 = post_for(j3, c3, "acc_gta")
    posting._post(bad2)
    accounts.youtube_upload = real_upload
    check("the send gate refuses before calling the platform", not called and bad2["status"] == "failed")

    # ---- retries cannot skip the gate
    channels.revoke_approval("clip", key(j, c), "gta6")
    failed = post_for(j, c, "acc_gta", status="failed")
    before = len(publishing.read_audit(a.id))
    # the post must be in this user's queue for retry to find it
    posting._posts.append(failed)
    try:
        posting.retry(failed["id"])
        retried = "allowed"
    except ValueError as e:
        retried = str(e)
    check("an unapproved retry is refused", failed["status"] == "failed" and "approved" in retried)
    check("...and the refusal is audited", len(publishing.read_audit(a.id)) == before + 1
          and publishing.read_audit(a.id)[-1]["where"] == "retry")
    publishing.approve_content("clip", key(j, c), "gta6", by=a.id)
    posting.retry(failed["id"])
    check("a fixed retry is allowed", failed["status"] == "scheduled" and failed["due_at"] <= time.time() + 1)

    # ---- every saved entry point ends in the same gate
    calls = []
    real_check = publishing.check
    publishing.check = lambda p, account=None: (calls.append(p["id"]), real_check(p, account))[1]
    j4, c4 = clip_job("fourth")
    channels.assign_content("clip", key(j4, c4), "gta6")
    publishing.approve_content("clip", key(j4, c4), "gta6", by=a.id)
    made = posting.enqueue(j4, c4, ["acc_gta"], now=True)
    check("manual/auto-post posts are queued", len(made) == 1)
    posting._dispatch(made[0])                    # manual / planner / auto-post / live
    posting.post_now(failed["id"])
    posting._dispatch(failed)                     # post-now
    posting._post(bad2)                           # direct send is gated too
    publishing.check = real_check
    check("queue, post-now and send all use the same gate",
          failed["id"] in calls and made[0]["id"] in calls and bad2["id"] in calls, str(calls))

    # ---- the planner refuses unassigned content before it writes the calendar
    j5, c5 = clip_job("plan")
    real_cands, real_local, real_ai = planner._candidates, planner._local_plan, planner.config.ai_ready
    planner._candidates = lambda creator_ids=None: [{"job": j5, "clip": c5, "creator": ""}]
    planner._local_plan = lambda cands, days, by_creator, accs, per_day: [
        {"job_id": j5["id"], "clip_id": c5["id"], "creator_id": "", "day": 0, "hour": 12, "minute": 0,
         "platforms": ["youtube"]}]
    planner.config.ai_ready = lambda: False
    try:
        planner.plan(time.time(), 1, None, ["acc_gta"], 1)
        planned = ""
    except ValueError as e:
        planned = str(e)
    finally:
        planner._candidates, planner._local_plan, planner.config.ai_ready = real_cands, real_local, real_ai
    check("the planner refuses unassigned content", "assigned" in planned.lower(), planned)

    # ---- a live recording's clip is a post like any other, and passes the same gate
    jl = jobs.create({"type": "file", "path": "", "name": "live.mp4"}, {}, enqueue=False, kind="live")
    jl["clips"] = [{"id": "clip1", "status": "done", "file": "clip1.mp4", "title": "Live clip"}]
    jl["status"] = "done"
    jobs.save(jl)
    pl = post_for(jl, jl["clips"][0], "acc_gta")
    check("the live workflow uses the same gate", posting._dispatch(pl) is False and pl.get("denied") == "unassigned")

    # ---- cross-user access is refused and audited in the actor's file, not the owner's
    with ctx.as_user(b.id):
        before_a, before_b = len(publishing.read_audit(a.id)), len(publishing.read_audit(b.id))
        try:
            posting.retry(failed["id"])
            cross = "allowed"
        except ValueError:
            cross = "refused"
        rows_b = publishing.read_audit(b.id)
    check("another person cannot retry my post", cross == "refused")
    check("my audit file is untouched", len(publishing.read_audit(a.id)) == before_a)
    check("the actor's audit says not_yours", len(rows_b) == before_b + 1 and rows_b[-1]["code"] == "not_yours")
    check("no other person's title or channel leaks into that event",
          not any(k in rows_b[-1].get("detail", "") for k in ("GTA 6", "Test clip")))

with ctx.as_user(b.id):
    jb, cb = clip_job("b-only")
    pb = post_for(jb, cb, "acc_gta")
    pb["user"] = b.id
    check("B's own unassigned post is refused as unassigned, not as not_yours",
          code_of(publishing.check, pb) == "unassigned")
    accounts._put({"id": "acc_b", "platform": "youtube", "name": "B channel", "added": time.time()})
    channels.assign_content("clip", key(jb, cb), "gaming")
    channels.update("gaming", {"publishing": {"enabled": True}})
    channels.bind_account("gaming", "acc_b")
    publishing.approve_content("clip", key(jb, cb), "gaming", by=b.id)
    check("B's valid post passes with B's own files", publishing.check({**pb, "account": "acc_b"})["id"] == "gaming")

posting.threading.Thread = real_thread
print("\n" + ("FAILED: " + ", ".join(fails) if fails else "All publishing-gate checks passed."))
sys.exit(1 if fails else 0)
