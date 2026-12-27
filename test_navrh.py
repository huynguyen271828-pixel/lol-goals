import unittest

import navrh

# číslo: (cena, z čeho, vede dál, druh)
SHOP = {n: {"cena": c, "jmeno": f"item {n}", "z": [str(p) for p in z], "dal": dal, "druh": druh} for n, (c, z, dal, druh) in {
    "1001": (300, [], True, ["Boots"]), "3006": (1100, [1001, 1042, 1042], True, ["Boots"]), "3172": (1100, [3006], False, []),
    "1042": (250, [], True, ["AttackSpeed"]), "1038": (1300, [], True, ["Damage"]), "1036": (350, [], True, ["Damage"]),
    "1055": (450, [], False, ["Damage"]), "3035": (1450, [1036, 1036], True, ["Damage"]),
    "3031": (3500, [1038, 1036], False, ["Damage"]), "3036": (3300, [3035], False, ["Damage"]), "3033": (3200, [3035], False, ["Damage"]),
    "6672": (3000, [1042, 1036], False, ["Damage"]), "3004": (2900, [], False, ["Damage"]), "3072": (3400, [1038], False, ["Damage"]),
    "3089": (3500, [], False, ["SpellDamage"]), "3115": (2900, [1042], False, ["SpellDamage"]), "3157": (3250, [], False, ["SpellDamage"]),
    "3124": (3000, [], False, ["Damage", "SpellDamage"])}.items()}


def plan(*mine, core=(6672, 3031, 3036), later=(3033, 3072, 3089)):
    make = lambda ids: [{"id": i, "name": f"item {i}", "share": 1} for i in ids]
    build = {"state": "ready", "start": make([1055]), "boots": make([3006]), "core": make(core), "later": make(later), "ordered": True, "skills": ["Q"]}
    return navrh.plan(build, [{"itemID": i, "count": 1} for i in mine], SHOP)


def ids(d, key):
    return [i["id"] for i in d[key]]


class Plan(unittest.TestCase):
    def test_nothing_yet(self):
        d = plan()
        self.assertEqual([ids(d, k) for k in ("start", "boots", "have", "next", "others")], [[1055], [3006], [], [6672, 3031, 3036], [3033, 3072, 3089]])

    def test_continues_from_an_unusual_item(self):
        d = plan(1055, 3115, 6672)
        self.assertEqual([(i["id"], i["usual"]) for i in d["have"]], [(3115, False), (6672, True)])
        self.assertEqual((ids(d, "next"), ids(d, "start")), ([3031, 3036, 3072], []))

    def test_items_that_exclude_each_other(self):
        self.assertEqual(ids(plan(3033), "next") + ids(plan(3033), "others"), [6672, 3031, 3072, 3089])  # LDR po Mortal Reminder nejde

    def test_started_item_goes_first_and_shows_what_is_left(self):
        d = plan(1038)
        self.assertEqual([(i["id"], i["left"]) for i in d["next"]], [(3031, 2200), (6672, 3000), (3036, 3300)])
        self.assertEqual(d["others"][1]["left"], 2100)  # kdybys tu součástku dal sem
        self.assertEqual([(i["id"], i["left"]) for i in plan(1036)["next"]], [(6672, 2650), (3031, 3500), (3036, 3300)])  # jedna se nepočítá dvakrát

    def test_nested_parts(self):
        self.assertEqual(plan(1036, 1036, 6672, 3031)["next"][0]["left"], 2600)
        self.assertEqual(plan(3035, 6672, 3031)["next"][0]["left"], 1850)

    def test_boots(self):
        self.assertEqual(plan(1001, 1042)["boots"][0]["left"], 550)
        for owned in (3006, 3172, 223006):  # i vylepšené a z dočasných režimů
            self.assertEqual(plan(owned)["boots"], [])

    def test_same_style_first(self):
        core, later = (6672, 3031, 3124), (3157, 3072)
        self.assertEqual(ids(plan(3115, 3089, core=core, later=later), "next"), [3124, 3157, 6672])
        self.assertEqual(ids(plan(3115, core=core, later=later), "next"), [6672, 3031, 3124])  # jeden item styl neurčí
        self.assertTrue(plan(3115, 3089, core=(6672,), later=(3031,))["off_style"])

    def test_full_build_and_stacked_item(self):
        d = plan(6672, 3031, 3036, 3042, 3089, 3006)
        self.assertEqual((d["full"], d["next"], ids(d, "others"), ids(d, "have")), (True, [], [3072], [6672, 3031, 3036, 3004, 3089]))

    def test_without_recipes(self):
        build = {"start": [], "boots": [], "core": [{"id": 1, "name": "a"}, {"id": 2, "name": "b"}], "later": [], "skills": []}
        d = navrh.plan(build, [{"itemID": 1}], {})
        self.assertEqual((ids(d, "have"), d["next"]), ([1], [{"id": 2, "name": "b", "gold": None, "left": None}]))


if __name__ == "__main__":
    unittest.main()
