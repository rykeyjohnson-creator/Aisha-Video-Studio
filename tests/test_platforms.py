"""Platform presets: what they promise, and what they must never promise.

Every preset has to name a template this build already has, stay inside the renderer's vertical
9:16 output, and pass its options through the same cleaning the job queue uses. An unknown name,
and the landscape-only X/Twitter name, must fall back to the plain vertical preset rather than
fail or claim a format this renderer cannot make.
"""
import os
import sys
import tempfile

os.environ["AISHA_DATA"] = tempfile.mkdtemp(prefix="pc-platforms-")
os.environ.update(DATABASE_URL="", AISHA_ACCOUNTS="1", AISHA_VERIFY_EMAIL="0",
                  AISHA_PUBLIC_URL="https://clips.example.com", AISHA_FETCH_MODEL="0", AISHA_UPDATE_CHECK="0",
                  GOOGLE_CLIENT_ID="", GOOGLE_CLIENT_SECRET="", GOOGLE_CLIENT_FILE="",
                  AISHA_AI_KEY="", AISHA_AI_KEY_FILE="", AISHA_AI_MODELS="")
sys.path.insert(0, ".")
from fastapi.testclient import TestClient  # noqa: E402
from studio import auth, db, jobs, platforms, publish, server, templates  # noqa: E402

db.init()
fails = []


def check(name, got, want=True):
    ok = want(got) if callable(want) else got == want
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"   got {got!r}"))
    ok or fails.append(name)


# ---- every preset can actually be rendered and is honest about its shape
builtin_ids = {t["id"] for t in templates.BUILTIN}
for p in platforms.PLATFORMS.values():
    check(f"{p.id}: uses an existing template", p.template in builtin_ids)
    check(f"{p.id}: is vertical 9:16", (p.aspect, p.out_w, p.out_h), ("9:16", 1080, 1920))
    check(f"{p.id}: has a sane length range", 5 <= p.min_len < p.max_len)
    check(f"{p.id}: does not promise more than the queue allows", 1 <= p.max_clips <= 20)

check("the same preset is not listed twice", len({p.public()["id"] for p in platforms.PLATFORMS.values()}),
      len(platforms.PLATFORMS))
check("no preset claims a landscape format", all(p.aspect == "9:16" for p in platforms.PLATFORMS.values()))

# ---- names and aliases
check("tiktok aliases resolve", platforms.get("TikTok").id, "tiktok")
check("instagram resolves to reels", platforms.get("instagram").id, "reels")
check("youtube resolves to shorts", platforms.get("youtube").id, "shorts")
check("x/twitter safely falls back to vertical", platforms.get("x").id, "vertical")
check("an unknown name safely falls back to vertical", platforms.get("myspace").id, "vertical")
check("an empty name safely falls back to vertical", platforms.get("").id, "vertical")

# ---- options are mapped to the local job queue
opts = platforms.options_for("tiktok")
check("tiktok maps to the hype template", (opts["style"], opts["template"]), ("hype", "b-hype"))
check("tiktok keeps its own default length", (opts["min_len"], opts["max_len"]), (15, 90))
check("the options pass the same cleaning the queue uses", jobs.clean_options(opts), opts)
check("shorts never gets a longer limit than it allows",
      platforms.options_for("shorts", {"max_seconds": 500})["max_len"], 60)
check("a caller cannot raise the clip count past the preset",
      platforms.options_for("shorts", {"max_clips": 99})["max_clips"], 6)
check("a caller may ask for fewer clips",
      platforms.options_for("shorts", {"clip_count": 2})["max_clips"], 2)
check("a short clip count of zero is refused safely",
      platforms.options_for("shorts", {"max_clips": 0})["max_clips"], 1)
check("a caller cannot swap in an unknown caption style",
      platforms.options_for("tiktok", {"style": "neon"})["style"], "hype")
check("a caller may choose a known style",
      platforms.options_for("tiktok", {"caption_style": "clean"})["style"], "clean")
check("a caller cannot swap in an unknown layout",
      platforms.options_for("douyin", {"layout": "spiral"})["layout"], "blur")
check("bad numbers do not crash the preset",
      platforms.options_for("reels", {"max_seconds": "lots", "max_clips": float("inf")})["max_len"], 90)
check("unknown option keys are not passed through",
      "not_a_setting" in platforms.options_for("reels", {"not_a_setting": 1}), False)
check("the template can be read without building options",
      platforms.template_for("xiaohongshu"), "b-clean")

# ---- kits describe the platform the video was made for
job = {"id": "job12345", "clips": [], "source": {}, "platform": "tiktok"}
check("a kit uses the video's platform", publish.platform_for(job).id, "tiktok")
check("a kit without a platform is plain vertical", publish.platform_for({}).id, "vertical")
check("an unknown platform does not break a kit", publish.platform_for({"platform": "myspace"}).id, "vertical")

# ---- over HTTP
a, _ = auth._create("plats@example.com", "P", password_hash="x")
cl = TestClient(server.app, base_url="https://clips.example.com", follow_redirects=False)
cl.cookies.set(auth.COOKIE, auth.start_session(a.id))
r = cl.get("/api/platforms", headers={"Origin": "https://clips.example.com"})
check("the platforms route answers", r.status_code, 200)
body = r.json() if r.status_code == 200 else {}
rows = body.get("platforms") or []
check("it lists every preset", len(rows), len(platforms.PLATFORMS))
check("it names its default", body.get("default"), "vertical")
check("each row carries its template and limits",
      all({"id", "template", "aspect", "min_seconds", "max_seconds", "description_max"} <= set(x) for x in rows))
check("it never advertises 16:9", [x["id"] for x in rows if x["aspect"] != "9:16"], [])

print("\n" + (f"{len(fails)} failed" if fails else "All platform preset checks passed."))
sys.exit(1 if fails else 0)
