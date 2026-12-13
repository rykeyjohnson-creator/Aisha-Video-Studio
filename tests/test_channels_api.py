"""The channel routes over HTTP: the signed-in user's five channels, edits, bindings and content assignment.
Cross-site writes are refused, unknown channels are 404, and a normal user never sees another user's bindings."""
import os
import sys
import tempfile
import time

os.environ["AISHA_DATA"] = tempfile.mkdtemp(prefix="pc-chan-api-")
os.environ.update(DATABASE_URL="", AISHA_ACCOUNTS="1", AISHA_PUBLIC_URL="https://clips.example.com",
                  AISHA_VERIFY_EMAIL="0", AISHA_FETCH_MODEL="0", AISHA_UPDATE_CHECK="0",
                  GOOGLE_CLIENT_ID="", GOOGLE_CLIENT_SECRET="", GOOGLE_CLIENT_FILE="",
                  AISHA_AI_KEY="", AISHA_AI_KEY_FILE="", AISHA_AI_MODELS="")
sys.path.insert(0, ".")
from fastapi.testclient import TestClient  # noqa: E402
from studio import accounts, auth, ctx, db, server  # noqa: E402

db.init()
fails = []


def check(name, ok, extra=""):
    print(("PASS " if ok else "FAIL ") + name + (f"  {extra}" if extra and not ok else ""))
    ok or fails.append(name)


BASE = "https://clips.example.com"
ORIGIN = {"Origin": BASE}
u, _ = auth._create("api-chan@example.com", "Api", password_hash="x")
cl = TestClient(server.app, base_url=BASE, follow_redirects=False)
cl.cookies.set(auth.COOKIE, auth.start_session(u.id))
anon = TestClient(server.app, base_url=BASE, follow_redirects=False)

r = cl.get("/api/channels")
check("the route lists five channels", r.status_code == 200 and [c["id"] for c in r.json()] == ["gaming", "gta6", "pubg", "films", "comedy"], f"{r.status_code} {r.text[:100]}")
check("a signed-out request is refused", anon.get("/api/channels").status_code == 401)
check("a channel can be read", cl.get("/api/channels/gta6").json()["name"] == "GTA 6")
check("an unknown channel is 404", cl.get("/api/channels/nope").status_code == 404)

r = cl.put("/api/channels/gta6", json={"description": "GTA 6 only", "daily_limit": 2}, headers=ORIGIN)
check("an edit is saved over HTTP", r.status_code == 200 and r.json()["description"] == "GTA 6 only" and r.json()["daily_limit"] == 2, f"{r.status_code} {r.text[:120]}")
check("the permanent ID cannot be changed", cl.put("/api/channels/gta6", json={"id": "pubg", "name": "Still GTA"}, headers=ORIGIN).json()["id"] == "gta6")
check("a cross-site edit is refused", cl.put("/api/channels/gta6", json={"description": "evil"}, headers={"Origin": "https://evil.example"}).status_code == 403)
check("an invalid edit is 400", cl.put("/api/channels/gta6", json={"formats": []}, headers=ORIGIN).status_code == 400)
check("an unknown channel cannot be edited", cl.put("/api/channels/nope", json={"name": "X"}, headers=ORIGIN).status_code == 404)

with ctx.as_user(u.id):
    accounts._put({"id": "api_acc_yt", "platform": "youtube", "name": "API YouTube", "added": time.time()})
    accounts._put({"id": "api_acc_ig", "platform": "instagram", "name": "API Instagram", "added": time.time()})
r = cl.post("/api/channels/gta6/accounts", json={"account_id": "api_acc_yt"}, headers=ORIGIN)
check("an account is bound over HTTP", r.status_code == 200 and r.json()["accounts"][0]["account_id"] == "api_acc_yt", f"{r.status_code} {r.text[:120]}")
check("one account cannot be bound to another channel", cl.post("/api/channels/pubg/accounts", json={"account_id": "api_acc_yt"}, headers=ORIGIN).status_code == 400)
check("an unknown account is 400", cl.post("/api/channels/gta6/accounts", json={"account_id": "missing"}, headers=ORIGIN).status_code == 400)
r = cl.delete("/api/channels/gta6/accounts/api_acc_yt", headers=ORIGIN)
check("an account is unbound over HTTP", r.status_code == 200 and r.json()["accounts"] == [])

r = cl.post("/api/channels/gta6/content", json={"kind": "clip", "id": "job9/clip2"}, headers=ORIGIN)
check("content is assigned over HTTP", r.status_code == 200 and r.json()["channel"] == "gta6", f"{r.status_code} {r.text[:120]}")
check("it appears in the channel library", [x["id"] for x in cl.get("/api/channels/gta6").json()["library"]] == ["job9/clip2"])
check("it cannot be assigned to a second channel", cl.post("/api/channels/pubg/content", json={"kind": "clip", "id": "job9/clip2"}, headers=ORIGIN).status_code == 400)
check("another channel cannot unassign it", cl.request("DELETE", "/api/channels/pubg/content", json={"kind": "clip", "id": "job9/clip2"}, headers=ORIGIN).status_code == 400)
check("it is still in its own channel", cl.get("/api/channels/gta6").json()["library"][0]["id"] == "job9/clip2")
r = cl.request("DELETE", "/api/channels/gta6/content", json={"kind": "clip", "id": "job9/clip2"}, headers=ORIGIN)
check("content is unassigned over HTTP", r.status_code == 200)
check("an unknown channel cannot take content", cl.post("/api/channels/nope/content", json={"kind": "clip", "id": "x"}, headers=ORIGIN).status_code == 404)

# a second user's client sees only their own channel files
u2, _ = auth._create("api-chan2@example.com", "Api2", password_hash="x")
cl2 = TestClient(server.app, base_url=BASE, follow_redirects=False)
cl2.cookies.set(auth.COOKIE, auth.start_session(u2.id))
check("another user sees no bindings", cl2.get("/api/channels/gta6").json()["accounts"] == [])
check("another user sees no library", cl2.get("/api/channels/gta6").json()["library"] == [])
check("the first user's edit is still theirs", cl.get("/api/channels/gta6").json()["description"] == "GTA 6 only")

print("\n" + ("FAILED: " + ", ".join(fails) if fails else "All channel API checks passed."))
sys.exit(1 if fails else 0)
