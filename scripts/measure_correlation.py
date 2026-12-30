"""Measure how often two PrizePicks picks in the same game hit together.

Pulls a season of ESPN box scores (free, no key) and, for each regular player and
stat, sets a stand-in line at the player's recent average (last 15 games, at least
5 played, rounded to x.5). Each game then gives an Over/Under result per pick, and
for every pair of picks in the same game we measure the correlation (phi) of their
"Over hit" results, split by: same player, teammates, opponents, and stat pair.

Results that aren't clearly different from zero (95% interval) are written as 0.
Output: app/src/lib/correlation.data.ts, read by the app's slip builder.

    python scripts/measure_correlation.py --cache /tmp/corr
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import os
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import requests

from evscan.boxscores import NBA_COLS, NFL_COLS, _num, norm_name

ESPN = "https://site.api.espn.com/apis/site/v2/sports"
LEAGUE = {"nba": "basketball/nba", "nfl": "football/nfl"}
# Only players regular enough to get a PrizePicks line (stand-in line at least this).
MIN_LINE = {"player_points": 8, "player_rebounds": 3, "player_assists": 2, "player_threes": 1,
            "player_points_rebounds_assists": 14, "player_pass_yds": 150, "player_rush_yds": 30,
            "player_reception_yds": 25, "player_receptions": 2.5}
MIN_GAMES, WINDOW = 5, 15


def pull(sport: str, start: date, end: date, cache: str) -> None:
    s, base = requests.Session(), f"{ESPN}/{LEAGUE[sport]}"
    os.makedirs(f"{cache}/{sport}", exist_ok=True)

    def get(path, **params):
        for i in range(4):
            try:
                r = s.get(base + path, params=params, timeout=30)
                r.raise_for_status()
                return r.json()
            except requests.RequestException:
                time.sleep(2 * (i + 1))
        return None

    def day(d):
        j = get("/scoreboard", dates=d.strftime("%Y%m%d")) or {}
        return [e["id"] for e in j.get("events", [])
                if e["status"]["type"]["completed"] and e.get("season", {}).get("type") != 1]

    def box(gid):
        f = f"{cache}/{sport}/{gid}.json"
        if os.path.exists(f):
            return
        j = get("/summary", event=gid)
        if j:
            json.dump({"id": gid, "date": j["header"]["competitions"][0]["date"],
                       "box": j.get("boxscore")}, open(f, "w"))

    days = [start + timedelta(i) for i in range((end - start).days + 1)]
    with ThreadPoolExecutor(4) as ex:
        ids = sorted({g for gs in ex.map(day, days) for g in gs})
        list(ex.map(box, ids))


def games(sport: str, cache: str):
    out = []
    for f in glob.glob(f"{cache}/{sport}/*.json"):
        j = json.load(open(f))
        rows: dict[str, tuple[str, dict[str, float]]] = {}
        for i, team in enumerate((j.get("box") or {}).get("players", [])):
            tid = str(team.get("team", {}).get("id", i))
            for block in team.get("statistics", []):
                labels, cat = block.get("labels") or [], (block.get("name") or "").lower()
                for a in block.get("athletes", []):
                    stats = a.get("stats") or []
                    if a.get("didNotPlay") or not stats:
                        continue
                    row = dict(zip(labels, stats))
                    v = rows.setdefault(norm_name(a["athlete"]["displayName"]), (tid, {}))[1]
                    if sport == "nba":
                        for m, cols in NBA_COLS.items():
                            x = [_num(row.get(c)) for c in cols]
                            if None not in x:
                                v[m] = sum(x)
                    else:
                        for m, (c, col) in NFL_COLS.items():
                            if c == cat and _num(row.get(col)) is not None:
                                v[m] = _num(row.get(col))
        out.append((j["date"], rows))
    return sorted(out, key=lambda g: g[0])


def measure(sport: str, cache: str) -> dict[tuple[str, str, str], tuple[int, float, float]]:
    hist: dict = defaultdict(list)
    pairs: dict = defaultdict(lambda: [0, 0, 0, 0])
    for _, rows in games(sport, cache):
        legs = []
        for p, (tid, v) in rows.items():
            for m, x in v.items():
                h = hist[(p, m)][-WINDOW:]
                if len(h) >= MIN_GAMES and sum(h) / len(h) >= MIN_LINE[m]:
                    legs.append((p, tid, m, int(x > math.floor(sum(h) / len(h)) + 0.5)))
            for m, x in v.items():
                hist[(p, m)].append(x)
        for i, a in enumerate(legs):
            for b in legs[i + 1:]:
                rel = "player" if a[0] == b[0] else "team" if a[1] == b[1] else "opp"
                s1, s2 = sorted((a[2], b[2]))
                c = pairs[(rel, s1, s2)]
                c[0] += 1; c[1] += a[3]; c[2] += b[3]; c[3] += a[3] * b[3]
    out = {}
    for key, (n, a, b, ab) in pairs.items():
        pa, pb, pab = a / n, b / n, ab / n
        den = math.sqrt(pa * (1 - pa) * pb * (1 - pb))
        if den:
            out[key] = (n, (pab - pa * pb) / den, 1 / math.sqrt(n))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", default="/tmp/corr")
    ap.add_argument("--no-pull", action="store_true")
    ap.add_argument("--out", default="app/src/lib/correlation.data.ts")
    args = ap.parse_args()
    today = date.today()
    seasons = {"nba": date(today.year if today.month >= 10 else today.year - 1, 10, 20),
               "nfl": date(today.year if today.month >= 9 else today.year - 1, 9, 1)}
    lines, games_n = [], {}
    for sport, start in seasons.items():
        if not args.no_pull:
            pull(sport, start, today - timedelta(1), args.cache)
        games_n[sport] = len(glob.glob(f"{args.cache}/{sport}/*.json"))
        for (rel, s1, s2), (n, phi, se) in sorted(measure(sport, args.cache).items()):
            keep = abs(phi) > 1.96 * se
            print(f"{sport} {rel:6} {s1} / {s2}: n={n} phi={phi:+.3f} ±{1.96 * se:.3f}{'' if keep else '  (0)'}")
            if keep and rel != "player":
                lines.append(f"  '{sport}|{rel}|{s1}|{s2}': {phi:.3f},")
    with open(args.out, "w") as f:
        f.write("// Generated by scripts/measure_correlation.py: do not edit by hand.\n"
                f"// Correlation of two picks' Over results in the same game, from {games_n['nba']} NBA\n"
                f"// and {games_n['nfl']} NFL ESPN box scores (to {today - timedelta(1)}). Pairs not\n"
                "// clearly different from zero are left out (treated as 0).\n"
                "// Key: sport|team or opp|stat|stat (stats in alphabetical order).\n"
                "export const MEASURED: Record<string, number> = {\n" + "\n".join(lines) + "\n};\n")


if __name__ == "__main__":
    main()
