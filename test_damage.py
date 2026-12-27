import base64
import json
import tempfile
import threading
import unittest
import urllib.error
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import core
import damage
import summary

START = 1_798_112_000
NAMES = [{"id": i, "name": n} for i, n in enumerate(["Caitlyn", "Lux", "Jinx", "Teemo"], 1)]


def game(start=START, champion="Caitlyn", kda=(13, 10, 23), time=1053):
    return {"start": start, "champion": champion, "time": time, "kills": kda[0], "deaths": kda[1], "assists": kda[2], "role": "NONE"}


def stats(dealt, kda=(1, 1, 1)):
    return {"kills": kda[0], "deaths": kda[1], "assists": kda[2], "totalDamageDealtToChampions": dealt, "totalDamageTaken": dealt // 2}


class Fake:
    """Klient se dvěma zápasy: 77 (Caitlyn) a o 20 minut dřív 76 (Lux)."""
    base = "https://127.0.0.1:1"

    def __init__(self, broken=(), history=True, end=None):
        self.broken, self.history, self.end, self.asked = broken, history, end, []

    def get(self, path):
        self.asked.append(path)
        if "champion-summary" in path:
            return NAMES
        if "current-summoner" in path and "matches" not in path:
            return {"puuid": "ja"}
        if path == damage.LIST:
            rows = [(77, START - 90, 1060, (13, 10, 24)), (76, START - 1290, 900, (2, 5, 9))] if self.history else []
            return {"games": {"games": [{"gameId": i, "gameCreation": at * 1000, "gameDuration": n,
                                         "participants": [{"stats": stats(1, k)}]} for i, at, n, k in rows]}}
        if path == damage.EOG:
            if not self.end:
                raise urllib.error.HTTPError(path, 404, "", {}, None)
            return self.end
        number = int(path.rsplit("/", 1)[1])
        if number in self.broken:
            raise urllib.error.HTTPError(path, 500, "", {}, None)
        order = [1, 2, 3, 4] if number == 77 else [2, 1, 3, 4]
        return {"participantIdentities": [{"participantId": n, "player": {"puuid": "ja" if n == 1 else f"x{n}", "gameName": "Tajné"}} for n in range(1, 5)],
                "participants": [{"participantId": n, "championId": c, "teamId": 100 if n < 3 else 200, "stats": stats(1000 * n)}
                                 for n, c in enumerate(order, 1)]}


class Damage(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def save(self, *games):
        core._write_json(self.root / "historie_aram.json", list(games))

    def collector(self, client, playing=False):
        return damage.Collector(self.root, lambda: playing, lambda: client)

    def saved(self):
        return core._read_json(self.root / "damage.json", [])

    def test_games_get_their_own_match_without_names(self):
        self.save(game(START - 1200, "Lux", (2, 5, 9), 900), game())
        client = Fake()
        c = self.collector(client)
        c.step()
        self.assertEqual([(r["champion"], r["players"][0]["champion"], len(r["players"])) for r in self.saved()],
                         [("Lux", "Lux", 4), ("Caitlyn", "Caitlyn", 4)])
        self.assertNotIn("Tajné", (self.root / "damage.json").read_text(encoding="utf-8"))
        n = len(client.asked)
        c.step()  # všechno je doplněné, klienta už se neptá
        self.assertEqual(len(client.asked), n)

    def test_one_broken_match_does_not_block_others(self):
        self.save(game(START - 1200, "Lux", (2, 5, 9), 900), game())
        self.collector(Fake(broken=[76])).step()
        self.assertEqual([r["champion"] for r in self.saved()], ["Caitlyn"])

    def test_foreign_match_is_not_used(self):
        self.save(game(START + 5000), game(champion="Jinx"), game(kda=(0, 0, 0)))
        self.collector(Fake()).step()
        self.assertEqual(self.saved(), [])

    def test_mode_missing_in_history_uses_end_screen(self):
        def player(champion, dealt, me=False):
            return {"championId": champion, "isLocalPlayer": me, "stats": {
                "CHAMPIONS_KILLED": 13, "NUM_DEATHS": 10, "ASSISTS": 23, "TOTAL_DAMAGE_DEALT_TO_CHAMPIONS": dealt, "TOTAL_DAMAGE_TAKEN": 5}}
        end = {"gameLength": 1055, "teams": [{"teamId": 100, "players": [player(2, 10), player(1, 30, True)]}, {"teamId": 200, "players": [player(3, 7)]}]}
        self.save(game())
        self.collector(Fake(history=False, end=end)).step()
        self.assertEqual([p["dealt"] for p in self.saved()[0]["players"] if p["me"]], [30])

    def test_quiet_during_game_and_gives_up(self):
        self.save(game(START + 5000))
        client = Fake()
        self.collector(client, playing=True).step()
        self.assertEqual(client.asked, [])
        c = self.collector(client)
        for _ in range(damage.TRIES + 5):
            c.step()
        self.assertEqual(client.asked.count(damage.LIST), damage.TRIES)
        self.save(game(START + 5000), game())  # nová hra: zase se zeptá
        c.step()
        self.assertEqual([r["champion"] for r in self.saved()], ["Caitlyn"])
        self.collector(None).step()  # klient neběží

    def test_lockfile_gives_address_and_password(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append((self.path, self.headers["Authorization"]))
                body = json.dumps({"ok": 1}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass
        srv = HTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(srv.server_close)
        threading.Thread(target=srv.handle_request, daemon=True).start()
        (self.root / "lockfile").write_text(f"LeagueClient:12:{srv.server_address[1]}:heslo:http", encoding="utf-8")
        self.assertEqual(damage.Client(self.root).get("/x"), {"ok": 1})
        self.assertEqual(seen, [("/x", "Basic " + base64.b64encode(b"riot:heslo").decode())])

    def test_summary_row(self):
        p = lambda team, dealt, me=False: {"champion": "Lux", "team": team, "dealt": dealt, "taken": 5, "me": me}
        d = summary.damage_row([p(100, 3000, True), p(100, 9000), p(200, 50)], 10)
        self.assertEqual((d["share"], d["rank"], d["per_min"], [len(t) for t in d["teams"]]), (25, 2, 300, [2, 1]))
        self.assertIsNone(summary.damage_row(None, 10))


if __name__ == "__main__":
    unittest.main()
