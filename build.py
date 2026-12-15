#!/usr/bin/env python3
"""Merge school Bound feeds into one calendar of nearby varsity games.

Reads config.json, writes public/local-hoops.ics. Standard library only.
"""
import datetime as dt
import hashlib
import json
import os
import pathlib
import re
import sys
import urllib.request
from zoneinfo import ZoneInfo

TZ = ZoneInfo("America/Chicago")
ROOT = pathlib.Path(__file__).resolve().parent
NO_OPPONENT = {"", "tbd", "tba"}


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "local-hoops-calendar/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        text = r.read().decode("utf-8-sig")
    if "BEGIN:VCALENDAR" not in text:
        raise ValueError("response is not a calendar")
    return text


def unescape(s):
    return re.sub(r"\\(.)", lambda m: "\n" if m[1] in "nN" else m[1], s).strip()


def parse(text):
    """Return [{uid, summary, location, status, start}]; start is ISO, date-only if no time."""
    events, cur = [], None
    for line in re.sub(r"\r?\n[ \t]", "", text).splitlines():
        if line == "BEGIN:VEVENT":
            cur = {"uid": "", "summary": "", "location": "", "status": "", "start": ""}
        elif line == "END:VEVENT":
            if cur and cur["start"]:
                events.append(cur)
            cur = None
        elif cur is not None and ":" in line:
            head, value = line.split(":", 1)
            name, *params = head.split(";")
            name = name.upper()
            if name in ("UID", "SUMMARY", "LOCATION", "STATUS"):
                cur[name.lower()] = unescape(value)
            elif name == "DTSTART":
                if len(value) == 8:
                    cur["start"] = dt.datetime.strptime(value, "%Y%m%d").date().isoformat()
                else:
                    t = dt.datetime.strptime(value.rstrip("Z"), "%Y%m%dT%H%M%S")
                    tzid = next((p[5:].strip('"') for p in params if p.upper().startswith("TZID=")), None)
                    zone = ZoneInfo("UTC") if value.endswith("Z") else ZoneInfo(tzid) if tzid else TZ
                    cur["start"] = t.replace(tzinfo=zone).astimezone(TZ).strftime("%Y-%m-%dT%H:%M")
    return events


def load_feeds(feeds):
    """Fetch each feed. If one fails, fall back to the last good copy in cache/."""
    events, failed = [], []
    for name, url in feeds.items():
        cache = ROOT / "cache" / (re.sub(r"\W+", "-", name.lower()) + ".json")
        old = json.loads(cache.read_text()) if cache.exists() else []
        try:
            new = parse(fetch(url))
            if not new and old:
                raise ValueError("feed is suddenly empty")
            new.sort(key=lambda e: (e["start"], e["uid"], e["summary"]))
            cache.parent.mkdir(exist_ok=True)
            cache.write_text(json.dumps(new, indent=1) + "\n")
        except Exception as e:
            failed.append(name)
            print(f"::warning::{name}: {e}; using last good copy ({len(old)} events)")
            new = old
        events += new
    return events, failed


def norm(s):
    return re.sub(r"[^a-z0-9 ]", "", s.lower().replace("st. ", "saint ")).strip()


def same_team(a, b):
    a, b = norm(a), norm(b)
    return a in b or b in a


def season_start(today):
    return dt.date(today.year if today.month >= 7 else today.year - 1, 11, 1)


def select(raw, cfg, today):
    """Apply the rules: varsity, this season, nearby gym, real opponents, no skipped teams."""
    start, games = season_start(today), {}
    skipped = lambda s: any(norm(t) in norm(s) for t in cfg["skip_teams"])
    for e in raw:
        s = e["summary"]
        if "(Varsity)" not in s or e["start"][:10] < start.isoformat():
            continue
        if e["status"].upper() == "CANCELLED" or re.search(r"cancell?ed|postponed", s, re.I):
            continue
        gym = next((g for g in cfg["gyms"] if norm(g) in norm(e["location"])), None)
        title = re.sub(r"\((Varsity|Time TBA)\)", "", re.sub(r"^.*?Boys Basketball:", "", s)).strip()
        if not gym or not title:
            continue
        day = e["start"][:10]
        # "A vs B" is a game. "Hoops vs. Hate" (with a period) is a named event.
        parts = re.split(r"(?:^|\s)vs(?:\s|$)", title)
        if len(parts) == 2:
            teams = [p.strip() for p in parts]
            if any(t.lower() in NO_OPPONENT for t in teams) or skipped(title):
                continue
            key = (day, gym, tuple(sorted(map(norm, teams))))
        else:
            teams, key = None, (day, gym, norm(title))
        g = dict(uid=e["uid"], start=e["start"], gym=gym, teams=teams, title=title,
                 place=e["location"], extra=False)
        prev = games.get(key)
        # Prefer a copy with a tip time; otherwise pick by UID so output is stable.
        if not prev or ("T" not in g["start"], g["uid"]) < ("T" not in prev["start"], prev["uid"]):
            games[key] = g
    bound = list(games.values())

    for when, away, home in cfg["extra_games"]:
        day = dt.date.fromisoformat(when[:10])
        if day < start or skipped(away + " " + home):
            continue
        # Same two teams within 10 days on Bound: trust Bound.
        if any(b["teams"] and abs((dt.date.fromisoformat(b["start"][:10]) - day).days) <= 10
               and all(any(same_team(x, t) for t in b["teams"]) for x in (away, home)) for b in bound):
            print(f"Extra game now on Bound, safe to delete: {when} {away} at {home}")
            continue
        uid = "extra-" + hashlib.sha1(f"{when[:10]}{away}{home}".encode()).hexdigest()[:16]
        games[uid] = dict(uid=uid, start=when.replace(" ", "T"), gym=home, teams=[away, home],
                          title=f"{away} vs {home}", place=home, extra=True)
    return sorted(games.values(), key=lambda g: (g["start"], g["gym"], g["uid"]))


def label(g):
    if g["teams"]:
        a, b = g["teams"]
        if same_team(g["gym"], a) and not same_team(g["gym"], b):
            a, b = b, a
        text = f"{a} at {b}" if same_team(g["gym"], b) else f"{a} vs {b} (at {g['gym']})"
        if "T" not in g["start"]:
            text += " (time TBA)"
    else:
        text = g["title"]
        if norm(g["gym"]) not in norm(text):
            text += f" (at {g['gym']})"
        if "T" in g["start"]:
            t = dt.datetime.fromisoformat(g["start"])
            text += f", from {t.hour % 12 or 12}:{t:%M} {'AM' if t.hour < 12 else 'PM'}"
    return "🏀 " + text + (" (not on Bound)" if g["extra"] else "")


def esc(s):
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def fold(line):
    out, cur = [], ""
    for ch in line:
        if len((cur + ch).encode()) > 74:
            out.append(cur)
            cur = " "
        cur += ch
    return "\r\n".join(out + [cur])


VTIMEZONE = """BEGIN:VTIMEZONE
TZID:America/Chicago
BEGIN:STANDARD
DTSTART:20071104T020000
RRULE:FREQ=YEARLY;BYMONTH=11;BYDAY=1SU
TZOFFSETFROM:-0500
TZOFFSETTO:-0600
TZNAME:CST
END:STANDARD
BEGIN:DAYLIGHT
DTSTART:20070311T020000
RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=2SU
TZOFFSETFROM:-0600
TZOFFSETTO:-0500
TZNAME:CDT
END:DAYLIGHT
END:VTIMEZONE""".split("\n")


def to_ics(games, cfg, now):
    out = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//local-hoops//EN", "CALSCALE:GREGORIAN",
           "METHOD:PUBLISH", "X-WR-CALNAME:" + esc(cfg["calendar_name"]),
           "X-WR-TIMEZONE:America/Chicago", "REFRESH-INTERVAL;VALUE=DURATION:PT12H",
           "X-PUBLISHED-TTL:PT12H", *VTIMEZONE]
    for g in games:
        out += ["BEGIN:VEVENT", "UID:" + g["uid"] + "@local-hoops", f"DTSTAMP:{now:%Y%m%dT%H%M%SZ}"]
        if g["teams"] and "T" in g["start"]:
            s = dt.datetime.fromisoformat(g["start"])
            out += [f"DTSTART;TZID=America/Chicago:{s:%Y%m%dT%H%M%S}",
                    f"DTEND;TZID=America/Chicago:{s + dt.timedelta(minutes=90):%Y%m%dT%H%M%S}"]
        else:
            d = dt.date.fromisoformat(g["start"][:10])
            out += [f"DTSTART;VALUE=DATE:{d:%Y%m%d}", f"DTEND;VALUE=DATE:{d + dt.timedelta(1):%Y%m%d}"]
        note = ("Not on Bound. Entered by hand from other schedule sites, so check with the school first."
                if g["extra"] else f"Gym: {g['place']}\nSource: Bound")
        out += ["SUMMARY:" + esc(label(g)), "LOCATION:" + esc(f"{g['gym']} High School, {cfg['gyms'][g['gym']]}"),
                "DESCRIPTION:" + esc(note), "TRANSP:TRANSPARENT", "END:VEVENT"]
    return "\r\n".join(map(fold, out + ["END:VCALENDAR"])) + "\r\n"


def main():
    cfg = json.loads((ROOT / "config.json").read_text())
    raw, failed = load_feeds(cfg["feeds"])
    if not raw:
        sys.exit("No feed could be read and there is no saved copy. Nothing published.")
    games = select(raw, cfg, dt.datetime.now(TZ).date())
    (ROOT / "public").mkdir(exist_ok=True)
    (ROOT / "public" / "local-hoops.ics").write_text(
        to_ics(games, cfg, dt.datetime.now(dt.timezone.utc)), encoding="utf-8", newline="")
    print(f"{len(games)} games written, {len(failed)} feeds failed")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(f"failed={', '.join(failed)}\n")


if __name__ == "__main__":
    main()
