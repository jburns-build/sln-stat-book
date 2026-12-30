#!/usr/bin/env python3
"""Aggregate per-player REGULAR-SEASON totals from the per-game box scores.

Why: the league publishes rebounds/assists/steals/blocks/turnovers only as
per-game averages rounded to 0.1, so career sums derived from them carry ±0.05×G
error per season (enough to scramble close leaderboard orderings). The box
scores carry exact per-game lines — including minutes and personal fouls,
published nowhere else. Summing them gives EXACT season and career totals.

Coverage: boxes exist for 1999 + 2001–2037 + current. 1996 has no archive at
all; 1997, 2000 and 2005 have day scoreboards but no per-game box files (same
gap as the All-Star boxes). Careers spanning those years stay hybrid.

Layout: /history/{code}/leagueschedule.htm links ./boxes/day{D}.htm for every
REGULAR-SEASON day (playoff days live in the same boxes/ dir but are not on the
league schedule — that's the boundary). Each day page links {D}-{G}.html per
game; each box has two team tables whose columns are read from the header row
(REB split into REB/OR/DR starting with the 2043 playoffs).

Output: data/box_agg.json
  {"seasons": {code: {"players": {pid: [g,min,reb,ast,stl,blk,to,pf]
                                  (+[oreb,dreb] for OR/DR-era boxes)},
               "days_done": D, "games": N, "complete": bool}}}
Historical seasons are final once complete (never refetched). The live season
resumes from its day cursor; a day is merged only after every one of its boxes
parsed, so a crash can't double-count.
"""
import json, os, re, sys, time, urllib.request, urllib.error

UA = {"User-Agent": "Mozilla/5.0 (research audit; polite)"}
B = "https://www.simleaguenirvana.com"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = f"{ROOT}/data/box_agg.json"
SLEEP = 0.35
# box-era seasons, newest first so the modern leaderboards firm up earliest;
# "current" leads because it's small and keeps the live season fresh
from season import archived_codes
NO_BOX = {"96", "97", "00", "05"}   # seasons with no per-game box files upstream
SEASONS = ["current"] + [c for c in reversed(archived_codes()) if c not in NO_BOX]
ONLY = [a.split("=", 1)[1] for a in sys.argv if a.startswith("--only=")]
if ONLY:
    SEASONS = [s for s in SEASONS if s in ONLY[0].split(",")]
BUDGET = float(os.environ.get("BOXES_BUDGET_SECONDS", "0"))
START = time.monotonic()


def fetch(url, attempts=3, timeout=25):
    for i in range(attempts):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
                return r.read().decode("latin-1") if r.status == 200 else None
        except urllib.error.HTTPError:
            return None
        except Exception:
            if i == attempts - 1:
                return None
            time.sleep(2 * (i + 1))


def base(code):
    return B if code == "current" else f"{B}/history/{code}"


def sched_days(code):
    """Regular-season day numbers, from the league schedule's box links."""
    h = fetch(f"{base(code)}/leagueschedule.htm")
    if not h:
        return None
    return sorted({int(m) for m in re.findall(r"boxes/day(\d+)\.htm", h)})


# Player names in the boxes are UNLINKED plain text (same as the All-Star
# boxes), so records key on (name, team-nickname); the join back to player ids
# happens against the roster dataset by (season, name) — only 5 (season, name)
# pairs in 42 seasons are ambiguous, and those fall back to derived totals.
#
# Column layouts vary by era, so each table's header row is read rather than
# assumed. Through the 2043 regular season a line is
#   Name POS MIN FG FGA 3P 3PA FT FTA REB A PF ST TO BL PTS
# and from the 2043 playoffs on (first seen day 161), OR and DR follow REB.
# Reading the header makes both parse exactly, and makes any future reshuffle
# fail loudly (skipped tables, counted below) instead of silently summing the
# wrong columns.
REQ = ("MIN", "REB", "A", "PF", "ST", "TO", "BL", "PTS")   # stats this cache keeps


def parse_box(html, agg):
    """Add one game's lines into agg[name][team] = [g,min,reb,ast,stl,blk,to,pf]
    (+ [oreb,dreb,pts] appended when the box carries OR/DR columns — consumers
    index 0-7, so the extension is append-only and backward-compatible; pts
    rides along so per-team scoring splits exist for the OR/DR era)."""
    cells = [re.sub("<[^>]+>", "", c).replace("&nbsp;", " ").strip()
             for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", html, re.I | re.S)]
    cells = [c for c in cells if c]
    n, i, team = 0, 0, ""
    ix, ncols, has_ord = None, 0, False
    while i < len(cells):
        # team stat-table header: Nickname, POS, MIN, ... PTS — map the columns
        if i + 2 < len(cells) and cells[i + 1] == "POS" and cells[i + 2] == "MIN":
            team = cells[i]
            cols, j = [], i + 1
            while j < len(cells) and cells[j] != "PTS" and len(cols) < 25:
                cols.append(cells[j]); j += 1
            if j < len(cells) and cells[j] == "PTS":
                cols.append("PTS"); j += 1
            if all(k in cols for k in REQ):
                ix = {c: k for k, c in enumerate(cols)}   # POS=0, MIN=1, ...
                ncols = len(cols)
                has_ord = "OR" in ix and "DR" in ix
            else:                                          # unrecognized layout
                ix = None
                print(f"    !! unrecognized box header {cols[:20]} — table skipped")
            i = j
            continue
        # player record: Name + POS + (ncols-1) ints (Totals/DNP fail the guards)
        if (ix and i + ncols < len(cells) and re.fullmatch(r"[A-Z]{1,2}", cells[i + 1])
                and all(re.fullmatch(r"-?\d+", v) for v in cells[i + 2:i + 1 + ncols])):
            vals = cells[i + 1:i + 1 + ncols]
            if int(vals[ix["MIN"]]) > 0:              # played
                a = agg.setdefault(cells[i], {}).setdefault(team, [0] * (11 if has_ord else 8))
                if has_ord and len(a) == 8:           # old-format entry, new box
                    a.extend([0, 0, 0])
                a[0] += 1; a[1] += int(vals[ix["MIN"]])
                a[2] += int(vals[ix["REB"]]); a[3] += int(vals[ix["A"]])
                a[4] += int(vals[ix["ST"]]); a[5] += int(vals[ix["BL"]])
                a[6] += int(vals[ix["TO"]]); a[7] += int(vals[ix["PF"]])
                if has_ord:
                    a[8] += int(vals[ix["OR"]]); a[9] += int(vals[ix["DR"]])
                    a[10] += int(vals[ix["PTS"]])
            n += 1
            i += 1 + ncols
            continue
        i += 1
    return n


def merge_day(s, day_agg):
    """Merge one clean day into the season — lists are variable-length now
    (8 pre-OR/DR, 11 after), so the width comes from the incoming line."""
    for name, teams in day_agg.items():
        for tm, a in teams.items():
            t = s["players"].setdefault(name, {}).setdefault(tm, [0] * len(a))
            if len(t) < len(a):
                t.extend([0] * (len(a) - len(t)))
            for j in range(len(a)):
                t[j] += a[j]


def offseason_carryover():
    """True during the between-seasons window when the top-level pages still
    serve LAST season's content — scraping "current" then would ingest the old
    season's games as the new one. build_players_dataset detects and flags it."""
    p = f"{ROOT}/out/players_dataset.json"
    if not os.path.exists(p):
        return False
    for s in json.load(open(p)).get("seasons", []):
        if s["key"] == "current":
            return not s.get("played", True)
    return False


def main():
    data = json.load(open(OUT)) if os.path.exists(OUT) else {"seasons": {}}
    # Rollover guard: "current" is stamped with the season year it holds. When
    # the league archives that season, current_year() moves past the stamp and
    # the blob must be RESET — otherwise its day cursor (120) blocks the new
    # season from ever aggregating, and the stale totals keep being served as
    # live (the leftover-ingestion hazard, third variant). The finished season
    # itself is rebuilt under its own code from /history/, so nothing is lost.
    from season import current_year
    cur = data["seasons"].get("current")
    if cur and cur.get("year") != current_year():
        print(f"rollover: resetting 'current' (held {cur.get('year', 'unstamped')}, "
              f"league is now on {current_year()})")
        data["seasons"]["current"] = {"players": {}, "days_done": 0, "games": 0,
                                      "complete": False, "year": current_year()}
        json.dump(data, open(OUT, "w"), separators=(",", ":"))
    skip_current = offseason_carryover()
    if skip_current:
        print("offseason carryover — skipping the live season this run")
    fetches = 0
    for code in SEASONS:
        if code == "current" and skip_current:
            continue
        s = data["seasons"].setdefault(code, {"players": {}, "days_done": 0,
                                              "games": 0, "complete": False})
        if code == "current":
            s["year"] = current_year()         # stamp for the rollover guard
        if s["complete"] and code != "current":
            continue
        days = sched_days(code); time.sleep(SLEEP)
        if days is None:
            print(f"s{code}: no league schedule — skipped"); continue
        todo = [d for d in days if d > s["days_done"]]
        if not todo:
            print(f"s{code}: up to date (day {s['days_done']}, {s['games']} games)")
            continue
        print(f"s{code}: {len(todo)} days to fetch (through day {days[-1]})", flush=True)
        failed = []
        for d in todo:
            if BUDGET and (time.monotonic() - START) > BUDGET:
                print(f"  budget hit — stopping at s{code} day {s['days_done']}")
                json.dump(data, open(OUT, "w"), separators=(",", ":"))
                return
            h = fetch(f"{base(code)}/boxes/day{d}.htm"); time.sleep(SLEEP); fetches += 1
            if h is None:
                if code == "current":
                    break                              # not published yet
                print(f"  !! s{code} day {d}: day page fetch failed — retrying at season end")
                failed.append(d)
                continue
            links = re.findall(rf"href=\"({d}-\d+\.html)\"", h)
            if not links:
                if code == "current":
                    # Either the unplayed frontier, or an exhibition-only day
                    # (All-Star break) whose page never gains game links. Peek
                    # at the next scheduled day: if it has boxes, this day is
                    # final — advance past it instead of stalling forever here
                    # (the day-59 freeze of 2041 was exactly this).
                    nxt = next((n for n in days if n > d), None)
                    nh = fetch(f"{base(code)}/boxes/day{nxt}.htm") if nxt else None
                    time.sleep(SLEEP)
                    if nh and re.findall(rf"href=\"({nxt}-\d+\.html)\"", nh):
                        s["days_done"] = d
                        continue
                    break                              # truly unplayed — revisit next run
                s["days_done"] = d                     # historical 0-game day is final
                continue
            day_agg = {}
            lost = []
            for g in links:
                bh = fetch(f"{base(code)}/boxes/{g}"); time.sleep(SLEEP); fetches += 1
                if bh is None or parse_box(bh, day_agg) == 0:
                    if code == "current":
                        lost = None                    # not final yet — retry next run
                        break
                    lost.append(g)                     # upstream hole — salvage the rest
            if lost is None:
                break
            if lost:
                print(f"  !! s{code} day {d}: lost {lost} (missing upstream) — salvaged {len(links)-len(lost)} games")
                s.setdefault("lost", []).extend(lost)
            merge_day(s, day_agg)                      # merge only after a clean day
            s["days_done"] = d
            s["games"] += len(links) - len(lost)
            if d % 20 == 0:
                json.dump(data, open(OUT, "w"), separators=(",", ":"))
                print(f"  s{code} day {d}: {s['games']} games, "
                      f"{len(s['players'])} players ({fetches} fetches)", flush=True)
        # second chance for days that failed mid-run (never merged, so safe)
        for d in list(failed):
            h = fetch(f"{base(code)}/boxes/day{d}.htm"); time.sleep(SLEEP); fetches += 1
            links = re.findall(rf"href=\"({d}-\d+\.html)\"", h) if h else []
            day_agg, ok = {}, bool(links)
            for g in links:
                bh = fetch(f"{base(code)}/boxes/{g}"); time.sleep(SLEEP); fetches += 1
                if bh is None or parse_box(bh, day_agg) == 0:
                    ok = False
                    break
            if ok:
                merge_day(s, day_agg)
                s["games"] += len(links)
                failed.remove(d)
                print(f"  s{code} day {d}: recovered on retry")
        if failed:
            print(f"  !! s{code}: days {failed} STILL missing — season left incomplete")
        if code != "current" and s["days_done"] >= days[-1] and not failed:
            s["complete"] = True
        json.dump(data, open(OUT, "w"), separators=(",", ":"))
        print(f"s{code} done: {s['games']} games, {len(s['players'])} players, "
              f"complete={s['complete']}", flush=True)
    done = sum(1 for v in data["seasons"].values() if v["complete"])
    print(f"TOTAL: {fetches} fetches this run; {done} seasons complete")


if __name__ == "__main__":
    main()
