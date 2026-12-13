"""Plans a week (or any number of days) of posts: which finished clip goes to which channel, on which day and at
what time. Gemini proposes the plan from each streamer's category and the clips that are ready; when the AI is not
set up (or is unavailable) a local planner with the same category rules does it, so the calendar always fills.

A "channel" here is a streamer's workspace plus the accounts chosen for it in Setup. Each streamer has one category
(Gaming, Comedy, Music...), and its preferred posting hours come from that category: a gaming channel posts in the
evening, a comedy one around lunch and the evening.
"""
import time
from datetime import datetime

from . import accounts, brain, config, creators, jobs, posting, publishing

DAY = 86400
HOURS = {"gaming": [19, 21, 17, 22], "comedy": [12, 18, 20, 14], "music": [17, 20, 12, 22],
         "sports": [16, 19, 21, 12], "entertainment": [18, 20, 12, 22], "education": [11, 17, 19, 8],
         "tech": [12, 18, 20, 9], "vlog": [10, 18, 20, 13], "news": [8, 12, 17, 20]}
DEFAULT_HOURS = [12, 18, 20, 10]
PLATFORM_ORDER = ("youtube", "facebook", "instagram", "tiktok")

PLAN_SCHEMA = {
    "type": "ARRAY",
    "items": {
        "type": "OBJECT",
        "properties": {
            "job_id": {"type": "STRING"},
            "clip_id": {"type": "STRING"},
            "creator_id": {"type": "STRING"},
            "day": {"type": "INTEGER"},
            "hour": {"type": "INTEGER"},
            "minute": {"type": "INTEGER"},
            "platforms": {"type": "ARRAY", "items": {"type": "STRING"}},
            "why": {"type": "STRING"},
        },
        "required": ["job_id", "clip_id", "creator_id", "day", "hour", "platforms"],
    },
}


def _midnight(t):
    d = datetime.fromtimestamp(t)
    return datetime(d.year, d.month, d.day).timestamp()


def _hours(c):
    cat = str((c or {}).get("category") or "").strip().lower()
    return HOURS.get(cat) or DEFAULT_HOURS


def _accounts_for(c, all_accs):
    """The accounts a streamer posts to: the ones picked in Setup, or every connected account when none are picked."""
    if c and c.get("accounts"):
        picked = [a["id"] for a in all_accs if a["id"] in c["accounts"]]
        if picked:
            return [a for a in all_accs if a["id"] in picked]
    return list(all_accs)


def _candidates(creator_ids=None):
    out = []
    for j in jobs.list_jobs():
        cid = j.get("creator") or ""
        if creator_ids and cid not in creator_ids:
            continue
        for c in j.get("clips", []):
            if c.get("status") != "done" or not c.get("file"):
                continue
            out.append({"job": j, "clip": c, "creator": cid})
    return out


def _already(clip, aid):
    """True when this clip is already queued or posted to this account."""
    return any(p.get("account") == aid and p.get("status") in ("scheduled", "posting", "posted")
               for p in (clip.get("posts") or {}).values())


def _accounts_for_item(item, by_creator, all_accs_by_id, platforms):
    """Account ids for one plan line: the streamer's accounts on the named platforms (all when none are named)."""
    c = by_creator.get(item["creator"])
    accs = _accounts_for(c, list(all_accs_by_id.values())) if c else list(all_accs_by_id.values())
    picked = []
    for plat in platforms or [a["platform"] for a in accs]:
        a = next((x for x in accs if x["platform"] == plat), None)
        if a and not _already(item["clip"], a["id"]):
            picked.append(a["id"])
    return picked


def _local_plan(cands, days, by_creator, all_accs_by_id, per_day):
    """A sensible plan without the AI: best clips first, each streamer's category hours, spread across the days."""
    per = {}
    for x in cands:
        per.setdefault(x["creator"], []).append(x)
    items, day = [], 0
    for cid, group in per.items():
        c = by_creator.get(cid)
        group.sort(key=lambda x: (-(x["clip"].get("score") or 0), x["job"].get("created") or 0))
        hours = _hours(c)
        n = 0
        for x in group[:max(1, days * per_day)]:
            accs = _accounts_for(c, list(all_accs_by_id.values())) if c else list(all_accs_by_id.values())
            plats = [p for p in PLATFORM_ORDER if any(a["platform"] == p for a in accs)]
            if not plats:
                continue
            d = (day + n) % days if per_day <= 1 else (day + n // per_day) % days
            h = hours[n % len(hours)]
            items.append({"job_id": x["job"]["id"], "clip_id": x["clip"]["id"], "creator_id": cid,
                          "day": d, "hour": h, "minute": 0, "platforms": plats})
            n += 1
        day = (day + max(1, (n + per_day - 1) // per_day)) % days
    return items


def _ai_plan(cands, days, by_creator, all_accs_by_id, per_day):
    """Let Gemini lay out the calendar: it sees each channel's category and every clip that is ready."""
    rows = []
    for x in cands[:80]:
        c = by_creator.get(x["creator"])
        accs = _accounts_for(c, list(all_accs_by_id.values())) if c else list(all_accs_by_id.values())
        rows.append({"job_id": x["job"]["id"], "clip_id": x["clip"]["id"], "creator_id": x["creator"],
                     "channel": (c or {}).get("name") or "Unfiled clips", "category": (c or {}).get("category") or "",
                     "platforms": [p for p in PLATFORM_ORDER if any(a["platform"] == p for a in accs)],
                     "title": (x["clip"].get("title") or x["clip"].get("hook") or "Clip")[:120],
                     "hook": (x["clip"].get("hook") or "")[:160], "score": x["clip"].get("score") or 0,
                     "length": round(float(x["clip"].get("end") or 0) - float(x["clip"].get("start") or 0))})
    if not rows:
        return []
    prompt = f"""You plan the posting calendar for a short-video studio. Every channel (streamer) has its own category,
and its videos must match that category: a Gaming channel gets gaming clips, a Comedy channel gets comedy clips,
never the other way round.

Channels and the platforms each one has connected:
{rows}

Plan the next {days} days, starting today (day 0). Rules:
- Only use the job_id and clip_id exactly as given. Never invent one.
- Only put a clip on a platform that its own channel has connected.
- Respect each channel's category when choosing its clips and posting times. Typical best hours: gaming 5-10pm,
  comedy 12pm and 6-9pm, music 5-9pm, education 9-11am, news 8am and 5pm.
- Spread posts out: at most {per_day} per channel per day, and leave gaps of at least an hour between two posts on
  the same platform.
- Prefer higher scores and clips that have not been posted yet. It is fine to leave clips out.
- Give every clip in one line all the platforms it should go to that day (the same video to YouTube, Facebook,
  Instagram and TikTok is fine).
Return JSON: day is 0 for today, hour is 0-23 in local time, minute 0-59, platforms is a list of
"youtube", "facebook", "instagram", "tiktok"."""
    try:
        out, model, _spent = brain.ask_ai(prompt, PLAN_SCHEMA, purpose="Schedule: planning posts", temperature=0.2)
        return (out if isinstance(out, list) else []), model
    except Exception:  # noqa: BLE001 - no AI set up or it is down: the local plan still fills the calendar
        return [], ""


def plan(start=None, days=7, creator_ids=None, account_ids=None, per_day=1):
    """Fill the calendar. Returns {queued, plan, used_ai, model, skipped, categories}."""
    try:
        days = max(1, min(31, int(days)))
    except (TypeError, ValueError):
        days = 7
    start = _midnight(float(start) if start else time.time())
    all_accs = accounts.list_accounts()
    if account_ids:
        all_accs = [a for a in all_accs if a["id"] in set(account_ids)]
    if not all_accs:
        raise ValueError("Connect YouTube, Facebook, Instagram or TikTok first, then plan the calendar.")
    cs = creators.all_creators()
    if creator_ids:
        cs = [c for c in cs if c["id"] in set(creator_ids)]
    by_creator = {c["id"]: c for c in cs}
    all_accs_by_id = {a["id"]: a for a in all_accs}
    cands = _candidates(set(by_creator) if creator_ids else None)
    if not cands:
        raise ValueError("No finished clips are waiting to be planned. Make some clips first.")
    try:
        per_day = max(1, min(6, int(per_day)))
    except (TypeError, ValueError):
        per_day = 1

    items, used_ai, model = [], False, ""
    if config.ai_ready():
        got, model = _ai_plan(cands, days, by_creator, all_accs_by_id, per_day)
        if got:
            items, used_ai = got, True
    if not items:
        items = _local_plan(cands, days, by_creator, all_accs_by_id, per_day)

    by_clip = {(x["job"]["id"], x["clip"]["id"]): x for x in cands}
    queued, planned, skipped = 0, [], []
    for it in items[:200]:
        x = by_clip.get((str(it.get("job_id") or ""), str(it.get("clip_id") or "")))
        if not x:
            skipped.append("That clip is no longer waiting.")
            continue
        try:
            day = max(0, min(days - 1, int(it.get("day") or 0)))
            hour = max(0, min(23, int(it.get("hour") if it.get("hour") is not None else 12)))
            minute = max(0, min(59, int(it.get("minute") or 0)))
        except (TypeError, ValueError):
            continue
        at = start + day * DAY + hour * 3600 + minute * 60
        if at < time.time() + 120:                      # a time that has passed: the next slot, later today or tomorrow
            at = time.time() + 600 if day == 0 else at + DAY
        plats = [str(p) for p in (it.get("platforms") or []) if p in PLATFORM_ORDER]
        aids = _accounts_for_item({"job": x["job"], "clip": x["clip"], "creator": x["creator"]}, by_creator,
                                  all_accs_by_id, plats)
        # The same gate the sending queue uses: nothing unassigned, disabled, unbound or unapproved is planned.
        usable = []
        for aid in aids:
            try:
                publishing.check_content(x["job"], x["clip"], aid)
            except publishing.Denied as e:
                publishing.record_request_rejection(x["job"], x["clip"], e, "planner", account_id=aid)
                skipped.append(f"{x['clip'].get('title') or x['clip'].get('hook') or 'A clip'}: {e.message}")
                continue
            usable.append(aid)
        if not usable:
            continue
        try:
            made = posting.enqueue(x["job"], x["clip"], usable, at=at, day=start + day * DAY)
        except ValueError as e:
            skipped.append(str(e))
            continue
        for p in made:
            queued += 1
            planned.append({"id": p["id"], "at": p["due_at"], "title": p["title"], "platform": p["platform"],
                            "account_name": p["account_name"], "creator": x["creator"],
                            "creator_name": (by_creator.get(x["creator"]) or {}).get("name", ""),
                            "category": (by_creator.get(x["creator"]) or {}).get("category", "")})
    if not queued:
        msg = skipped[0] if skipped else "Nothing could be planned: those clips are already scheduled."
        raise ValueError(msg)
    cats = {}
    for c in cs:
        cats[c["id"]] = c.get("category") or ""
    return {"queued": queued, "plan": planned, "used_ai": used_ai, "model": model,
            "skipped": skipped[:8], "categories": cats}
