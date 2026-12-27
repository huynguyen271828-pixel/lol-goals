"""Vymyšlená hra ve formátu Live Client Data API, na vyzkoušení bez League."""

DEATHS = [250, 520, 900, 1380]
KILLS = [310, 760, 1210]
END = 1680


def snapshot(t: float) -> dict:
    t = min(t, END)
    me = {"riotId": "Demo Hráč#EUNE", "riotIdGameName": "Demo Hráč", "summonerName": "Demo Hráč#EUNE"}
    events = [{"EventID": 0, "EventName": "GameStart", "EventTime": 0.0}]
    for d in DEATHS:
        if d <= t:
            events.append({"EventName": "ChampionKill", "EventTime": d, "VictimName": "Demo Hráč",
                           "KillerName": "Soupeř 1", "Assisters": []})
    for k in KILLS:
        if k <= t:
            events.append({"EventName": "ChampionKill", "EventTime": k, "VictimName": "Soupeř 1",
                           "KillerName": "Demo Hráč", "Assisters": []})
    if t >= END:
        events.append({"EventName": "GameEnd", "EventTime": END, "Result": "Win"})

    players = [dict(me, championName="Ahri", team="ORDER", position="MIDDLE", scores={
        "kills": sum(k <= t for k in KILLS), "deaths": sum(d <= t for d in DEATHS),
        "assists": int(t / 260), "creepScore": max(0, int((t - 80) / 60 * 7.6)) // 10 * 10,
        "wardScore": t / 60 * 0.7})]
    for i in range(1, 5):
        players.append({"riotId": f"Spoluhráč {i}#X", "riotIdGameName": f"Spoluhráč {i}", "team": "ORDER",
                        "championName": ("Malphite", "Vi", "Caitlyn", "Nautilus")[i - 1],
                        "position": ("TOP", "JUNGLE", "BOTTOM", "UTILITY")[i - 1], "scores": {"kills": int(t / 420)}})
    second = [("SummonerTeleport", "Teleport"), ("SummonerSmite", "Smite"), ("SummonerDot", "Ignite"),
              ("SummonerHeal", "Heal"), ("SummonerExhaust", "Exhaust")]
    names = ["Garen", "Lee Sin", "Annie", "Jinx", "Leona"]
    roles = ["TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY"]
    spell = lambda key, name: {"displayName": name, "rawDisplayName": f"GeneratedTip_SummonerSpell_{key}_DisplayName"}
    for p, key in zip(players[1:], (0, 1, 3, 2)):
        p["summonerSpells"] = {"summonerSpellOne": spell(*second[key]), "summonerSpellTwo": spell("SummonerFlash", "Flash")}
    players[0]["summonerSpells"] = {"summonerSpellOne": spell("SummonerFlash", "Flash"), "summonerSpellTwo": spell(*second[2])}
    for i in (3, 1, 5, 2, 4):  # schválně přeházené, pořadí má vzniknout z pozic
        players.append({"riotId": f"Soupeř {i}#X", "riotIdGameName": f"Soupeř {i}", "team": "CHAOS",
                        "championName": names[i - 1], "position": roles[i - 1],
                        "scores": {"kills": int(t / 400)},
                        "summonerSpells": {"summonerSpellOne": spell(*second[i - 1]),
                                           "summonerSpellTwo": spell("SummonerFlash", "Flash")}})
    bag = [(1056, "Doran's Ring"), (3020, "Sorcerer's Shoes"), (6655, "Luden's Echo"), (4645, "Shadowflame"), (3089, "Rabadon's Deathcap")]
    keys = {"Lee Sin": "LeeSin"}
    for n, p in enumerate(players):
        p.update(level=min(18, 1 + int(t / 105) - n % 2), isDead=False, respawnTimer=0.0,
                 rawChampionName="game_character_displayname_" + keys.get(p["championName"], p["championName"]),
                 items=[{"itemID": i, "displayName": name, "count": 1, "slot": k}
                        for k, (i, name) in enumerate(bag[:1 + int((t - 60 + n * 2 % 5 * 45) / 330)])])
    dead = next((d for d in DEATHS if 0 <= t - d < 25), None)
    if dead:
        players[0].update(isDead=True, respawnTimer=25.0 - (t - dead))
    return {"activePlayer": dict(me, currentGold=500.0, level=1 + int(t / 110)),
            "allPlayers": players, "events": {"Events": events},
            "gameData": {"gameMode": "CLASSIC", "gameTime": float(t), "mapNumber": 11}}
