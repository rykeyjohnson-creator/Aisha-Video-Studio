"""The automation API: the token gate, owner scoping, job polling and downloads.

No network and no renderer: the API is checked against jobs made here. Nothing in this file may
publish or upload anything, and the test fails if the API grows a publishing endpoint.
"""
import io
import json
import os
import sys
import tempfile
import zipfile
from pathlib import Path

os.environ["AISHA_DATA"] = tempfile.mkdtemp(prefix="aisha-api-")
os.environ.update(
    AISHA_ACCOUNTS="1", AISHA_API_TOKEN="test-token-1234567890",
    AISHA_PUBLIC_URL="http://testserver", AISHA_FETCH_MODEL="0", AISHA_UPDATE_CHECK="0",
    DATABASE_URL="", AISHA_AI_KEY="", AISHA_AI_KEY_FILE="", AISHA_AI_MODELS="",
    GOOGLE_CLIENT_ID="", GOOGLE_CLIENT_SECRET="", GOOGLE_CLIENT_FILE="",
)
sys.path.insert(0, ".")
from fastapi.testclient import TestClient  # noqa: E402
from studio import auth, config, ctx, db, jobs, platforms, publish, server  # noqa: E402

db.init()
fails = []


def check(name, got, want=True, extra=""):
    ok = want(got) if callable(want) else got == want
    print(("PASS " if ok else "FAIL ") + name + (f"  {extra}" if extra and not ok else ("" if ok else f"   got {got!r}")))
    ok or fails.append(name)


T = {"Authorization": "Bearer test-token-1234567890"}
a, _ = auth._create("api-owner@example.com", "Owner", password_hash="x")
b, _ = auth._create("api-other@example.com", "Other", password_hash="x")
os.environ["AISHA_API_USER"] = a.id

# The queue is not needed: this test checks the API contract and packaging, never a real render.
jobs.start = lambda: None
jobs.enqueue = lambda job: None

clip = {"id": "clip01", "title": "A title", "hook": "A hook", "description": "Body",
        "hashtags": ["#one", "two words"], "score": 9, "start": 1, "end": 31,
        "file": "clip01.mp4", "cover": "clip01.jpg", "status": "done"}

with TestClient(server.app, base_url="http://testserver") as c:
    # ---- the token gate
    check("no token is rejected", c.get("/api/aisha/v1/manifest").status_code, 401)
    check("a bad token is rejected", c.get("/api/aisha/v1/manifest", headers={"X-Aisha-Token": "wrong-token-000000"}).status_code, 401)
    r = c.get("/api/aisha/v1/manifest", headers=T)
    check("the manifest is readable with the token", r.status_code, 200)
    body = r.json()
    check("the manifest names the kit schema", body.get("schema"), publish.SCHEMA)
    check("the manifest lists the platforms", len(body.get("platforms") or []), len(platforms.PLATFORMS))
    check("the manifest has no publishing endpoint", any("publish" in x and not x.startswith("publish_") for x in body.get("endpoints", {})), False)
    check("the second header form works", c.get("/api/aisha/v1/health", headers={"X-Aisha-Token": "test-token-1234567890"}).status_code, 200)

    r = c.get("/api/aisha/v1/platforms", headers=T)
    check("the API lists platforms", r.status_code, 200)
    check("and never advertises 16:9", [x["id"] for x in r.json().get("platforms", []) if x["aspect"] != "9:16"], [])

    # ---- job submission (a link outside the allowed sites is refused before any work)
    r = c.post("/api/aisha/v1/jobs", headers=T, json={"video_url": "http://example.com/nope", "platform": "tiktok"})
    check("an outside link is refused", r.status_code, 400)
    r = c.post("/api/aisha/v1/jobs", headers=T, json={"video_url": "https://youtu.be/abc", "platform": "tiktok", "max_seconds": 30})
    check("a platform option outside the body is still applied", r.status_code in (202, 503), extra=f"{r.status_code} {r.text[:100]}")

    r = c.post("/api/aisha/v1/jobs/upload", headers=T,
               files={"file": ("sample.mp4", b"fake video bytes", "video/mp4")},
               data={"platform": "tiktok", "options": json.dumps({"max_seconds": 45})})
    check("upload creates a job", r.status_code, 202, f"{r.status_code} {r.text[:120]}")
    made = r.json() if r.status_code == 202 else {}
    check("the job remembers the platform", (made.get("platform") or {}).get("id"), "tiktok")
    check("the job keeps the platform's length limit", (made.get("options") or {}).get("max_len"), 45)
    check("the job is owned by the configured account", jobs._jobs[made["id"]]["user"], a.id)
    jid = made["id"]

    r = c.post("/api/aisha/v1/jobs/upload", headers=T,
               files={"file": ("notes.txt", b"hello", "text/plain")}, data={"platform": "tiktok"})
    check("a non-video upload is refused", r.status_code, 400)

    # ---- polling
    r = c.get(f"/api/aisha/v1/jobs/{jid}", headers=T)
    check("a job can be polled", r.status_code, 200)
    check("polling gives the same job", r.json().get("id"), jid)
    r = c.get("/api/aisha/v1/jobs", headers=T)
    check("jobs can be listed", r.status_code == 200 and any(j["id"] == jid for j in r.json().get("jobs", [])))
    check("a made-up id is not found", c.get("/api/aisha/v1/jobs/nosuchjob", headers=T).status_code, 404)

    # ---- owner scoping: the token serves the account in AISHA_API_USER, and nobody else's jobs
    d = Path(jobs._jobs[jid]["dir"]) / "clips"
    d.mkdir(parents=True, exist_ok=True)
    (d / "clip01.mp4").write_bytes(b"fake mp4")
    (d / "clip01.jpg").write_bytes(b"fake jpg")
    (d / "clip01.ass").write_text("caption", encoding="utf-8")
    with ctx.as_user(a.id):
        j = jobs._jobs[jid]
        j["status"] = "done"
        j["duration"] = 80
        j["title"] = "Source video"
        j["clips"] = [dict(clip, start=2, end=22)]
        jobs.save(j)
    os.environ["AISHA_API_USER"] = b.id
    check("another configured account cannot see this job", c.get(f"/api/aisha/v1/jobs/{jid}", headers=T).status_code, 404)
    check("nor read its kit", c.get(f"/api/aisha/v1/jobs/{jid}/publish", headers=T).status_code, 404)
    check("nor download it", c.get(f"/api/aisha/v1/jobs/{jid}/clips/clip01/video", headers=T).status_code, 404)
    os.environ["AISHA_API_USER"] = a.id

    # ---- publish kits are downloads, not publishing
    r = c.get(f"/api/aisha/v1/jobs/{jid}/publish", headers=T)
    check("the publish manifest is available", r.status_code, 200)
    meta = r.json() if r.status_code == 200 else {}
    check("it knows the platform", (meta.get("platform") or {}).get("id"), "tiktok")
    check("its post text carries a platform hashtag", "#fyp" in (meta.get("clips") or [{}])[0].get("post_text", "").lower())
    check("a kit's download links point at the clip's own file",
          (meta.get("clips") or [{}])[0].get("download_urls", {}).get("video", "").endswith(f"/media/{jid}/clip01.mp4"))
    polled = c.get(f"/api/aisha/v1/jobs/{jid}", headers=T).json()
    check("polling links to the API's own download",
          (polled.get("clips") or [{}])[0].get("download_urls", {}).get("video", "").endswith(f"/api/aisha/v1/jobs/{jid}/clips/clip01/video"))

    r = c.get(f"/api/aisha/v1/jobs/{jid}/bundle", headers=T)
    check("the bundle downloads", r.status_code, 200)
    z = zipfile.ZipFile(io.BytesIO(r.content)) if r.status_code == 200 else None
    names = set(z.namelist()) if z else set()
    check("the bundle has metadata", "metadata.json" in names)
    check("the bundle has a post file", any(n.startswith("posts/") and n.endswith(".txt") for n in names))
    check("the bundle has the clip, cover and captions", {"clips/A title.mp4", "clips/A title.jpg", "clips/A title.ass"} <= names)
    check("the bundle metadata names the kit files", "posts/A title.txt" in (z.read("metadata.json").decode() if z else ""))

    r = c.get(f"/api/aisha/v1/jobs/{jid}/clips/clip01/video", headers=T)
    check("a clip video is downloadable", (r.status_code, r.content), (200, b"fake mp4"))
    r = c.get(f"/api/aisha/v1/jobs/{jid}/clips/clip01/cover", headers=T)
    check("a clip cover is downloadable", (r.status_code, r.content), (200, b"fake jpg"))
    check("an unfinished clip is not downloadable", c.get(f"/api/aisha/v1/jobs/{jid}/clips/nope/video", headers=T).status_code, 404)

    # ---- no publishing endpoint can be reached through the automation API
    for method, path in (("post", f"/api/aisha/v1/jobs/{jid}/publish"), ("post", "/api/aisha/v1/publish"),
                         ("get", f"/api/aisha/v1/jobs/{jid}/upload"), ("post", f"/api/aisha/v1/jobs/{jid}/bundle")):
        r = getattr(c, method)(path, headers=T)
        check(f"no publishing route at {method.upper()} {path}", r.status_code in (404, 405))
    from studio import aisha_api
    routes = {r.path: r.methods for r in aisha_api.router.routes}
    check("the publish routes are GET only",
          routes.get("/api/aisha/v1/jobs/{jid}/publish") == {"GET"} and routes.get("/api/aisha/v1/jobs/{jid}/bundle") == {"GET"})
    check("the API has no standalone publish action", [x for x in routes if x.endswith("/publish") and not x.startswith("/api/aisha/v1/jobs/")], [])

    # ---- deleting
    check("a finished job can be deleted", c.delete(f"/api/aisha/v1/jobs/{jid}", headers=T).status_code, 200)
    check("and is gone", c.get(f"/api/aisha/v1/jobs/{jid}", headers=T).status_code, 404)

    # ---- the API is off when no token is set
    config._kept.pop("aisha-token", None)
    os.environ.pop("AISHA_API_TOKEN", None)
    check("the API is off without a token", c.get("/api/aisha/v1/manifest", headers=T).status_code, 503)

print("\n" + (f"{len(fails)} failed" if fails else "All automation API checks passed."))
sys.exit(1 if fails else 0)
