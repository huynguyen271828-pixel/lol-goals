"""Každý text, který uživatel uvidí, má anglické znění a v en.json nic nepřebývá."""
import ast
import json
import re
import unittest
from html.parser import HTMLParser
from pathlib import Path

import core
import demo
import jazyk
import reasons
import recap
import summary

HERE = Path(__file__).resolve().parent
PAGES = ["prehled.html", "report.html", "souhrn.html", "zive.html"]
CZECH = re.compile("\\} (?:z|v|u|na|do|od|proti) |[áčďéěíňóřšťúůýžÁČĎÉĚÍŇÓŘŠŤÚŮÝŽ]")
SAME = {"Čeština"}  # název jazyka se nepřekládá
STORED = {"Nepoužitý Flash"}  # porovnání s uloženým důvodem


def literals(src: str, i: int = 0, out: list | None = None, nested: bool = False):
    """Textové literály v JS jako (začátek, klíč). V šablonách jsou místo hodnot {0}, {1}…"""
    out, braces, before = [] if out is None else out, 0, ""
    while i < len(src):
        c = src[i]
        if src.startswith("//", i):
            i = src.find("\n", i) if "\n" in src[i:] else len(src)
            continue
        if c in "\"'":
            j = i + 1
            while src[j] != c:
                j += 2 if src[j] == "\\" else 1
            out.append((i, src[i + 1:j]))
            i, before = j + 1, c
            continue
        if c == "`":
            at, j, key, n = i, i + 1, "", 0
            while src[j] != "`":
                if src.startswith("${", j):
                    j, key, n = literals(src, j + 2, out, True)[1] + 1, key + f"{{{n}}}", n + 1
                else:
                    key, j = key + src[j], j + 1
            out.append((at, key))
            i, before = j + 1, c
            continue
        if c == "/" and before and before in "(=,:;!&|?{}[":  # regulární výraz
            i += 1
            while src[i] != "/":
                i = src.index("]", i) if src[i] == "[" else i + 2 if src[i] == "\\" else i + 1
        elif c == "{":
            braces += 1
        elif c == "}":
            if nested and not braces:
                break
            braces -= 1
        before, i = before if c.isspace() else c, i + 1
    return out, i


class Texts(HTMLParser):
    """Texty napsané přímo v HTML."""

    def __init__(self, page: str):
        super().__init__()
        self.found, self.skip = set(), False
        self.feed(page)

    def handle_starttag(self, tag, attrs):
        self.skip = tag in ("script", "style")
        self.found |= {v for k, v in attrs if k in ("aria-label", "placeholder", "title")}

    def handle_endtag(self, tag):
        self.skip = False

    def handle_data(self, data):
        if not self.skip and re.search(r"\w", data):
            self.found.add(data.strip())


def in_javascript() -> tuple[set, set]:
    """(použité klíče, české texty mimo tr a plural)"""
    used, loose = set(), set()
    for name in ["panel.js", *PAGES]:
        text = (HERE / name).read_text(encoding="utf-8")
        script = text[text.rindex("<script>") + 8:text.rindex("</script>")] if name in PAGES else text
        plurals = {"|".join(p) for p in re.findall(r'plural\((?:[^()"]|\([^()]*\))*"([^"]*)","([^"]*)","([^"]*)"\)', script)}
        plurals |= {"|".join(p) for p in re.findall(r'\["\w+","([^"]*)","([^"]*)","([^"]*)"\]', script)}
        forms = {form for p in plurals for form in p.split("|")}
        used |= plurals
        for at, key in literals(script)[0]:
            if script[:at].endswith(("tr(", "tr")):
                used.add(key)
            elif CZECH.search(key) and key not in forms | SAME | STORED:
                loose.add(f"{name}: {key}")
    return used, loose


def in_python() -> set:
    used = {*reasons.RIFT, *reasons.ARAM, reasons.TOWER, *(m[1] for m in summary.METRICS + summary.METRICS_ARAM)}
    used |= {text for tip in [*recap.TIPS.values(), *recap.GOAL_TIPS.values()] for text in tip}
    for file in HERE.glob("*.py"):
        if file.name.startswith("test_") or file.name == "jazyk.py":
            continue
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "t" and node.args:
                first = node.args[0]
                parts = [first.body, first.orelse] if isinstance(first, ast.IfExp) else [first]
                used |= {p.value for p in parts if isinstance(p, ast.Constant) and isinstance(p.value, str)}
    return used | {"Hraj dál stejně", "Všechny cíle jsi splnil. Můžeš si je v Nastavení zpřísnit."}


def in_html() -> set:
    return set().union(*(Texts((HERE / p).read_text(encoding="utf-8")).found for p in PAGES))


class Language(unittest.TestCase):
    def tearDown(self):
        jazyk.use("cs")

    def test_everything_has_english(self):
        javascript, loose = in_javascript()
        self.assertEqual(loose, set())
        used, table = javascript | in_python() | in_html(), jazyk.table()
        same = {k for k in used - set(table) if not CZECH.search(k)}  # Champion, KDA…
        self.assertEqual(used - set(table) - same, set())
        self.assertEqual(set(table) - used, set())
        for czech, english in table.items():
            self.assertFalse(CZECH.search(english), english)
            self.assertEqual(set(re.findall(r"\{\w+\}", czech)), set(re.findall(r"\{\w+\}", english)), czech)
            if czech.count("|") == 2:
                self.assertEqual(english.count("|"), 1, czech)

    def test_numbers_and_labels(self):
        st, cfg = core.parse(demo.snapshot(1200)), core.load_config(HERE / "neni.json")
        self.assertEqual(core.metrics(st, cfg, None)[0].target, "cíl 7,0")
        jazyk.use("en")
        self.assertEqual([m.label for m in core.metrics(st, cfg, None)], ["CS per minute", "Deaths before 10 min", "Total deaths", "Vision per minute"])
        self.assertEqual(core.metrics(st, cfg, None)[0].target, "goal 7.0")
        self.assertEqual((jazyk.thousands(12345), jazyk.percent(.456), jazyk.dec(7)), ("12,345", "46%", "7.0"))

    def test_reasons_keep_czech_keys(self):
        """Uložený důvod se s jazykem nemění, věty kolem ano."""
        jazyk.use("en")
        death = {"time": 1500, "killer": reasons.TOWER, "assists": [], "allies": 4, "enemies": 5, "gold": 0}
        one = reasons.suggest([death], "CLASSIC")[1500]
        self.assertEqual((one["tag"], one["facts"]), ("Dive pod věž", ["A tower or minions landed the last hit."]))

    def test_setting(self):
        self.assertIn(jazyk.system(), ("cs", "en"))
        self.assertEqual(core.SETTINGS["jazyk"], jazyk.LANGUAGES)
        self.assertIsNone(jazyk.words())
        jazyk.use("en")
        self.assertEqual(json.loads(json.dumps(jazyk.words())), jazyk.table())


if __name__ == "__main__":
    unittest.main()
