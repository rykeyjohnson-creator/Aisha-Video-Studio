"""Publish kits: a download, never an upload.

A kit carries the finished clips, their covers and captions, the post text and a metadata.json an
automation can read. It belongs to the person whose video it is: nobody else can see the manifest
or the ZIP, and making one never queues, approves or sends anything.
"""
import json
import os
import sys
import tempfile
import time
import zipfile

os.environ["AISHA_DATA"] = tempfile.mkdtemp(prefix="pc-kit-")
os.environ.update(DATABASE_URL="", AISHA_ACCOUNTS="1", AISHA_VERIFY_EMAIL="0",
                  AISHA_PUBLIC_URL="https://clips.example.com", AISHA_FETCH_MODEL="0", AISHA_UPDATE_CHECK="0",
                  GOOGLE_CLIENT_ID="", GOOGLE_CLIENT_SECRET="", GOOGLE_CLIENT_FILE="",
                  AISHA_AI_KEY="", AISHA_AI_KEY_FILE="", AISHA_AI_MODELS="")
sys.path.insert(0, ".")
from fastapi.testclient import TestClient  # noqa: E402
from studio import auth, ctx, db, jobs, publishing, publish, server  # noqa: E402

db.init()
fails = []


def check(name, ok, extra=""):
    print(("PASS " if ok else "FAIL ") + name + (f"  {extra}" if extra and not ok else ""))
    ok or fails.append(name)


BASE = "https://clips.example.com"
H = {"Origin": BASE}
a, _ = auth._create("kit-a@example.com", "A", password_hash="x")
b, _ = auth._create("kit-b@example.com", "B", password_hash="x")


def client(user):
    cl = TestClient(server.app, base_url=BASE, follow_redirects=False)
    cl.cookies.set(auth.COOKIE, auth.start_session(user.id))
    return cl


A, B = client(a), client(b)


def make_job(tag, clips=2, with_captions=True):
    with ctx.as_user(a.id):
        j = jobs.create({"type": "file", "path": "", "name": f"{tag}.mp4"}, {}, enqueue=False)
        d = jobs.job_dir(j["id"]) / "clips"
        d.mkdir(parents=True, exist_ok=True)
        j["title"] = f"Source {tag}"
        j["uploader"] = "Someone"
        j["duration"] = 60
        j["status"] = "done"
        j["clips"] = []
        for i in range(clips):
            cid = f"c{i + 1}"
            (d / f"{cid}.mp4").write_bytes(b"video " + cid.encode())
            (d / f"{cid}.jpg").write_bytes(b"cover " + cid.encode())
            if with_captions:
                (d / f"{cid}.ass").write_text("captions " + cid, encoding="utf-8")
            j["clips"].append({"id": cid, "status": "done", "file": f"{cid}.mp4", "cover": f"{cid}.jpg",
                               "start": 1.0 + i, "end": 9.0 + i, "score": 90 - i,
                               "title": "Same title",
                               "hook": "Watch this", "description": "A caption for the post.",
                               "hashtags": ["Gaming", "#gaming", "clips"]})
        jobs.save(j)
    return j


j = make_job("kit")

r = A.get(f"/api/publish/{j['id']}", headers=H)
check("the owner can read the manifest", r.status_code == 200, f"{r.status_code} {r.text[:120]}")
meta = r.json() if r.status_code == 200 else {}
check("the manifest uses the kit schema", meta.get("schema") == publish.SCHEMA)
check("it lists the finished clips", [c["id"] for c in meta.get("clips", [])] == ["c1", "c2"])
check("the post text carries the words and the hashtags",
      "Same title" in meta["clips"][0]["post_text"] and "#gaming" in meta["clips"][0]["post_text"].lower())
check("a hashtag written twice is kept once",
      meta["clips"][0]["hashtags"].count("Gaming") == 1, str(meta["clips"][0]["hashtags"]))
check("the download links point at this video's own files",
      meta["clips"][0]["download_urls"].get("video") == f"{BASE}/media/{j['id']}/c1.mp4")
check("the kit link is the local bundle route",
      meta["clips"][0]["download_urls"].get("kit") == f"{BASE}/api/publish/{j['id']}/bundle")

r = A.get(f"/api/publish/{j['id']}/bundle", headers=H)
check("the owner can download the bundle", r.status_code == 200, f"{r.status_code} {r.text[:120]}")
check("it is a ZIP", r.headers.get("content-type", "").startswith("application/zip"))
check("it is not cached by anyone", str(r.headers.get("cache-control", "")).startswith("private, no-store"))
z = zipfile.ZipFile(__import__("io").BytesIO(r.content)) if r.status_code == 200 else None
names = z.namelist() if z else []
check("the kit has metadata.json", "metadata.json" in names)
check("the kit has a README", "README.txt" in names)
check("the videos are named after their titles", "clips/Same title.mp4" in names, str(names))
check("two clips with the same title get different names",
      {"clips/Same title.mp4", "clips/Same title (2).mp4"} <= set(names), str(names))
check("the covers and captions travel with them",
      any(n.endswith(".jpg") for n in names) and any(n.endswith(".ass") for n in names), str(names))
check("the post text is a file of its own", any(n.startswith("posts/") and n.endswith(".txt") for n in names), str(names))
inner = json.loads(z.read("metadata.json")) if z else {}
check("the inner metadata matches the manifest", inner.get("schema") == publish.SCHEMA and len(inner.get("clips", [])) == 2)
check("every clip says where its kit files are",
      all(c.get("kit_files", {}).get("video", "").startswith("clips/") for c in inner.get("clips", [])))

# ---- ownership
r = B.get(f"/api/publish/{j['id']}", headers=H)
check("another person cannot read my manifest", r.status_code == 404, f"{r.status_code}")
r = B.get(f"/api/publish/{j['id']}/bundle", headers=H)
check("another person cannot download my kit", r.status_code == 404, f"{r.status_code}")
check("a made-up video is not found", A.get("/api/publish/nosuchjob", headers=H).status_code == 404)
check("a kit cannot be made by posting to it", A.post(f"/api/publish/{j['id']}/bundle", headers=H).status_code in (404, 405))

# ---- nothing is published by making a kit
with ctx.as_user(a.id):
    posts_before = len(publishing.read_audit(a.id))
r = A.get(f"/api/publish/{j['id']}/bundle", headers=H)
check("a kit download adds nothing to the publishing audit", len(publishing.read_audit(a.id)) == posts_before)
check("publishing is not paused or resumed by a kit", publishing.emergency().get("paused") is False)

# ---- a video with no finished clips
empty = make_job("empty", clips=0)
r = A.get(f"/api/publish/{empty['id']}", headers=H)
check("an unfinished video has an empty manifest", r.status_code == 200 and r.json().get("clips") == [])
r = A.get(f"/api/publish/{empty['id']}/bundle", headers=H)
check("and no bundle, with a plain reason", r.status_code == 400 and "finished" in r.text.lower(), f"{r.status_code} {r.text[:80]}")

# ---- a clip with no caption file still packs its video and cover
bare = make_job("bare", clips=1, with_captions=False)
r = A.get(f"/api/publish/{bare['id']}/bundle", headers=H)
check("a missing caption file does not break the kit", r.status_code == 200)
z = zipfile.ZipFile(__import__("io").BytesIO(r.content)) if r.status_code == 200 else None
names = z.namelist() if z else []
check("the video is still there", any(n.endswith(".mp4") for n in names), str(names))

# ---- long descriptions are cut to the platform's own limit
long = make_job("long", clips=1)
with ctx.as_user(a.id):
    long["clips"][0]["description"] = "x" * 3000
    jobs.save(long)
r = A.get(f"/api/publish/{long['id']}", headers=H)
text = r.json()["clips"][0]["post_text"] if r.status_code == 200 else ""
check("a long caption is cut to the platform limit", len(text) < 3000)

print("\n" + ("FAILED: " + ", ".join(fails) if fails else "All publish kit checks passed."))
sys.exit(1 if fails else 0)
