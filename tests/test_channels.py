"""The five destination channels: permanent IDs, their own settings, account bindings, explicit content ownership,
and complete separation between users. Nothing here publishes anything; publishing stays disabled by default."""
import os
import sys
import tempfile
import time

os.environ["AISHA_DATA"] = tempfile.mkdtemp(prefix="pc-chan-")
os.environ["DATABASE_URL"] = ""
sys.path.insert(0, ".")
from studio import accounts, auth, channels, config, creators, ctx, db  # noqa: E402

db.init()
fails = []


def check(name, ok, extra=""):
    print(("PASS " if ok else "FAIL ") + name + (f"  {extra}" if extra and not ok else ""))
    ok or fails.append(name)


def refused(fn, *a, **k):
    try:
        fn(*a, **k)
    except ValueError:
        return True
    return False


a, _ = auth._create("chan-a@example.com", "A", password_hash="x")
b, _ = auth._create("chan-b@example.com", "B", password_hash="x")
ORDER = ["gaming", "gta6", "pubg", "films", "comedy"]
NAMES = {"gaming": "Gaming", "gta6": "GTA 6", "pubg": "PUBG", "films": "Films", "comedy": "Comedy & Trending"}

with ctx.as_user(a.id):
    before = creators.all_creators()
    got = channels.all_channels()
    check("five channels, in a fixed order", [c["id"] for c in got] == ORDER, str([c["id"] for c in got]))
    check("five different display names", [c["name"] for c in got] == [NAMES[x] for x in ORDER], str([c["name"] for c in got]))
    check("IDs are unique", len({c["id"] for c in got}) == 5)
    check("descriptions are set", all(c["description"].strip() for c in got))
    check("content rules are set", all(c["rules"]["categories"] for c in got))
    check("allowed formats are set", all(c["formats"] for c in got))
    check("schedules are set", all(c["schedule"]["times"] for c in got))
    check("daily limits are set", all(isinstance(c["daily_limit"], int) and c["daily_limit"] > 0 for c in got))
    check("publishing is off by default", all(c["publishing"] == {"enabled": False} for c in got))
    check("channel AI is off by default", all(c["ai"]["enabled"] is False for c in got))
    check("TikTok is not a primary destination", all("tiktok" not in c["platforms"] for c in got))
    check("no accounts are guessed", all(c["accounts"] == [] for c in got))
    check("no content is guessed", all(c["library"] == [] for c in got))
    check("no creators are assigned to a channel", before == creators.all_creators())
    check("GTA 6 is separate from PUBG", "pubg" in got[1]["rules"]["exclude_keywords"] and "gta" in got[2]["rules"]["exclude_keywords"])
    check("Films requires documented rights", got[3]["copyright"]["required"] is True)
    check("other channels use the standard rights rule", got[0]["copyright"]["required"] is False)

    # ---- editing one channel never touches the other four
    other_before = {c["id"]: c for c in got if c["id"] != "gta6"}
    ch = channels.update("gta6", {
        "description": "GTA 6 only: news, heists and map details.",
        "rules": {"categories": ["GTA 6", "Vice City"], "include_keywords": ["GTA 6", "heist"], "exclude_keywords": ["PUBG"]},
        "formats": ["short", "long"],
        "schedule": {"days": [0, 2, 4], "times": ["18:30", "21:00"], "timezone": "local"},
        "daily_limit": 2,
        "ai": {"enabled": True, "niche": "GTA 6 news", "tone": "hype", "topics": ["heists"], "avoid": ["PUBG"], "language": "en"},
    })
    check("an edit is saved", ch["description"].startswith("GTA 6 only") and ch["daily_limit"] == 2)
    check("formats are normalised", ch["formats"] == ["short", "long"])
    check("times are sorted and normalised", ch["schedule"]["times"] == ["18:30", "21:00"])
    check("the channel ID never changes", ch["id"] == "gta6")
    check("the other four are untouched", {c["id"]: c for c in channels.all_channels() if c["id"] != "gta6"} == other_before)
    channels.forget(a.id)
    again = channels.get("gta6")
    check("the edit survives a reload", again["description"].startswith("GTA 6 only") and again["daily_limit"] == 2)
    check("a bogus ID is refused", refused(channels.update, "not-a-channel", {"name": "X"}))
    check("a channel cannot be emptied of every format", refused(channels.update, "gta6", {"formats": []}))
    check("a blank name is refused", refused(channels.update, "gta6", {"name": "   "}))
    check("limits are clamped to 0–50", channels.update("gta6", {"daily_limit": 999})["daily_limit"] == 50)
    check("a missing channel is None, not an error", channels.get("not-a-channel") is None)

    # ---- account bindings: one destination per account, platform must be allowed
    accounts._put({"id": "acc_yt", "platform": "youtube", "name": "Main YouTube", "added": time.time()})
    accounts._put({"id": "acc_tt", "platform": "tiktok", "name": "TikTok", "added": time.time()})
    ch = channels.bind_account("gta6", "acc_yt")
    check("an account can be bound", [(x["account_id"], x["platform"]) for x in ch["accounts"]] == [("acc_yt", "youtube")])
    check("binding the same account twice is idempotent", len(channels.bind_account("gta6", "acc_yt")["accounts"]) == 1)
    check("one account cannot publish to two channels", refused(channels.bind_account, "pubg", "acc_yt"))
    check("a platform the channel does not allow is refused", refused(channels.bind_account, "gta6", "acc_tt"))
    check("an account that was never connected is refused", refused(channels.bind_account, "gta6", "acc_missing"))
    check("an unknown channel is refused", refused(channels.bind_account, "nope", "acc_yt"))
    check("another user's account cannot be bound", refused(channels.bind_account, "films", "acc_yt"))
    check("a platform cannot be removed while an account is bound to it", refused(channels.update, "gta6", {"platforms": ["instagram", "facebook"]}))

    # ---- explicit content ownership: no guessing, no silent moves
    check("content starts unassigned", channels.content_channel("clip", "clip-1") is None)
    item = channels.assign_content("clip", "clip-1", "gta6")
    check("content is assigned only when asked", item["channel"] == "gta6" and channels.content_channel("clip", "clip-1") == "gta6")
    check("the channel library shows it", [x["id"] for x in channels.get("gta6")["library"]] == ["clip-1"])
    check("content cannot be silently moved to another channel", refused(channels.assign_content, "clip", "clip-1", "pubg"))
    check("another channel cannot unassign it", refused(channels.unassign_content, "clip", "clip-1", "pubg"))
    check("it is still in its own channel", channels.content_channel("clip", "clip-1") == "gta6")
    check("unknown content kinds are refused", refused(channels.assign_content, "shirt", "x", "gaming"))
    check("unassigning removes it", channels.unassign_content("clip", "clip-1") and channels.content_channel("clip", "clip-1") is None)
    check("unassigned content stays unassigned", channels.content_channel("clip", "clip-1") is None)
    check("a clip key is stable across channels", channels.assign_content("clip", "job1/clip1", "gaming")["id"] == "job1/clip1")

    # ---- old/partial files are filled in, unknown fields and unknown channels survive
    f = config.user_dir(a.id) / "channels.json"
    f.write_text('{"gaming": {"description": "kept from an older file", "future_field": 7}, "future": {"id": "future"}}', encoding="utf-8")
    channels.forget(a.id)
    old = channels.get("gaming")
    check("a partial file keeps its saved fields", old["description"] == "kept from an older file")
    check("a partial file fills in the missing defaults", old["name"] == "Gaming" and old["formats"])
    check("unknown fields from a newer version are preserved", old.get("future_field") == 7)
    channels.update("gaming", {"daily_limit": 1})
    raw = __import__("json").loads(f.read_text(encoding="utf-8"))
    check("an unknown channel record is kept when writing", "future" in raw)
    channels.bind_account("gta6", "acc_yt")      # the partial file above replaced the saved bindings

with ctx.as_user(b.id):
    check("another user starts with fresh channels", channels.all_channels()[1]["accounts"] == [])
    check("another user sees no content", channels.get("gta6")["library"] == [])
    check("another user cannot see the first user's bindings", channels.bindings("gta6") == [])
    channels.update("gaming", {"description": "B's gaming channel"})
    # b has no account of their own: acc_yt belongs to a, so it must be refused too
    check("an account from another user is refused", refused(channels.bind_account, "comedy", "acc_yt"))
    check("B's own edit is saved", channels.get("gaming")["description"] == "B's gaming channel")

with ctx.as_user(a.id):
    check("A's channel is not changed by B", channels.get("gaming")["description"] == "kept from an older file")
    check("A's account binding is not visible to B", channels.bindings("gta6")[0]["account_id"] == "acc_yt")

print("\n" + ("FAILED: " + ", ".join(fails) if fails else "All channel checks passed."))
sys.exit(1 if fails else 0)
