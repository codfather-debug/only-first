"""Choice 1 and Choice 2: the two likeliest first-basket scorers for an NBA game.

Built only from games played before this one (same season):

  1. Which team scores first. Each team's opening-tip win rate (head to head),
     how often it scores first after winning or losing the tip, pulled toward
     the league rate. Trusted halfway (TEAM_TRUST): it predicts, but weakly.
  2. Which player. The team's likely starters (last game's starting five, swapping
     in the next most-used player for anyone ESPN lists as out), each weighted by
     an equal mix of: share of the starters' shot attempts, share of the team's
     first shot of the game, and share of the team's first baskets. Pulled toward
     an even split (PLAYER_TRUST), because first baskets are close to random.

  P(player scores first) = P(team scores first) * his share.

TEAM_TRUST and PLAYER_TRUST were fit on this season's games (Oct to Dec 2026) so
the percentages match how often picks actually hit. The record on the site is
the real test: "live" picks were locked before tip-off; "backtest" picks were
made afterwards from earlier games only and can't know who sat out that night.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone

VERSION = 2
TIP_PRIOR = 5          # pseudo-games at 50% for a team's tip win rate
FIRST_PRIOR = 6        # pseudo-games at the league rate for "scores first after the tip"
TEAM_TRUST = 0.5       # 0 = every team 50/50, 1 = trust the tip/first model fully
PLAYER_TRUST = 0.75    # 0 = every starter equal, 1 = trust usage/first-shot shares fully
STARTERS_SHARE = 0.9   # starters score about 90% of first baskets
SHARE_PRIOR = 5        # pseudo-games spread evenly over the five starters
MIN_GAMES = 5          # both teams need this many finished games before we pick


def _season(day: str) -> int:
    return int(day[:4]) if int(day[4:6]) >= 8 else int(day[:4]) - 1


def history(store: dict, before_start: str, day: str) -> list[dict]:
    """Finished NBA games with a known first scorer, same season, that started before `before_start`."""
    season = _season(day)
    out = [g for g in store["games"].values()
           if g.get("league") == "nba" and g.get("final") and g.get("first")
           and _season(g["date"]) == season and (g.get("start") or "") < before_start]
    return sorted(out, key=lambda g: g["start"])


def _tip(g: dict) -> str | None:
    return (g.get("tip") or {}).get("team")


def fair(p: float) -> str:
    if p <= 0:
        return ""
    if p >= 0.5:
        return f"-{round(100 * p / (1 - p))}"
    return f"+{round(100 * (1 - p) / p)}"


def team_first_prob(hist: list[dict], home: str, away: str) -> float:
    """Probability the home team scores first (before TEAM_TRUST)."""
    tipped = [g for g in hist if _tip(g)]
    league = (sum(_tip(g) == g["first"]["team"] for g in tipped) / len(tipped)) if len(tipped) >= 20 else 0.61

    def rates(team: str) -> tuple[float, float, float]:
        games = [g for g in tipped if team in (g["home"], g["away"])]
        won = [g for g in games if _tip(g) == team]
        lost = [g for g in games if _tip(g) != team]
        tip = (len(won) + TIP_PRIOR * 0.5) / (len(games) + TIP_PRIOR)
        after_won = (sum(g["first"]["team"] == team for g in won) + FIRST_PRIOR * league) / (len(won) + FIRST_PRIOR)
        after_lost = (sum(g["first"]["team"] == team for g in lost) + FIRST_PRIOR * (1 - league)) / (len(lost) + FIRST_PRIOR)
        return tip, after_won, after_lost

    th, hw, hl = rates(home)
    ta, aw, al = rates(away)
    p_home_tip = th * (1 - ta) / (th * (1 - ta) + ta * (1 - th))   # log5
    home_first = p_home_tip * hw + (1 - p_home_tip) * hl
    away_first = (1 - p_home_tip) * aw + p_home_tip * al
    return (home_first + (1 - away_first)) / 2


def _team_games(hist: list[dict], team: str) -> list[dict]:
    return [g for g in hist if team in (g["home"], g["away"]) and (g.get("open") or {}).get(team)]


def starters(hist: list[dict], team: str, eligible: set[str] | None) -> list[str]:
    """Last game's starting five, with anyone not eligible swapped for the most-used available player."""
    tg = _team_games(hist, team)
    if not tg:
        return []
    five = list(tg[-1]["open"][team]["starters"])
    if eligible is None:
        return five
    keep = [p for p in five if p in eligible]
    if len(keep) < 5:
        use: Counter = Counter()
        for g in tg[-5:]:
            for pid, row in g["open"][team]["box"].items():
                use[pid] += row[1]
        for pid, _ in use.most_common():
            if len(keep) >= 5:
                break
            if pid in eligible and pid not in keep:
                keep.append(pid)
    return keep


def shares(hist: list[dict], team: str, eligible: set[str] | None) -> dict[str, dict]:
    """{player_id: {"player", "share", "firsts"}} for a team's likely starters."""
    tg = _team_games(hist, team)
    five = starters(hist, team, eligible)
    if not five:
        return {}
    fga, first_shot, first_fg, names = Counter(), Counter(), Counter(), {}
    for g in tg:
        o = g["open"][team]
        for pid, row in o["box"].items():
            fga[pid] += row[1]
            if len(row) > 2 and row[2]:
                names[pid] = row[2]
        if o.get("first_fga"):
            first_shot[o["first_fga"]] += 1
    for g in hist:
        f = g["first"]
        if f["team"] == team and f.get("scorer_id"):
            first_fg[f["scorer_id"]] += 1
            names.setdefault(f["scorer_id"], f["scorer"])
    n, nf = len(tg), sum(first_fg.values())
    tot = sum(fga[p] for p in five) or 1
    raw = {}
    for p in five:
        use = fga[p] / tot
        shot = (first_shot[p] + SHARE_PRIOR / 5) / (n + SHARE_PRIOR)
        made = (first_fg[p] + SHARE_PRIOR / 5) / (nf + SHARE_PRIOR)
        raw[p] = (use + shot + made) / 3
    z = sum(raw.values()) or 1
    even = STARTERS_SHARE / 5
    return {p: {"player": names.get(p, ""), "firsts": first_fg[p],
                "share": even + PLAYER_TRUST * (STARTERS_SHARE * v / z - even)}
            for p, v in raw.items()}


def make(store: dict, game: dict, rosters: dict[str, set[str]] | None = None, source: str = "live") -> dict | None:
    """Choice 1 and 2 for an NBA game, or None if there isn't enough history yet.

    rosters: {team_abbr: athlete ids on the team and not listed as out}. Without
    rosters (backtests), last game's starters are used as they were.
    """
    hist = history(store, game["start"], game["date"])
    home, away = game["home"], game["away"]
    for team in (home, away):
        if len(_team_games(hist, team)) < MIN_GAMES:
            return None
    p_home = 0.5 + TEAM_TRUST * (team_first_prob(hist, home, away) - 0.5)
    cands = []
    for team, p_team in ((home, p_home), (away, 1 - p_home)):
        eligible = rosters.get(team) if rosters else None
        for pid, o in shares(hist, team, eligible).items():
            if not o["player"]:
                continue
            p = p_team * o["share"]
            cands.append({"player": o["player"], "id": pid, "team": team, "p": round(p, 4),
                          "fair": fair(p), "firsts": o["firsts"]})
    cands.sort(key=lambda c: -c["p"])
    if len(cands) < 2:
        return None
    return {"v": VERSION, "source": source,
            "made": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "team_first": {home: round(p_home, 3), away: round(1 - p_home, 3)},
            "choices": cands[:2]}


def grade(game: dict) -> list[bool]:
    """[choice1_hit, choice2_hit]; empty until the game has a first scorer and picks."""
    picks, first = game.get("picks"), game.get("first")
    if not picks or not first or not picks.get("choices"):
        return []
    fid = first.get("scorer_id")
    return [(c["id"] == fid) if fid else (c["player"] == first.get("scorer")) for c in picks["choices"]]
