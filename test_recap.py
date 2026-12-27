import unittest

import core
import recap
import summary

CFG = core.DEFAULT_CONFIG


def game(kills=5, deaths=5, assists=20, kp=.7, start=1000, **more):
    return summary.game_row({"start": start, "champion": "Ahri", "role": "NONE", "time": 1200, "kills": kills, "deaths": deaths, "assists": assists,
                             "cs": 0, "vision": 0, "early_deaths": 0, "kp": kp, "result": "Win", **more}, CFG, True)


def death(t, tag=None, guess=None, killer="Jinx", flash=False):
    return {"time": t, "killer": killer, "tag": tag, "guess": guess, "flash": flash}


class Recap(unittest.TestCase):
    def test_average_and_best(self):
        past = [game(kills=0, deaths=10, assists=k) for k in (10, 20, 30)]
        n = {x["key"]: x for x in recap.compare(game(), past)}
        self.assertEqual((n["kda"]["text"], n["kda"]["average"], n["kda"]["better"], n["kda"]["best"]), ("5,0", "2,0", True, True))
        self.assertEqual((n["deaths"]["goal"], n["deaths"]["better"]), ("nejvýš 10", True))  # míň smrtí je líp
        self.assertEqual((n["kp"]["text"], n["kp"]["better"]), ("70 %", None))  # stejné jako průměr
        first = recap.compare(game(), [])[0]
        self.assertEqual((first["average"], first["better"], first["best"]), (None, None, False))

    def test_percent_matches_the_games_table(self):
        self.assertEqual(recap.show("kp", 62.5), "63 %")

    def test_confirmed_reason_beats_the_guess(self):
        deaths = [death(100, "Gank", "Přesila"), death(200, "Gank"), death(300, None, "Přesila")]
        r = recap.build(game(), [], deaths, ["Gank", "Gank", None, "Gank"])
        self.assertEqual((r["cost"]["tag"], r["cost"]["count"], r["cost"]["times"], r["cost"]["sure"], r["cost"]["again"]), ("Gank", 2, [100, 200], True, 2))
        self.assertEqual(r["tip"][0], "Hlídej si jejich junglera")

    def test_tip_names_the_killer(self):
        r = recap.build(game(), [], [death(t, guess="Stejný soupeř", killer="Lee Sin") for t in (1, 2)])
        self.assertEqual(r["tip"][0], "Hlídej si, kde je Lee Sin")
        self.assertEqual(r["killer"], ["Lee Sin", 2])

    def test_one_death_does_not_outweigh_a_missed_goal(self):
        r = recap.build(game(kp=.3), [], [death(1, guess="Gank")])
        self.assertEqual(r["tip"][0], "Buď u víc fightů")

    def test_perfect_game(self):
        r = recap.build(game(deaths=0), [], [])
        self.assertEqual((r["cost"], r["missed"], r["tip"][0], len(r["good"])), (None, [], "Hraj dál stejně", 3))

    def test_every_reason_has_a_tip(self):
        import reasons
        self.assertEqual(set(reasons.RIFT + reasons.ARAM) - {"Jiné"}, set(recap.TIPS))
        self.assertEqual({m[0] for m in summary.METRICS + summary.METRICS_ARAM}, set(recap.GOAL_TIPS))
        self.assertIsNotNone(recap.build(game(), [], [death(1, "Jiné"), death(2, "Jiné")])["tip"])


if __name__ == "__main__":
    unittest.main()
