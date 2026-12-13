"""The five destination channels: Gaming, GTA 6, PUBG, Films, Comedy & Trending.

A channel is a place content is published to, not a streamer or a source. Every user gets the same five permanent
IDs; each user's channel settings, account bindings and content assignments live in their own folder:

    users/<user>/channels.json           the five channel records
    users/<user>/channel-content.json    which content was explicitly put in which channel

Nothing here guesses: a creator is never assigned to a channel automatically, and an existing clip is never moved
into one. Until a person explicitly assigns content, it stays unassigned and cannot be published (the publishing
path checks that in Phase 2). No SQL migration is needed; the files are optional and are created on first use, so an
existing user's data is untouched.
"""
import copy
import json
import re
import threading
import time
from pathlib import Path

from . import accounts, config, ctx

ORDER = ("gaming", "gta6", "pubg", "films", "comedy")

PLATFORMS = ("youtube", "instagram", "facebook", "tiktok")
PRIMARY_PLATFORMS = ("youtube", "instagram", "facebook")   # TikTok is optional and off unless added by hand
FORMATS = ("short", "long", "live", "highlight", "trailer", "review", "meme")
KINDS = ("video", "clip", "live", "film", "post")

CHANNELS = {
    "gaming": {
        "name": "Gaming",
        "description": "Gameplay, esports and streamer moments for a general gaming audience.",
        "rules": {"categories": ["gaming", "esports", "streamer"],
                  "include_keywords": ["gameplay", "clutch", "ranked", "streamer"],
                  "exclude_keywords": []},
        "formats": ["short", "long", "live", "highlight"],
        "platforms": list(PRIMARY_PLATFORMS),
        "schedule": {"days": [0, 1, 2, 3, 4, 5, 6], "times": ["18:00"], "timezone": "local"},
        "daily_limit": 5,
        "ai": {"niche": "Gaming", "tone": "energetic and sharp",
               "topics": ["gameplay highlights", "clutch plays", "streamer reactions"],
               "avoid": ["unrelated films", "PUBG-only stories"], "language": "en"},
        "copyright": {"required": False, "policy": "standard"},
    },
    "gta6": {
        "name": "GTA 6",
        "description": "GTA 6 news, gameplay, heists, map details and community moments. GTA 6 only.",
        "rules": {"categories": ["gta6", "gta", "rockstar"],
                  "include_keywords": ["GTA 6", "GTA VI", "Rockstar", "Vice City", "heist"],
                  "exclude_keywords": ["PUBG", "Battlegrounds"]},
        "formats": ["short", "long", "live", "highlight"],
        "platforms": list(PRIMARY_PLATFORMS),
        "schedule": {"days": [0, 1, 2, 3, 4, 5, 6], "times": ["19:00"], "timezone": "local"},
        "daily_limit": 4,
        "ai": {"niche": "GTA 6", "tone": "hype, informed and precise",
               "topics": ["GTA 6 news", "heists", "map details", "character moments"],
               "avoid": ["PUBG", "generic gaming", "other Rockstar games unless linked to GTA 6"], "language": "en"},
        "copyright": {"required": False, "policy": "standard"},
    },
    "pubg": {
        "name": "PUBG",
        "description": "PUBG: Battlegrounds gameplay, wins, fails and update news. PUBG only.",
        "rules": {"categories": ["pubg", "battlegrounds"],
                  "include_keywords": ["PUBG", "Battlegrounds", "chicken dinner", "Erangel", "Miramar"],
                  "exclude_keywords": ["GTA", "Grand Theft Auto"]},
        "formats": ["short", "long", "live", "highlight"],
        "platforms": list(PRIMARY_PLATFORMS),
        "schedule": {"days": [0, 1, 2, 3, 4, 5, 6], "times": ["20:00"], "timezone": "local"},
        "daily_limit": 4,
        "ai": {"niche": "PUBG", "tone": "tense, tactical and celebratory",
               "topics": ["chicken dinners", "clutch fights", "rotations", "PUBG updates"],
               "avoid": ["GTA 6", "other battle royales unless compared with PUBG"], "language": "en"},
        "copyright": {"required": False, "policy": "standard"},
    },
    "films": {
        "name": "Films",
        "description": "Film scenes, trailers, reviews and cinema stories. Rights must be documented first.",
        "rules": {"categories": ["film", "movie", "cinema"],
                  "include_keywords": ["film", "movie", "trailer", "cinema", "review"],
                  "exclude_keywords": ["gameplay", "streamer clip"]},
        "formats": ["short", "long", "trailer", "review"],
        "platforms": list(PRIMARY_PLATFORMS),
        "schedule": {"days": [0, 1, 2, 3, 4, 5, 6], "times": ["21:00"], "timezone": "local"},
        "daily_limit": 3,
        "ai": {"niche": "Films", "tone": "cinematic and thoughtful",
               "topics": ["trailers", "scene breakdowns", "reviews", "cinema news"],
               "avoid": ["gaming clips", "unlicensed full scenes"], "language": "en"},
        "copyright": {"required": True, "policy": "documented authorization or legal basis required"},
    },
    "comedy": {
        "name": "Comedy & Trending",
        "description": "Comedy, memes and trends that fit the channel's own voice.",
        "rules": {"categories": ["comedy", "trending", "meme"],
                  "include_keywords": ["funny", "comedy", "meme", "trend"],
                  "exclude_keywords": ["GTA 6 only", "PUBG only", "film review"]},
        "formats": ["short", "long", "meme"],
        "platforms": list(PRIMARY_PLATFORMS),
        "schedule": {"days": [0, 1, 2, 3, 4, 5, 6], "times": ["12:00", "19:00"], "timezone": "local"},
        "daily_limit": 6,
        "ai": {"niche": "Comedy & Trending", "tone": "funny, quick and human",
               "topics": ["internet trends", "memes", "reaction comedy", "everyday humour"],
               "avoid": ["GTA 6-only news", "PUBG-only gameplay", "film reviews"], "language": "en"},
        "copyright": {"required": False, "policy": "standard"},
    },
}

_lock = threading.RLock()
_mem: dict = {}          # user -> {channel id: record}
_extra: dict = {}        # user -> unknown channel records from a newer version, kept but not exposed


def _dir() -> Path:
    d = config.user_dir(ctx.uid())
    d.mkdir(parents=True, exist_ok=True)
    return d


def _file(name: str) -> Path:
    return _dir() / name


def _read(name: str, default):
    f = _file(name)
    if not f.exists():
        return default
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return default


def _write(name: str, data) -> None:
    with _lock:
        f = _file(name)
        tmp = f.with_suffix(f.suffix + ".tmp")
        tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
        try:
            tmp.chmod(0o600)
        except OSError:
            pass
        tmp.replace(f)
    ctx.bump()


def _text(v, limit: int, default: str = "") -> str:
    if v is None:
        return default
    out = str(v).strip()
    if len(out) > limit:
        out = out[:limit].rstrip()
    return out


def _words(v, limit: int = 20, each: int = 40) -> list:
    if isinstance(v, str):
        v = [x for x in re.split(r"[,\n]", v)]
    if not isinstance(v, (list, tuple)):
        return []
    out, seen = [], set()
    for item in v:
        word = _text(item, each).lower()
        if word and word not in seen:
            seen.add(word)
            out.append(word)
        if len(out) >= limit:
            break
    return out


def _times(v) -> list:
    if isinstance(v, str):
        v = [x for x in re.split(r"[,\s]+", v) if x]
    if not isinstance(v, (list, tuple)):
        return []
    out, seen = set(), []
    for item in v:
        s = str(item or "").strip()
        m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", s)
        if not m:
            continue
        s = f"{int(m.group(1)):02d}:{m.group(2)}"
        if s not in out:
            out.add(s)
            seen.append(s)
    return sorted(seen)[:12]


def _days(v, default: list) -> list:
    if not isinstance(v, (list, tuple)):
        return list(default)
    out = []
    for item in v:
        try:
            n = int(item)
        except (TypeError, ValueError):
            continue
        if 0 <= n <= 6 and n not in out:
            out.append(n)
    return sorted(out)


def _num(v, lo: int, hi: int, default: int) -> int:
    try:
        n = int(float(v))
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, n))


def _clean_rules(v, default: dict) -> dict:
    if not isinstance(v, dict):
        v = {}
    return {
        "categories": _words(v.get("categories", default["categories"]), 12, 30) or list(default["categories"]),
        "include_keywords": _words(v.get("include_keywords", default["include_keywords"]), 30, 50),
        "exclude_keywords": _words(v.get("exclude_keywords", default["exclude_keywords"]), 30, 50),
    }


def _clean_formats(v, default: list) -> list:
    if not isinstance(v, (list, tuple)):
        return list(default)
    out = []
    for item in v:
        s = str(item or "").strip().lower()
        if s in FORMATS and s not in out:
            out.append(s)
    return out


def _clean_schedule(v, default: dict) -> dict:
    if not isinstance(v, dict):
        return copy.deepcopy(default)
    return {
        "days": _days(v.get("days"), default["days"]),
        "times": _times(v.get("times", default["times"])) or list(default["times"]),
        "timezone": _text(v.get("timezone", default["timezone"]), 64) or default["timezone"],
    }


def _clean_ai(v, default: dict) -> dict:
    if not isinstance(v, dict):
        v = {}
    return {
        "enabled": bool(v.get("enabled", False)),
        "niche": _text(v.get("niche", default["niche"]), 120) or default["niche"],
        "tone": _text(v.get("tone", default["tone"]), 160) or default["tone"],
        "topics": _words(v.get("topics", default["topics"]), 20, 80),
        "avoid": _words(v.get("avoid", default["avoid"]), 20, 80),
        "language": _text(v.get("language", default["language"]), 16) or default["language"],
    }


def _clean_bindings(v) -> list:
    if not isinstance(v, (list, tuple)):
        return []
    out, seen = [], set()
    for item in v:
        if not isinstance(item, dict):
            continue
        aid = _text(item.get("account_id") or item.get("id"), 80)
        platform = _text(item.get("platform"), 20).lower()
        if not aid or aid in seen or platform not in PLATFORMS:
            continue
        seen.add(aid)
        try:
            bound_at = float(item.get("bound_at") or time.time())
        except (TypeError, ValueError):
            bound_at = time.time()
        out.append({"account_id": aid, "platform": platform,
                    "name": _text(item.get("name"), 120) or account_name(platform, aid),
                    "bound_at": bound_at})
    return out


def account_name(platform: str, aid: str) -> str:
    return f"{accounts.PLATFORM_NAMES.get(platform, platform.title())} account {aid[-6:]}"


def _fix(cid: str, saved) -> dict:
    default = CHANNELS[cid]
    out = {"id": cid, "name": default["name"], "description": default["description"],
           "rules": _clean_rules(None, default["rules"]), "formats": list(default["formats"]),
           "platforms": list(default["platforms"]), "schedule": _clean_schedule(None, default["schedule"]),
           "daily_limit": default["daily_limit"], "ai": _clean_ai(None, default["ai"]),
           "copyright": {"required": default["copyright"]["required"], "policy": default["copyright"]["policy"], "records": []},
           "accounts": [], "publishing": {"enabled": False}, "library": [], "approvals": [],
           "analytics": {"snapshots": []}, "created": time.time(), "updated": time.time()}
    if isinstance(saved, dict):
        for k, v in saved.items():          # unknown keys from a newer version are kept
            if k not in out:
                out[k] = copy.deepcopy(v)
    if isinstance(saved, dict):
        out["name"] = _text(saved.get("name"), 60) or default["name"]
        out["description"] = _text(saved.get("description"), 500) or default["description"]
        out["rules"] = _clean_rules(saved.get("rules"), default["rules"])
        out["formats"] = _clean_formats(saved.get("formats"), default["formats"])
        out["platforms"] = [p for p in (saved.get("platforms") if isinstance(saved.get("platforms"), (list, tuple)) else default["platforms"]) if p in PLATFORMS] or list(default["platforms"])
        out["schedule"] = _clean_schedule(saved.get("schedule"), default["schedule"])
        out["daily_limit"] = _num(saved.get("daily_limit"), 0, 50, default["daily_limit"])
        out["ai"] = _clean_ai(saved.get("ai"), default["ai"])
        out["copyright"] = {
            "required": bool((saved.get("copyright") or {}).get("required", default["copyright"]["required"])) if isinstance(saved.get("copyright"), dict) else default["copyright"]["required"],
            "policy": _text((saved.get("copyright") or {}).get("policy"), 200, default["copyright"]["policy"]) if isinstance(saved.get("copyright"), dict) else default["copyright"]["policy"],
            "records": list((saved.get("copyright") or {}).get("records") or []) if isinstance(saved.get("copyright"), dict) else [],
        }
        out["accounts"] = _clean_bindings(saved.get("accounts"))
        pub = saved.get("publishing")
        out["publishing"] = {"enabled": bool(pub.get("enabled"))} if isinstance(pub, dict) else {"enabled": False}
        out["library"] = [x for x in (saved.get("library") or []) if isinstance(x, dict)] if isinstance(saved.get("library"), list) else []
        out["approvals"] = [x for x in (saved.get("approvals") or []) if isinstance(x, dict)] if isinstance(saved.get("approvals"), list) else []
        an = saved.get("analytics")
        out["analytics"] = {"snapshots": [x for x in (an.get("snapshots") or []) if isinstance(x, dict)]} if isinstance(an, dict) else {"snapshots": []}
        try:
            out["created"] = float(saved.get("created") or out["created"])
            out["updated"] = float(saved.get("updated") or out["created"])
        except (TypeError, ValueError):
            pass
    if out["updated"] < out["created"]:
        out["updated"] = out["created"]
    return out


def _load() -> dict:
    u = ctx.uid()
    got = _mem.get(u)
    if got is not None:
        return got
    raw = _read("channels.json", {})
    if not isinstance(raw, dict):
        raw = {}
    mine = {cid: _fix(cid, raw.get(cid)) for cid in ORDER}
    extras = {k: copy.deepcopy(v) for k, v in raw.items() if k not in ORDER}
    with _lock:
        got = _mem.setdefault(u, mine)
        _extra.setdefault(u, extras)
    if not _file("channels.json").exists() or not isinstance(raw, dict) or any(cid not in raw for cid in ORDER):
        _write_all(got)
    return got


def _write_all(records: dict) -> None:
    u = ctx.uid()
    data = {cid: records[cid] for cid in ORDER}
    for k, v in (_extra.get(u) or {}).items():
        data.setdefault(k, v)
    _write("channels.json", data)


def forget(uid: str) -> None:
    """Read the files again next time (another process, a restore, or a test) changed them."""
    _mem.pop(uid, None)
    _extra.pop(uid, None)


def _ref(cid: str) -> dict:
    if not isinstance(cid, str) or cid not in ORDER:
        raise ValueError("There is no such channel.")
    return _load()[cid]


def all_channels() -> list:
    records = _load()
    lib = _assignments()
    out = []
    for cid in ORDER:
        c = copy.deepcopy(records[cid])
        c["library"] = [dict(v) for v in lib.values() if v.get("channel") == cid]
        out.append(c)
    return out


def get(cid: str):
    try:
        c = copy.deepcopy(_ref(cid))
    except ValueError:
        return None
    c["library"] = channel_library(cid)
    return c


def update(cid: str, data: dict) -> dict:
    if not isinstance(data, dict):
        raise ValueError("Nothing to update.")
    with _lock:
        rec = copy.deepcopy(_ref(cid))
        if "name" in data:
            name = _text(data["name"], 60)
            if not name:
                raise ValueError("Give the channel a name.")
            rec["name"] = name
        if "description" in data:
            rec["description"] = _text(data["description"], 500)
        if "formats" in data:
            rec["formats"] = _clean_formats(data["formats"], rec["formats"])
            if not rec["formats"]:
                raise ValueError("Pick at least one content format.")
        if "platforms" in data:
            plats = [p for p in (data["platforms"] if isinstance(data["platforms"], (list, tuple)) else []) if p in PLATFORMS]
            if not plats:
                raise ValueError("Pick at least one platform.")
            for b in rec["accounts"]:
                if b["platform"] not in plats:
                    name = accounts.PLATFORM_NAMES.get(b["platform"], b["platform"].title())
                    raise ValueError(f"Unbind the {name} account first, or keep {name} as a platform for this channel.")
            rec["platforms"] = list(dict.fromkeys(plats))
        if "rules" in data:
            rec["rules"] = _clean_rules(data["rules"], rec["rules"])
        if "schedule" in data:
            rec["schedule"] = _clean_schedule(data["schedule"], rec["schedule"])
        if "daily_limit" in data:
            rec["daily_limit"] = _num(data["daily_limit"], 0, 50, rec["daily_limit"])
        if "ai" in data:
            rec["ai"] = _clean_ai(data["ai"], rec["ai"])
        if "copyright" in data:
            if not isinstance(data["copyright"], dict):
                raise ValueError("Copyright settings must be a group of settings.")
            rec["copyright"]["required"] = bool(data["copyright"].get("required", rec["copyright"]["required"]))
            if "policy" in data["copyright"]:
                rec["copyright"]["policy"] = _text(data["copyright"]["policy"], 200, rec["copyright"]["policy"])
        if "publishing" in data:
            if not isinstance(data["publishing"], dict):
                raise ValueError("Publishing settings must be a group of settings.")
            rec["publishing"] = {"enabled": bool(data["publishing"].get("enabled"))}
        rec["updated"] = time.time()
        _load()[cid] = rec
        _write_all(_load())
        invalidate_channel(cid, "channel_settings_changed")
    ctx.bump()
    return get(cid)


def bind_account(cid: str, account_id: str) -> dict:
    aid = _text(account_id, 80)
    if not aid:
        raise ValueError("Pick an account to bind.")
    with _lock:
        rec = copy.deepcopy(_ref(cid))
        acc = accounts.get(aid)
        if not acc:
            raise ValueError("Connect that account first.")
        platform = str(acc.get("platform") or "").lower()
        if platform not in rec["platforms"]:
            name = accounts.PLATFORM_NAMES.get(platform, platform.title())
            raise ValueError(f"{rec['name']} does not publish to {name}.")
        for other in _load().values():
            if other["id"] == cid:
                continue
            if any(b["account_id"] == aid for b in other["accounts"]):
                raise ValueError(f"That account already belongs to {other['name']}. One account can publish to one channel.")
        rec["accounts"] = [b for b in rec["accounts"] if b["account_id"] != aid]
        rec["accounts"].append({"account_id": aid, "platform": platform, "name": _text(acc.get("name"), 120) or account_name(platform, aid), "bound_at": time.time()})
        rec["updated"] = time.time()
        _load()[cid] = rec
        _write_all(_load())
        invalidate_channel(cid, "account_binding_changed")
    ctx.bump()
    return get(cid)


def unbind_account(cid: str, account_id: str) -> dict:
    aid = _text(account_id, 80)
    with _lock:
        rec = copy.deepcopy(_ref(cid))
        before = len(rec["accounts"])
        rec["accounts"] = [b for b in rec["accounts"] if b["account_id"] != aid]
        if len(rec["accounts"]) == before:
            raise ValueError("That account is not bound to this channel.")
        rec["updated"] = time.time()
        _load()[cid] = rec
        _write_all(_load())
        invalidate_channel(cid, "account_binding_changed")
    ctx.bump()
    return get(cid)


def bindings(cid: str) -> list:
    return copy.deepcopy(_ref(cid)["accounts"])


# ------------------------------------------------------------------ explicit content ownership
def _assignments() -> dict:
    raw = _read("channel-content.json", {})
    if not isinstance(raw, dict):
        return {}
    return {k: v for k, v in raw.items() if isinstance(v, dict) and v.get("channel") in ORDER}


def _content_key(kind: str, content_id: str) -> str:
    k = str(kind or "").strip().lower()
    cid = _text(content_id, 160)
    if k not in KINDS:
        raise ValueError("That kind of content cannot be assigned to a channel.")
    if not cid:
        raise ValueError("Pick the content to assign.")
    return f"{k}:{cid}"


def assign_content(kind: str, content_id: str, channel_id: str) -> dict:
    key = _content_key(kind, content_id)
    rec = _ref(channel_id)
    with _lock:
        data = _assignments()
        old = data.get(key)
        if old and old.get("channel") != channel_id:
            other = CHANNELS.get(old["channel"], {}).get("name", old["channel"])
            raise ValueError(f"That content already belongs to {other}. Unassign it first.")
        item = {"kind": key.split(":", 1)[0], "id": key.split(":", 1)[1], "channel": channel_id,
                "assigned_at": time.time(), "approved_at": None, "approved_by": "", "revoked_at": None,
                "approvals": [], "stale_at": None, "stale_reason": ""}
        if old and old.get("channel") == channel_id:
            # assigning again keeps an approval that is already there; it never creates one. The publishing
            # gate still compares its fingerprint, so changed content or bindings are refused as stale.
            item["approved_at"] = old.get("approved_at")
            item["approved_by"] = old.get("approved_by") or ""
            item["assigned_at"] = old.get("assigned_at") or item["assigned_at"]
            item["revoked_at"] = old.get("revoked_at")
            item["approvals"] = copy.deepcopy(old.get("approvals") or [])
            item["stale_at"] = old.get("stale_at")
            item["stale_reason"] = old.get("stale_reason") or ""
        data[key] = item
        _write("channel-content.json", data)
    ctx.bump()
    return dict(item)


def assignment(kind: str, content_id: str):
    """The explicit record for this content, or None. Missing means unassigned and unapproved."""
    try:
        key = _content_key(kind, content_id)
    except ValueError:
        return None
    item = _assignments().get(key)
    return dict(item) if item else None


def approve_content(kind: str, content_id: str, channel_id: str, by: str = "",
                    approvals: list = None) -> dict:
    """A person said this exact content may go to this exact channel. Nothing approves itself.

    `approvals` carries the server-computed fingerprints. An approval without at least one fingerprint is
    refused, so no caller can add an approval that is not tied to exact content and destination."""
    key = _content_key(kind, content_id)
    clean = [copy.deepcopy(a) for a in (approvals or []) if isinstance(a, dict) and a.get("fingerprint")]
    if not clean:
        raise ValueError("Approval must include an exact content fingerprint.")
    with _lock:
        data = _assignments()
        item = data.get(key)
        if not item or item.get("channel") != channel_id:
            raise ValueError("Assign that content to this channel first.")
        item["approved_at"] = time.time()
        item["approved_by"] = _text(by, 80)
        item["revoked_at"] = None
        item["approvals"] = clean
        item["stale_at"] = None
        item["stale_reason"] = ""
        data[key] = item
        _write("channel-content.json", data)
    ctx.bump()
    return dict(item)


def revoke_approval(kind: str, content_id: str, channel_id: str = "") -> dict:
    key = _content_key(kind, content_id)
    with _lock:
        data = _assignments()
        item = data.get(key)
        if not item or (channel_id and item.get("channel") != channel_id):
            raise ValueError("That content is not approved for this channel.")
        if not item.get("approved_at"):
            raise ValueError("That content is not approved for this channel.")
        item["approved_at"] = None
        item["approved_by"] = ""
        item["revoked_at"] = time.time()
        item["approvals"] = []
        item["stale_at"] = None
        item["stale_reason"] = ""
        data[key] = item
        _write("channel-content.json", data)
    ctx.bump()
    return dict(item)


def invalidate_content(kind: str, content_id: str, reason: str = "") -> bool:
    """A field that was approved changed. Keep the record, but require a new explicit approval.

    This is belt and braces with the fingerprint: even if an approval is left in place, the gate compares the
    exact fingerprint and refuses it as `approval_stale`."""
    try:
        key = _content_key(kind, content_id)
    except ValueError:
        return False
    with _lock:
        data = _assignments()
        item = data.get(key)
        if not item:
            return False
        had = bool(item.get("approved_at") or item.get("approvals"))
        item["approved_at"] = None
        item["approved_by"] = ""
        item["approvals"] = []
        if had:
            item["stale_at"] = time.time()
            item["stale_reason"] = _text(reason, 80)
        data[key] = item
        _write("channel-content.json", data)
    if had:
        ctx.bump()
    return had


def invalidate_channel(channel_id: str, reason: str = "") -> int:
    """Bindings or settings changed: every approval in this channel needs a fresh decision."""
    if channel_id not in ORDER:
        return 0
    changed = 0
    with _lock:
        data = _assignments()
        for key, item in list(data.items()):
            if item.get("channel") != channel_id:
                continue
            if not (item.get("approved_at") or item.get("approvals")):
                continue
            item["approved_at"] = None
            item["approved_by"] = ""
            item["approvals"] = []
            item["stale_at"] = time.time()
            item["stale_reason"] = _text(reason, 80)
            data[key] = item
            changed += 1
        if changed:
            _write("channel-content.json", data)
    if changed:
        ctx.bump()
    return changed


def unassign_content(kind: str, content_id: str, channel_id: str = "") -> bool:
    key = _content_key(kind, content_id)
    with _lock:
        data = _assignments()
        had = data.get(key)
        if had and channel_id and had.get("channel") != channel_id:
            other = CHANNELS.get(had["channel"], {}).get("name", had["channel"])
            raise ValueError(f"That content belongs to {other}, not this channel.")
        data.pop(key, None)
        if had:
            _write("channel-content.json", data)
    if had:
        ctx.bump()
    return bool(had)


def content_channel(kind: str, content_id: str):
    """The channel this exact content was explicitly assigned to, or None. Unassigned content must not publish."""
    try:
        key = _content_key(kind, content_id)
    except ValueError:
        return None
    item = _assignments().get(key)
    return item.get("channel") if item else None


def channel_library(cid: str) -> list:
    _ref(cid)
    return [dict(v) for v in _assignments().values() if v.get("channel") == cid]


def assignments() -> list:
    return [dict(v) for v in _assignments().values()]
