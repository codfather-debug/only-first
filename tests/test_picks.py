import unittest

from only_first import picks


def game(i, home, away, first_team, scorer_id, tip, starters_home, starters_away, day="20261201"):
    box = lambda five: {p: [10, 10 if p == five[0] else 5, f"P{p}"] for p in five}
    return {"league": "nba", "id": str(i), "date": day, "start": f"2026-12-01T{i:02d}:00Z",
            "home": home, "away": away, "final": True, "state": "post",
            "first": {"team": first_team, "scorer_id": scorer_id, "scorer": f"P{scorer_id}"},
            "tip": {"team": tip},
            "open": {home: {"starters": starters_home, "box": box(starters_home), "first_fga": starters_home[0]},
                     away: {"starters": starters_away, "box": box(starters_away), "first_fga": starters_away[0]}}}


A5, B5 = ["a1", "a2", "a3", "a4", "a5"], ["b1", "b2", "b3", "b4", "b5"]


def store_with(n):
    # Team A wins every tip and its first starter scores first every time.
    gs = [game(i, "AAA", "BBB", "AAA", "a1", "AAA", A5, B5) for i in range(n)]
    return {"games": {f"nba:{g['id']}": g for g in gs}}


class TestPicks(unittest.TestCase):
    def test_two_choices_favor_the_dominant_player(self):
        s = store_with(8)
        upcoming = {"league": "nba", "id": "99", "date": "20261201", "start": "2026-12-01T23:00Z", "home": "AAA", "away": "BBB"}
        p = picks.make(s, upcoming)
        self.assertEqual([c["id"] for c in p["choices"]][:1], ["a1"])
        self.assertEqual(len(p["choices"]), 2)
        self.assertGreater(p["team_first"]["AAA"], 0.5)
        self.assertLess(p["choices"][0]["p"], 0.5)          # trust is capped: never near-certain
        self.assertTrue(p["choices"][0]["fair"].startswith("+"))

    def test_not_enough_games(self):
        s = store_with(3)
        upcoming = {"league": "nba", "id": "99", "date": "20261201", "start": "2026-12-01T23:00Z", "home": "AAA", "away": "BBB"}
        self.assertIsNone(picks.make(s, upcoming))

    def test_injured_starter_is_replaced(self):
        s = store_with(8)
        upcoming = {"league": "nba", "id": "99", "date": "20261201", "start": "2026-12-01T23:00Z", "home": "AAA", "away": "BBB"}
        rosters = {"AAA": {"a2", "a3", "a4", "a5"}, "BBB": set(B5)}   # a1 is out
        p = picks.make(s, upcoming, rosters)
        self.assertNotIn("a1", [c["id"] for c in p["choices"]])

    def test_only_earlier_games_count(self):
        s = store_with(8)
        early = {"league": "nba", "id": "99", "date": "20261201", "start": "2026-12-01T02:30Z", "home": "AAA", "away": "BBB"}
        self.assertIsNone(picks.make(s, early))   # only games 0-2 started before it

    def test_grade(self):
        g = {"picks": {"choices": [{"id": "a1", "player": "Pa1"}, {"id": "b1", "player": "Pb1"}]},
             "first": {"scorer_id": "b1", "scorer": "Pb1"}}
        self.assertEqual(picks.grade(g), [False, True])
        self.assertEqual(picks.grade({"picks": g["picks"], "first": None}), [])


if __name__ == "__main__":
    unittest.main()
