"""Publishing isolation over HTTP: the same gate for the manual route and admin actions.

A signed-in person cannot queue unassigned or unapproved content, cannot publish while the central
emergency pause is on, and cannot touch another person's post. Only an admin can flip the pause or
read the refusal summary. No platform is contacted: nothing here is due, and refused content never
reaches an upload function."""
import os
import sys
import tempfile
import time

os.environ["AISHA_DATA"] = tempfile.mkdtemp(prefix="pc-publish-api-")
os.environ.update(DATABASE_URL="", AISHA_ACCOUNTS="1", AISHA_VERIFY_EMAIL="0",
                  AISHA_PUBLIC_URL="https://clips.example.com", AISHA_FETCH_MODEL="0", AISHA_UPDATE_CHECK="0",
                  GOOGLE_CLIENT_ID="", GOOGLE_CLIENT_SECRET="", GOOGLE_CLIENT_FILE="",
                  AISHA_AI_KEY="", AISHA_AI_KEY_FILE="", AISHA_AI_MODELS="")
sys.path.insert(0, ".")
import sqlalchemy as sa  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from studio import accounts, auth, channels, ctx, db, jobs, publishing, server  # noqa: E402

db.init()
fails = []


def check(name, ok, extra=""):
    print(("PASS " if ok else "FAIL ") + name + (f"  {extra}" if extra and not ok else ""))
    ok or fails.append(name)


BASE = "https://clips.example.com"
H = {"Origin": BASE}
a, _ = auth._create("api-pub-a@example.com", "A", password_hash="x")
b, _ = auth._create("api-pub-b@example.com", "B", password_hash="x")
admin, _ = auth._create("api-pub-admin@example.com", "Admin", password_hash="x")
with db.engine.begin() as c:
    c.execute(db.users.update().where(db.users.c.id == admin.id).values(is_admin=True))


def client(user):
    cl = TestClient(server.app, base_url=BASE, follow_redirects=False)
    cl.cookies.set(auth.COOKIE, auth.start_session(user.id))
    return cl


A, B, ADMIN = client(a), client(b), client(admin)


def clip_job(tag):
    with ctx.as_user(a.id):
        j = jobs.create({"type": "file", "path": "", "name": f"{tag}.mp4"}, {}, enqueue=False)
        j["clips"] = [{"id": "clip1", "status": "done", "file": "clip1.mp4", "title": f"{tag} clip"}]
        j["status"] = "done"
        jobs.save(j)
        (jobs.job_dir(j["id"]) / "clips").mkdir(parents=True, exist_ok=True)
        (jobs.job_dir(j["id"]) / "clips" / "clip1.mp4").write_bytes(b"test " + tag.encode())
    return j, j["clips"][0]


def key(j, c):
    return f"{j['id']}/{c['id']}"


with ctx.as_user(a.id):
    accounts._put({"id": "acc_api", "platform": "youtube", "name": "API channel", "added": time.time()})

j, c = clip_job("http")
r = A.post("/api/posts", json={"job": j["id"], "clip": c["id"], "accounts": ["acc_api"], "now": True}, headers=H)
check("unassigned content cannot be queued", r.status_code == 400 and "assigned" in r.text.lower(), f"{r.status_code} {r.text[:120]}")
check("the refusal is audited", any(x.get("code") == "unassigned" and x.get("where") == "manual"
                                    for x in publishing.read_audit(a.id)))

check("assigning a clip is accepted", A.post("/api/channels/gta6/content", json={"kind": "clip", "id": key(j, c)}, headers=H).status_code == 200)
check("the channel can be enabled", A.put("/api/channels/gta6", json={"publishing": {"enabled": True}}, headers=H).status_code == 200)
r = A.post("/api/channels/gta6/accounts", json={"account_id": "acc_api"}, headers=H)
check("the account is bound", r.status_code == 200, f"{r.status_code} {r.text[:120]}")
r = A.post("/api/channels/gta6/content/approve",
           json={"kind": "clip", "id": key(j, c), "fingerprint": "deadbeef",
                 "approvals": [{"fingerprint": "deadbeef", "account": "acc_api"}]}, headers=H)
check("approval is recorded", r.status_code == 200 and r.json().get("approved_at"), f"{r.status_code} {r.text[:120]}")
check("the approval carries a server-made fingerprint",
      bool((r.json().get("approvals") or [{}])[0].get("fingerprint")) and
      (r.json().get("approvals") or [{}])[0].get("fingerprint") != "deadbeef")
check("an approval cannot be given to another channel",
      A.post("/api/channels/gaming/content/approve", json={"kind": "clip", "id": key(j, c)}, headers=H).status_code == 400)

at = time.time() + 3600
r = A.post("/api/posts", json={"job": j["id"], "clip": c["id"], "accounts": ["acc_api"], "at": at}, headers=H)
check("an assigned and approved clip can be queued", r.status_code == 200 and r.json().get("queued") == 1, f"{r.status_code} {r.text[:120]}")
rows = A.get("/api/schedule", params={"start": time.time() - 60, "end": time.time() + 7200}).json()["posts"]
pid = rows[0]["id"] if rows else ""
check("the post waits in the queue", bool(pid) and rows[0]["account"] == "acc_api")

check("a normal user cannot read the admin refusal summary", A.get("/api/admin/publishing/rejections").status_code == 404)
r = ADMIN.get("/api/admin/publishing/rejections")
check("an admin can read it", r.status_code == 200 and any(x.get("code") == "unassigned" for x in r.json()["items"]))
check("...and it carries no other personal data",
      r.status_code == 200 and all(set(x) <= {"t", "event", "code", "where", "job", "clip", "account",
                                             "platform", "title", "detail", "user"} for x in r.json()["items"]))

check("a normal user cannot pause publishing", A.post("/api/publishing/pause", json={"paused": True}, headers=H).status_code == 404)
r = ADMIN.post("/api/publishing/pause", json={"paused": True, "reason": "rights review"}, headers=H)
check("an admin can pause publishing", r.status_code == 200 and r.json()["paused"] is True, f"{r.status_code} {r.text[:120]}")
check("everyone can see the pause", A.get("/api/publishing/pause").json()["paused"] is True)
j2, c2 = clip_job("paused")
with ctx.as_user(a.id):
    channels.assign_content("clip", key(j2, c2), "gta6")
    publishing.approve_content("clip", key(j2, c2), "gta6", by=a.id)
r = A.post("/api/posts", json={"job": j2["id"], "clip": c2["id"], "accounts": ["acc_api"], "now": True}, headers=H)
check("the pause blocks the manual route", r.status_code == 400 and "paused" in r.text.lower(), f"{r.status_code} {r.text[:120]}")
check("the pause blocks the domain gate", publishing.emergency()["paused"] is True)
ADMIN.post("/api/publishing/pause", json={"paused": False}, headers=H)
check("an admin can resume", A.get("/api/publishing/pause").json()["paused"] is False)

# ---- cross-user actions
before_a = len(publishing.read_audit(a.id))
r = B.post(f"/api/posts/{pid}/retry", headers=H)
check("another person cannot retry my post", r.status_code == 400, f"{r.status_code} {r.text[:120]}")
check("my audit is untouched", len(publishing.read_audit(a.id)) == before_a)
rows_b = publishing.read_audit(b.id)
check("the actor's own audit records not_yours", rows_b and rows_b[-1]["code"] == "not_yours")
check("B's audit endpoint shows only B's events",
      B.get("/api/publishing/audit").json()["items"] and
      all(x.get("code") == "not_yours" for x in B.get("/api/publishing/audit").json()["items"]))
check("A's audit endpoint never shows B's event",
      all(x.get("code") != "not_yours" for x in A.get("/api/publishing/audit").json()["items"]))

# ---- approval can be taken away again
r = A.request("DELETE", "/api/channels/gta6/content/approve", json={"kind": "clip", "id": key(j2, c2)}, headers=H)
check("approval can be revoked", r.status_code == 200 and not r.json().get("approved_at"), f"{r.status_code} {r.text[:120]}")
r = A.post("/api/posts", json={"job": j2["id"], "clip": c2["id"], "accounts": ["acc_api"], "at": at}, headers=H)
check("revoked content cannot be queued", r.status_code == 400 and "approved" in r.text.lower(), f"{r.status_code} {r.text[:120]}")

print("\n" + ("FAILED: " + ", ".join(fails) if fails else "All publishing API checks passed."))
sys.exit(1 if fails else 0)
