#!/usr/bin/env python3
"""
Barney Baseball League: rebuild a season's player data from the MLB Stats API.

Writes data/<season>/players.json and updates seasons.json. Run nightly by
GitHub Actions during the season, or by hand:

    python scripts/update_stats.py --season 2027

League rules applied here:
  * A player belongs to the team whose 40-man roster he was on at that team's
    first regular-season game (Opening Day). A player who was on no Opening Day
    roster belongs to the first MLB team he played for that season.
  * Trades never move a player; his full-season stats count for his original team.
  * A hitter can play any position he played at least once (LF/CF/RF count as OF).
  * A pitcher is an SP if more than half of his appearances were starts.
"""
import argparse
import collections
import datetime as dt
import json
import os
import sys
import time
import urllib.request

API = "https://statsapi.mlb.com/api/v1"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OF = {"LF": "OF", "CF": "OF", "RF": "OF"}
# (MLB award code without the AL/NL prefix, short tag the site shows), biggest first
AWARDS = [("MVP", "MVP"), ("CY", "CY"), ("ROY", "ROY"), ("REL", "REL"), ("AS", "AS")]


def get(path, tries=4):
    url = f"{API}{path}"
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "barney-baseball-league/1.0"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except Exception as e:  # network hiccup: wait and retry
            if i == tries - 1:
                raise RuntimeError(f"MLB request failed: {url}: {e}")
            time.sleep(3 * (i + 1))


def season_splits(season, group):
    d = get(f"/stats?stats=season&group={group}&season={season}&sportId=1&playerPool=ALL&limit=5000&gameType=R")
    return d["stats"][0]["splits"] if d.get("stats") else []


def build(season):
    teams = {t["id"]: t for t in get(f"/teams?sportId=1&season={season}")["teams"]}

    # Each team's first regular-season game date, and the last game of the season.
    sched = get(f"/schedule?sportId=1&season={season}&gameType=R&startDate={season}-02-15&endDate={season}-11-15")
    first, last_date = {}, None
    for day in sched.get("dates", []):
        last_date = day["date"]
        for g in day["games"]:
            for side in ("home", "away"):
                first.setdefault(g["teams"][side]["team"]["id"], day["date"])
    today = dt.date.today().isoformat()

    # Opening Day 40-man rosters (only for teams whose opener has happened).
    od = {}
    for tid, date in first.items():
        if date > today:
            continue
        r = get(f"/teams/{tid}/roster?rosterType=40Man&date={date}")
        for p in r.get("roster", []):
            pid = p["person"]["id"]
            if pid not in od or date < first[od[pid]]:
                od[pid] = tid

    S = {g: {s["player"]["id"]: s for s in season_splits(season, g)} for g in ("hitting", "pitching")}
    fld = collections.defaultdict(list)
    for s in season_splits(season, "fielding"):
        fld[s["player"]["id"]].append(s)

    ids = set(S["hitting"]) | set(S["pitching"]) | set(fld)
    people = {}
    idl = sorted(ids)
    for k in range(0, len(idl), 150):
        for p in get(f"/people?personIds={','.join(map(str, idl[k:k + 150]))}")["people"]:
            people[p["id"]] = {"name": p["fullName"], "pos": p["primaryPosition"]["abbreviation"]}

    def first_team_from_logs(pid):
        best = None
        for g in ("hitting", "pitching", "fielding"):
            r = get(f"/people/{pid}/stats?stats=gameLog&season={season}&group={g}&gameType=R")
            for st in r.get("stats", []):
                for s in st["splits"]:
                    key = (s["date"], s["team"]["id"])
                    if best is None or key < best:
                        best = key
        return best[1] if best else None

    # Awards and All-Star selections (shown as small badges; they don't change any points).
    awards = collections.defaultdict(list)
    for code, tag in AWARDS:
        for lg in ("AL", "NL"):
            r = get(f"/awards/{lg}{code}/recipients?season={season}")
            for w in r.get("awards", []):
                pid = (w.get("player") or {}).get("id")
                if pid and tag not in awards[pid]:
                    awards[pid].append(tag)

    players = []
    for pid in idl:
        if pid not in people:
            continue
        rows = [x for x in (S["hitting"].get(pid), S["pitching"].get(pid)) if x] + fld[pid][:1]
        if pid in od:
            orig = od[pid]
        elif max((x.get("numTeams", 1) for x in rows), default=1) > 1:
            orig = first_team_from_logs(pid)
        else:
            orig = rows[0]["team"]["id"]
        if orig not in teams:
            continue
        pos = people[pid]["pos"]
        p = {"id": pid, "n": people[pid]["name"], "t": teams[orig]["abbreviation"], "pp": pos}

        games = collections.Counter()
        eH = eP = 0
        for f in fld[pid]:
            a = f["position"]["abbreviation"]
            games[OF.get(a, a)] += f["stat"].get("games", f["stat"].get("gamesPlayed", 0))
            if a == "P":
                eP += f["stat"]["errors"]
            else:
                eH += f["stat"]["errors"]

        h = S["hitting"].get(pid)
        if h and pos != "P":
            st = h["stat"]
            el = sorted(k for k in games if k not in ("P", "DH"))
            p["h"] = {"AB": st["atBats"], "H": st["hits"], "2B": st["doubles"], "3B": st["triples"],
                      "HR": st["homeRuns"], "R": st["runs"], "RBI": st["rbi"], "BB": st["baseOnBalls"],
                      "E": eH, "G": st["gamesPlayed"], "el": el, "eg": {k: games[k] for k in el}}
            if games.get("DH"):
                p["h"]["dh"] = games["DH"]
        pt = S["pitching"].get(pid)
        if pt and pos in ("P", "TWP"):
            st = pt["stat"]
            p["p"] = {"G": st["gamesPitched"], "GS": st["gamesStarted"], "W": st["wins"], "L": st["losses"],
                      "SV": st["saves"], "IP": st["inningsPitched"], "E": eP,
                      "role": "SP" if st["gamesStarted"] * 2 > st["gamesPitched"] else "RP"}
        if awards.get(pid):
            p["aw"] = awards[pid]
        if "h" in p or "p" in p:
            players.append(p)

    final = bool(last_date) and today > last_date
    return {
        "season": season,
        "updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"),
        "final": final,
        "teams": {t["abbreviation"]: t["name"] for t in teams.values()},
        "players": players,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--season", type=int, required=True)
    ap.add_argument("--out", default=None, help="output file (default data/<season>/players.json)")
    a = ap.parse_args()

    data = build(a.season)
    if len(data["players"]) < 50:
        print(f"Only {len(data['players'])} players found for {a.season} (season not started yet?). Nothing changed.")
        return

    out = a.out or os.path.join(ROOT, "data", str(a.season), "players.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w") as f:
        json.dump(data, f, separators=(",", ":"))

    # seasons.json: list every season folder; the newest is the current season.
    sp = os.path.join(ROOT, "seasons.json")
    try:
        seasons = json.load(open(sp))
    except Exception:
        seasons = {"seasons": []}
    by = {s["year"]: s for s in seasons.get("seasons", [])}
    by[a.season] = {**by.get(a.season, {}), "year": a.season, "final": data["final"], "updated": data["updated"],
                    "live": not data["final"]}
    seasons["seasons"] = sorted(by.values(), key=lambda s: s["year"], reverse=True)
    seasons["current"] = seasons["seasons"][0]["year"]
    with open(sp, "w") as f:
        json.dump(seasons, f, indent=1)
    print(f"{a.season}: {len(data['players'])} players, final={data['final']}, updated {data['updated']}")


if __name__ == "__main__":
    main()
