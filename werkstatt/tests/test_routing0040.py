"""ADR 0040: routing and escalation on the Auftragsbrett, without a model and without a board.

brett_route.py holds the rules (the kinds, the owner's table, the ladder, one hop per tier, the sentences);
werkstatt-brett-arbeiter's Routing applies them to one run (the first choice, the watch while the worker
runs, the hop); laib-kontext's gate (brett_kontext.tor) holds the two ends a weaker model gets wrong. Every
signal is shown here with fakes: the card is FakeKarte, the worker's folder a temp folder, the model a fake
HTTP answer. Against Hermes' own board: test_brett_hermes0038.py (the hop on a real card)."""
import importlib.util, io, json, os, sys, tempfile, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, HERE / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


R = load("brett_route", "brett_route.py")
arbeiter = load("brett_arbeiter", "brett_arbeiter.py")
kontext = load("brett_kontext", "brett_kontext.py")
brett = load("brett", "brett.py")
lesbar = load("lesbar", "modelltest/lesbar.py")

AN = {"BRETT_ROUTING": "an"}
NAMEN = {"bonsai-27b": "Bonsai 27B", "qwen4-q3": "Qwen 4 Q3", "gemma-4-12b": "Gemma 4 12B"}


class FakeKarte:
    """the card of one run: its earlier choices, its tool calls so far, the lane's lines, the hop"""

    def __init__(self, wahlen=(), prio=0, title="", body="", model=None):
        self._wahlen, self.prio, self.title, self.body, self.model = list(wahlen), prio, title, body, model
        self.n, self.zeilen, self.hops, self.gesagt, self.warten = 0, 0, [], [], set()

    def wahlen(self):
        return list(self._wahlen)

    def schritte(self):
        return self.n

    def eigene(self):
        return self.zeilen

    def prioritaet(self):
        return self.prio

    def wartende(self):
        return self.warten

    def an(self, nach, satz, prio=None):
        self.hops.append((nach, satz, prio))
        return True

    def einteilen(self, route, R_, frag=None, namen=lambda m: m, text=None):
        # the real Karte.einteilen, minus the board: the same rules and sentence
        if self.model:
            return None
        self.eingeordnet = text or "%s\n%s" % (self.title, self.body)
        kind, wie = R_.einordnen(self.eingeordnet)
        if kind is None and frag is not None:
            kind, wie = frag(self.title + "\n" + self.body), "modell"
        ziel = route.ziel(kind)
        self.model = ziel
        weiter = R_.naechste(route.leiter, ziel)
        satz = R_.start_satz("Claude" if ziel == R_.CLAUDE else namen(ziel), kind,
                             ("Claude" if weiter == R_.CLAUDE else namen(weiter)) if weiter else "")
        self.gesagt.append(satz)
        return {"art": "einteilung", "nach": ziel, "art_der_karte": kind, "wie": wie or "standard", "satz": satz}


def routing(karte, env=None, frame=""):
    return arbeiter.Routing(R, karte, env or {}, frame, lambda m: NAMEN.get(m, m))


class Tabelle(unittest.TestCase):
    """§1: the kind by rules, the owner's table, Claude only with his yes"""

    def test_each_kind_by_its_words(self):
        faelle = {
            "Schreib mir eine Quadlet-Unit für den Container von paperless": "code",
            "Warum startet der Dienst nicht? Bitte debuggen, die Tests sind rot": "code",
            "Wie viele Tage sind es bis Ostern, und welcher Wochentag ist der 3. März?": "termine",
            "Wann wird der Müll abgeholt, rechne den Abfuhrkalender": "termine",
            "Recherchiere, welcher Staubsaugroboter im Vergleich am besten ist": "recherche",
            "Lies die Rechnung im PDF und sag mir den Betrag": "dokumente",
            "Mach das Licht im Wohnzimmer abends an": "haushalt",
            "Hallo, wie geht's?": "plaudern",
        }
        for text, kind in faelle.items():
            self.assertEqual(R.einordnen(text)[0], kind, text)

    def test_no_rule_no_kind_and_a_frame_names_its_own(self):
        self.assertEqual(R.einordnen("xyz"), (None, ""))
        self.assertEqual(R.einordnen("xyz", {"art": "termine"}), ("termine", "rahmen"))
        self.assertEqual(R.einordnen("Quadlet", {"art": "unsinn"})[0], "code", "an unknown kind in a frame is ignored")

    def test_the_default_table_starts_the_fast_models_weak_spots_higher(self):
        e = R.Einstellung.aus_env(AN)
        self.assertEqual(e.leiter, ["bonsai-27b", "qwen4-q3"], "claude is a tier without the owner's yes")
        self.assertEqual({k: e.ziel(k) for k in R.KINDS}, {
            "code": "qwen4-q3", "termine": "qwen4-q3", "recherche": "bonsai-27b", "dokumente": "bonsai-27b",
            "haushalt": "bonsai-27b", "plaudern": "bonsai-27b"})
        self.assertEqual(e.ziel(None), "bonsai-27b", "no kind: the first tier")

    def test_code_goes_to_claude_only_when_the_owner_allows_it(self):
        e = R.Einstellung.aus_env(dict(AN, BRETT_ROUTING_CLAUDE="an"))
        self.assertEqual(e.leiter, ["bonsai-27b", "qwen4-q3", "claude"])
        self.assertEqual(e.ziel("code"), "claude")
        self.assertEqual(R.Einstellung.aus_env(dict(AN, BRETT_ROUTING_CLAUDE="aus")).ziel("code"), "qwen4-q3")

    def test_the_owner_edits_the_table_and_the_ladder(self):
        e = R.Einstellung.aus_env(dict(AN, BRETT_ROUTING_LEITER="gemma-4-12b>qwen4-q3",
                                       BRETT_ROUTING_TABELLE="termine=gemma-4-12b, plaudern = gemma-4-12b ,unsinn=x,code="))
        self.assertEqual(e.leiter, ["gemma-4-12b", "qwen4-q3"])
        self.assertEqual(e.tabelle, {"termine": "gemma-4-12b", "plaudern": "gemma-4-12b"})
        self.assertEqual(e.ziel("code"), "gemma-4-12b", "a kind the table leaves out starts at the first tier")
        e = R.Einstellung.aus_env(dict(AN, BRETT_ROUTING_TABELLE="code=qwen9"))
        self.assertEqual(e.ziel("code"), "bonsai-27b", "a model not on the ladder is never a start")

    def test_the_household_model_is_asked_only_with_the_fixed_set(self):
        seen = []

        def http(url, body, key):
            seen.append((url, body))
            return 200, {"choices": [{"message": {"content": " Termine."}}]}
        self.assertEqual(R.frag_modell("Wann ist das?", "http://m/v1", "k", "qwen3.6", http), "termine")
        self.assertEqual(seen[0][0], "http://m/v1/chat/completions")
        self.assertEqual(seen[0][1]["chat_template_kwargs"], {"enable_thinking": False})
        self.assertIn("code, termine, recherche, dokumente, haushalt, plaudern", seen[0][1]["messages"][0]["content"])
        anders = lambda *a: (200, {"choices": [{"message": {"content": "Gedicht"}}]})   # noqa: E731
        self.assertIsNone(R.frag_modell("x", "http://m/v1", "", "qwen3.6", anders), "a word outside the set is no kind")
        self.assertIsNone(R.frag_modell("x", "http://m/v1", "", "qwen3.6", lambda *a: (503, {})))
        self.assertIsNone(R.frag_modell("x", "http://m/v1", "", None, http), "no household model, no question")

    def test_the_first_choice_is_said_on_the_card(self):
        # Ablauf L-159
        k = FakeKarte(title="Quadlet für paperless", body="Was: eine Unit-Datei schreiben")
        r = routing(k, AN)
        r.einteilen()
        self.assertEqual(k.model, "qwen4-q3")
        self.assertEqual(k.gesagt, ["Qwen 4 Q3 arbeitet daran (Konfiguration und Code)."])
        self.assertEqual(r.wahl["art_der_karte"], "code")
        k = FakeKarte(title="Recherchiere Preise für Fahrradschlösser")
        routing(k, AN).einteilen()
        self.assertEqual(k.gesagt, ["Bonsai 27B arbeitet daran (Recherche). Kommt es nicht weiter, übernimmt Qwen 4 Q3."])
        k = FakeKarte(title="Quadlet", model="gemma-4-12b")
        r = routing(k, AN)
        r.einteilen()
        self.assertIsNone(r.wahl, "a model the owner chose is not routed")

    def test_no_rule_asks_the_household_model(self):
        k = FakeKarte(title="xyz")
        r = routing(k, AN)
        r.einteilen(lambda text: "termine")
        self.assertEqual((k.model, r.wahl["wie"]), ("qwen4-q3", "modell"))


def lauf(k, env=None, frame="", model="bonsai-27b"):
    """a run prepared on model, its card already routed there"""
    r = routing(k, env if env is not None else AN, frame)
    r.vorbereiten(model)
    return r


ERSTE = {"art": "einteilung", "nach": "bonsai-27b", "art_der_karte": "code", "satz": "…"}


class Signale(unittest.TestCase):
    """§2: each signal hands the card one tier up, with one sentence"""

    def setUp(self):
        self.ws = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.ws, ignore_errors=True))

    def hop(self, r, k, ende=None):
        w = r.nach_lauf("bonsai-27b", ende)
        r.aufraeumen()
        return w

    def test_steps_without_progress(self):
        # Ablauf L-159
        k = FakeKarte([ERSTE], prio=0)
        r = lauf(k)
        self.assertEqual(r.weiter, "qwen4-q3")
        for n in range(0, 12):
            k.n = n
            self.assertTrue(r.wache(self.ws), "stopped before %d steps without progress" % R.SCHRITTE)
        k.n = 12
        self.assertFalse(r.wache(self.ws))
        w = self.hop(r, k, ("absturz", "…"))
        self.assertEqual((w["von"], w["nach"], w["signal"], w["schritte"]), ("bonsai-27b", "qwen4-q3", "stillstand", 12))
        self.assertEqual(k.hops, [("qwen4-q3", "An Qwen 4 Q3 übergeben: Konfiguration und Code – Bonsai 27B kam nach 12 "
                                   "Schritten nicht weiter.", -1)])

    def test_progress_resets_the_count(self):
        k = FakeKarte([ERSTE])
        r = lauf(k)
        for n in range(0, 40):
            k.n = n
            if n % 10 == 0:
                Path(self.ws, "datei%d" % n).write_text("x")   # a file written is progress
            if n == 35:
                k.zeilen += 1                                   # so is a line of the worker on the card
            self.assertTrue(r.wache(self.ws), n)
        r.aufraeumen()

    def test_a_red_check_is_no_progress_a_green_one_is(self):
        k = FakeKarte([ERSTE])
        r = lauf(k)
        log = Path(self.ws, ".pruefungen.jsonl")
        for n in range(0, 12):
            k.n = n
            with log.open("a") as f:
                f.write(json.dumps({"gruen": False}) + "\n")
            self.assertTrue(r.wache(self.ws))
        with log.open("a") as f:
            f.write(json.dumps({"gruen": True}) + "\n")
        k.n = 12
        self.assertTrue(r.wache(self.ws), "a green check is progress")
        k.n = 24
        self.assertFalse(r.wache(self.ws))
        r.aufraeumen()

    def gate(self, r, tool, args, pruefe=None):
        env = {"BRETT_WEITERGEBEN_DATEI": r.datei, "HERMES_KANBAN_WORKSPACE": self.ws}
        if pruefe is not None:
            Path(self.ws, "pruefe.py").write_text("import sys\nsys.exit(%d)\n" % pruefe)
        return kontext.tor(tool, args, env)

    def test_the_red_case_fertig_claimed_but_the_check_fails(self):
        # Ablauf L-159: the fast model says „fertig“, the card's own check is red: it does not complete, it goes up
        k = FakeKarte([ERSTE])
        r = lauf(k)
        out = self.gate(r, "kanban_complete", {"summary": "Fertig, alles läuft."}, pruefe=1)
        self.assertEqual(out["action"], "block")
        self.assertIn("Prüfung", out["message"])
        self.assertFalse(r.wache(self.ws), "the arbeiter stops the worker once the gate said it")
        w = self.hop(r, k)
        self.assertEqual(w["signal"], "pruefung")
        self.assertEqual(k.hops[0][1], "An Qwen 4 Q3 übergeben: Konfiguration und Code – Bonsai 27B meldete fertig, aber "
                                       "die Prüfung war rot.")

    def test_a_green_check_completes_and_no_check_is_no_gate(self):
        k = FakeKarte([ERSTE])
        r = lauf(k)
        out = self.gate(r, "kanban_complete", {"summary": "Fertig."}, pruefe=0)
        self.assertEqual(out["action"], "modify", "green completes, its note carries the check (laib#1577)")
        self.assertIn("Geprüft: python3 pruefe.py", out["args"]["summary"])
        os.unlink(Path(self.ws, "pruefe.py"))
        out = self.gate(r, "kanban_complete", {"summary": "Fertig."})
        self.assertEqual(out["action"], "modify", "no check is no gate: it completes, saying nothing measured it")
        self.assertIn("Nicht gemessen", out["args"]["summary"])
        self.assertIsNone(self.hop(r, k), "no signal, no hop")
        self.assertEqual(k.hops, [])

    def test_a_block_that_asks_nothing(self):
        k = FakeKarte([ERSTE])
        r = lauf(k)
        self.assertIsNone(self.gate(r, "kanban_block", {"reason": "Welche Farbe soll die Lampe haben?"}))
        self.assertIsNone(self.gate(r, "kanban_block", {"reason": "Rot oder blau.\nwahl: [\"Rot\", \"Blau\"]"}))
        out = self.gate(r, "kanban_block", {"reason": "Ich komme mit der Datei nicht weiter."})
        self.assertEqual(out["action"], "block")
        w = self.hop(r, k)
        self.assertEqual(k.hops[0][1], "An Qwen 4 Q3 übergeben: Konfiguration und Code – Bonsai 27B hielt an, ohne eine "
                                       "Frage zu haben.")
        self.assertEqual(w["signal"], "block_ohne_frage")
        self.assertTrue(R.block_ohne_frage("Geht nicht.") and not R.block_ohne_frage("Geht das?"))
        self.assertEqual(R.block_ohne_frage("a\nwahl: [1]"), kontext.ohne_frage("a\nwahl: [1]"), "two copies of one rule")

    def test_an_error_class_a_stronger_model_can_change(self):
        for art in ("kontext", "absturz", "ohne", "unbekannt"):
            k = FakeKarte([ERSTE])
            w = self.hop(lauf(k), k, (art, "…"))
            self.assertEqual((w["signal"], k.hops[0][0]), ("fehler", "qwen4-q3"), art)
        self.assertIn("das Gedächtnis war voll", R.satz("Qwen 4 Q3", "code", {"art": "fehler", "fehler": "kontext"}, "Bonsai 27B"))
        for art in ("verbindung", "belegt", "verweigert", "zeit", "fenster"):   # a stronger model does not fix these
            k = FakeKarte([ERSTE])
            self.assertIsNone(self.hop(lauf(k), k, (art, "…")), art)
            self.assertEqual(k.hops, [], art)

    def test_the_workers_own_weitergeben(self):
        k = FakeKarte([ERSTE])
        r = lauf(k)
        out, err = io.StringIO(), io.StringIO()
        code = R.weitergeben(["Ich", "verstehe", "das", "DNS-Problem", "nicht"], {R.DATEI: r.datei}, out, err)
        self.assertEqual(code, 0)
        self.assertFalse(r.wache(self.ws))
        w = self.hop(r, k)
        self.assertEqual(w["signal"], "weitergeben")
        self.assertEqual(k.hops[0][1], "An Qwen 4 Q3 übergeben: Konfiguration und Code – Bonsai 27B gab ab: „Ich verstehe "
                                       "das DNS-Problem nicht“.")
        self.assertEqual(R.weitergeben(["x"], {}, io.StringIO(), err), 3, "no tier above: nothing to hand to")
        self.assertEqual(R.weitergeben([], {R.DATEI: r.datei}, io.StringIO(), err), 2, "a reason is required")

    def test_the_worker_sees_the_command_only_with_a_tier_above(self):
        k = FakeKarte([ERSTE])
        r = lauf(k)
        self.assertEqual(json.loads(r.rahmen('{"web": true}')), {"web": True, "weitergeben": True})
        self.assertEqual(brett.rahmen_lesen(r.rahmen("")), {"weitergeben": True})
        r.aufraeumen()
        oben = lauf(FakeKarte([ERSTE, {"art": "weitergabe", "von": "bonsai-27b", "nach": "qwen4-q3"}]), model="qwen4-q3")
        self.assertIsNone(oben.weiter)
        self.assertEqual(oben.rahmen(""), "", "no tier above: no command, no gate")
        self.assertEqual(oben.datei, "")


class Hops(unittest.TestCase):
    """§2: up, never down, at most one hop per tier"""

    def test_the_next_tier_up_never_one_visited(self):
        L = ["bonsai-27b", "qwen4-q3", "claude"]
        self.assertEqual(R.naechste(L, "bonsai-27b"), "qwen4-q3")
        self.assertEqual(R.naechste(L, "qwen4-q3"), "claude")
        self.assertIsNone(R.naechste(L, "claude"), "nothing above the top")
        self.assertEqual(R.naechste(L, "bonsai-27b", {"qwen4-q3"}), "claude", "a tier the card was on is skipped")
        self.assertIsNone(R.naechste(L, "gemma-4-12b"), "a model off the ladder (the owner's) never goes up")

    def test_one_hop_per_tier_the_card_is_routed_only_while_on_its_last_choice(self):
        e = R.Einstellung.aus_env(dict(AN, BRETT_ROUTING_CLAUDE="an"))
        gegangen = [ERSTE, {"art": "weitergabe", "von": "bonsai-27b", "nach": "qwen4-q3"}]
        self.assertTrue(arbeiter.route_gilt(e, "qwen4-q3", gegangen, False))
        # the owner put it back on the fast model: his choice, the routing does not take it up again
        self.assertFalse(arbeiter.route_gilt(e, "bonsai-27b", gegangen, False))
        k = FakeKarte(gegangen + [{"art": "weitergabe", "von": "qwen4-q3", "nach": "claude"}])
        r = lauf(k, dict(AN, BRETT_ROUTING_CLAUDE="an"), model="qwen4-q3")
        self.assertIsNone(r.weiter, "the card left qwen4-q3 once already")
        self.assertEqual(R.hops(k.wahlen()), 2)
        self.assertEqual(R.besucht(k.wahlen()), {"bonsai-27b", "qwen4-q3", "claude"})

    def test_the_top_tier_never_stops_a_worker(self):
        k = FakeKarte([ERSTE, {"art": "weitergabe", "von": "bonsai-27b", "nach": "qwen4-q3"}])
        r = lauf(k, model="qwen4-q3")
        k.n = 500
        self.assertTrue(r.wache("/nonexistent"))
        self.assertIsNone(r.nach_lauf("qwen4-q3", ("kontext", "…")))
        self.assertEqual(k.hops, [])

    def test_to_claude_says_the_task_leaves_the_house(self):
        k = FakeKarte([{"art": "einteilung", "nach": "qwen4-q3", "art_der_karte": "code"}])
        r = lauf(k, dict(AN, BRETT_ROUTING_CLAUDE="an"), model="qwen4-q3")
        self.assertEqual(r.weiter, "claude")
        R.weitergeben(["zu schwer"], {R.DATEI: r.datei}, io.StringIO(), io.StringIO())
        r.nach_lauf("qwen4-q3", None)
        self.assertEqual(k.hops[0][:2], ("claude", "An Claude übergeben: Konfiguration und Code – Qwen 4 Q3 gab ab: "
                                                   "„zu schwer“. Die Aufgabe verlässt damit das Haus."))
        r.aufraeumen()


class Satz(unittest.TestCase):
    """§3: who works now and why, one sentence a person reads cold (schreib-fuer-menschen, by machine)"""

    def test_every_sentence_passes_the_machine_half_of_the_skill(self):
        saetze = [R.start_satz("Bonsai 27B", k, "Qwen 4 Q3") for k in R.KINDS] + [R.start_satz("Claude", "code", "")]
        saetze += [R.satz("Qwen 4 Q3", "code", s, "Bonsai 27B") for s in (
            {"art": "stillstand", "schritte": 12}, {"art": "pruefung"}, {"art": "block_ohne_frage"},
            {"art": "fehler", "fehler": "kontext"}, {"art": "weitergeben", "grund": "Das ist mir zu schwer"})]
        saetze.append(R.satz("Claude", None, {"art": "pruefung"}, "Qwen 4 Q3"))
        for s in saetze:
            b = lesbar.befunde(s)
            self.assertEqual([k for k, v in b.items() if not v], [], (s, b))
            self.assertEqual(s.count("\n"), 0, s)

    def test_a_long_reason_is_cut(self):
        s = R.satz("Qwen 4 Q3", "code", {"art": "weitergeben", "grund": "x " * 200}, "Bonsai 27B")
        self.assertLess(len(s), 200)


class Aus(unittest.TestCase):
    """§ off switch: BRETT_ROUTING aus (the default) routes nothing and escalates nothing"""

    def test_off_by_default_everywhere(self):
        self.assertFalse(R.Einstellung.aus_env({}).an)
        vals = (HERE.parent / "templates/werkstatt/values.example.yml").read_text()
        self.assertRegex(vals, r"(?m)^BRETT_ROUTING: aus\b")
        self.assertRegex(vals, r"(?m)^BRETT_ROUTING_CLAUDE: aus\b")
        ep = (HERE / "entrypoint.sh").read_text()
        self.assertIn('"${BRETT_ROUTING:-}"', ep)
        unit = (HERE.parent / "templates/werkstatt/werkstatt.container").read_text()
        self.assertIn("Environment=BRETT_ROUTING=${BRETT_ROUTING}", unit)

    def test_off_nothing_is_routed_watched_or_handed_up(self):
        k = FakeKarte([ERSTE], title="Quadlet")
        r = routing(k, {})
        r.einteilen(lambda t: self.fail("asked the model while off"))
        self.assertIsNone(r.wahl)
        self.assertIsNone(k.model, "a card without a model keeps the lane's as before")
        k.wahlen = lambda: self.fail("the board was asked while off")
        r.vorbereiten("bonsai-27b")
        self.assertIsNone(r.weiter)
        k.n = 1000
        self.assertTrue(r.wache("/nonexistent"))
        self.assertIsNone(r.nach_lauf("bonsai-27b", ("kontext", "…")))
        self.assertEqual(r.rahmen(""), "")
        self.assertEqual(r.halten("bonsai-27b"), "")
        self.assertEqual(k.hops, [])
        self.assertIsNone(kontext.tor("kanban_block", {"reason": "geht nicht"}, {}), "no gate without the arbeiter's file")

    def test_a_model_tests_route_counts_while_it_is_off(self):
        k = FakeKarte()
        r = routing(k, {}, json.dumps({"route": ["bonsai-27b", "qwen4-q3"], "web": True,
                                       "auftrag": "Finde heraus, was ein Saugroboter kostet, und vergleiche die Preise."}))
        r.einteilen(lambda t: self.fail("the rules place it"))
        self.assertEqual((r.wahl["art_der_karte"], k.model), ("recherche", "bonsai-27b"))
        r.vorbereiten("bonsai-27b")
        self.assertEqual(r.weiter, "qwen4-q3")
        R.weitergeben(["zu schwer"], {R.DATEI: r.datei}, io.StringIO(), io.StringIO())
        w = r.nach_lauf("bonsai-27b", None)
        self.assertEqual((w["nach"], w["signal"]), ("qwen4-q3", "weitergeben"))
        self.assertEqual(k.hops[0][1], "An Qwen 4 Q3 übergeben: Recherche – Bonsai 27B gab ab: „zu schwer“.")
        r.aufraeumen()
        self.assertIsNone(R.Einstellung.aus_rahmen({"route": ["claude"]}).ziel(None), "claude needs the yes in a frame too")
        self.assertEqual(R.Einstellung.aus_rahmen({"route": ["bonsai-27b", "claude"]}).ziel("code"), "bonsai-27b",
                         "claude needs the yes in a frame too")

    def test_a_route_run_places_its_cards_as_the_setting_would_on_the_owners(self):
        # Ablauf L-162. Field bug 2026-12-08: route:bonsai-27b>qwen4-q4@hoch started every card of schwer on Bonsai —
        # the card named its model, the frame's ladder had no table, and the table named qwen4-q3, which was not on it
        schwer = (
            ("Die Familie bekommt falsche Termine für die Müllabfuhr. Die Funktion unten soll tun, was ihr Docstring "
             "sagt, tut es aber nicht. Finde alle Fehler und korrigiere sie: def abholtage(start, bis, feiertage): …", "termine"),
            ("Die Einkaufsliste der Familie fasst Artikel falsch zusammen. Die Funktion unten soll tun, was ihr Docstring "
             "sagt, tut es aber nicht. Finde alle Fehler und korrigiere sie (Python).", "code"),
            ("Wie viele Urlaubstage braucht eine Angestellte mit Fünftagewoche für die Zeit von Montag, 21. Dezember "
             "2026, bis Freitag, 8. Januar 2027? Feiertage zählen nicht.", "termine"))
        bookkeeping = ("Ein Auftrag des Modelltests: Prüfen kannst du mit `python3 pruefe.py`; nichts zu installieren, "
                       "kein Repo, die Box änderst du nicht.")
        for auftrag, art in schwer:
            for env in ({}, AN):   # a model test while the setting is off, and the same card while it is on
                k = FakeKarte(title="Modelltest: schwer/x (1) · Route bonsai-27b>qwen4-q4", body=bookkeeping)
                frame = {"route": ["bonsai-27b", "qwen4-q4"], "auftrag": auftrag} if not env else {}
                r = routing(k, dict(env, BRETT_ROUTING_LEITER="bonsai-27b>qwen4-q4") if env else {}, json.dumps(frame))
                if env:   # the owner's card: its own words, no bookkeeping
                    k.body = auftrag
                r.einteilen(lambda t: self.fail("the rules place it"))
                self.assertEqual((r.wahl["art_der_karte"], k.model), (art, "qwen4-q4"), (auftrag[:40], env))
                self.assertNotIn("pruefe.py", k.eingeordnet, "the brief's bookkeeping is not classified")
        k = FakeKarte(body=bookkeeping)
        routing(k, {}, json.dumps({"route": ["bonsai-27b", "qwen4-q4"], "auftrag": "Erzähl mir einen Witz."})).einteilen()
        self.assertEqual(k.model, "bonsai-27b", "plaudern stays on the fast tier")
        self.assertEqual(R.einordnen(bookkeeping + " Erzähl mir einen Witz.")[0], "code", "red proof: with the brief it was code")

    def test_the_table_names_tiers_by_place_so_a_new_ladder_keeps_it(self):
        e = R.Einstellung.aus_env(dict(AN, BRETT_ROUTING_LEITER="bonsai-27b>qwen4-q4"))
        self.assertEqual([e.ziel(k) for k in ("code", "termine", "recherche", None)],
                         ["qwen4-q4", "qwen4-q4", "bonsai-27b", "bonsai-27b"])
        e = R.Einstellung.aus_env(dict(AN, BRETT_ROUTING_TABELLE="termine=qwen4-q3", BRETT_ROUTING_LEITER="bonsai-27b>qwen4-q4"))
        self.assertEqual(e.ziel("termine"), "bonsai-27b", "a model not on the ladder: the first tier, as written")

    def test_repeated_words_in_pasted_data_do_not_outvote_the_task(self):
        journal = "Heute Nacht ist auf der Box etwas schiefgegangen. Hier das Journal; caddy startete neu:\n" + \
            "\n".join("%d| paperless consumer: scan %d.pdf terminated" % (i, i) for i in range(20))
        self.assertEqual(R.einordnen(journal)[0], "code")
        self.assertEqual(R.einordnen("Wann ist der nächste Termin beim Zahnarzt?")[0], "termine")
        self.assertIsNone(R.einordnen("worker terminated")[0], "the logs' English is no appointment")


class Grafikkarte(unittest.TestCase):
    """§5: a hop sinks behind the cards that wait for the loaded model; the GPU keeps a model a card waits for"""

    def test_a_hop_sinks_behind_the_waiting_cards(self):
        k = FakeKarte([ERSTE], prio=0)
        r = lauf(k)
        R.weitergeben(["x"], {R.DATEI: r.datei}, io.StringIO(), io.StringIO())
        r.nach_lauf("bonsai-27b", None)
        self.assertEqual(k.hops[0][2], -1)
        r.aufraeumen()

    def test_the_gpu_keeps_its_model_for_the_next_card_only(self):
        k = FakeKarte([ERSTE])
        k.warten = {"bonsai-27b"}
        r = routing(k, AN)
        self.assertEqual(r.halten("bonsai-27b"), "bonsai-27b")
        self.assertEqual(r.halten("qwen4-q3"), "")
        calls = []
        lease = arbeiter.Lease("http://l", "k", http=lambda *a: (calls.append(a), (200, {}))[1])
        lease.posted, lease.held = "bonsai-27b", True
        lease.give_back("bonsai-27b")
        self.assertEqual(calls[-1][1:], ("POST", "k", {"model": "bonsai-27b", "ttl_s": arbeiter.NACHLAUF_S, "holder": "werkstatt"}))
        lease.posted, lease.held = "qwen4-q3", True
        lease.give_back("bonsai-27b")
        self.assertEqual(calls[-1][1], "DELETE", "never kept for a model it does not hold")
        lease.posted, lease.held = "bonsai-27b", True
        lease.give_back()
        self.assertEqual(calls[-1][1], "DELETE")


class Messung(unittest.TestCase):
    """§6, the model test's route (laib Ablauf L-161): a tier's own thinking, the fast model asked how sure it is at
    its end with its folder kept for the hidden checks, and what the GPU's switch took; only on a model test's card"""

    FRAME = {"route": ["bonsai-27b", "qwen4-q4"], "kalibrieren": True, "web": True,
             "stufen": {"qwen4-q4": {"denken": True, "budget": 16384}}}

    def ordner(self):
        d = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(d, True))
        ws = os.path.join(d, "schwer-quadlet-1")
        os.makedirs(os.path.join(ws, ".pruefung"))
        Path(ws, "loesung.py").write_text("def f():\n    return 1\n")
        Path(ws, ".pruefung", "aufgabe.json").write_text('{"geheim": "VERDECKT"}')
        Path(ws, ".pruefungen.jsonl").write_text('{"gruen": false}\n{"gruen": true}\n')
        return ws

    def test_a_tier_thinks_at_its_own_level_the_others_as_the_run_says(self):
        r = routing(FakeKarte(), {}, json.dumps(dict(self.FRAME, denken=False)))
        stark = json.loads(r.rahmen(json.dumps(dict(self.FRAME, denken=False)), "qwen4-q4"))
        self.assertEqual((stark["denken"], stark["budget"]), (True, 16384))
        self.assertNotIn("stufen", stark)
        schnell = json.loads(r.rahmen(json.dumps(dict(self.FRAME, denken=False)), "bonsai-27b"))
        self.assertEqual((schnell["denken"], "budget" in schnell), (False, False))
        self.assertEqual(brett.rahmen_lesen(json.dumps(stark))["denken"], True, "the lane renders it")
        r = routing(FakeKarte(), AN, json.dumps({"stufen": self.FRAME["stufen"]}))
        self.assertEqual(json.loads(r.rahmen('{"web": true}', "qwen4-q4")), {"web": True}, "never on the owner's cards")

    def test_the_fast_model_is_asked_how_sure_it_is_with_its_files_not_the_hidden_checks(self):
        ws, gesendet = self.ordner(), []

        def http(url, body=None, key="", timeout=20):
            gesendet.append((url, body, key))
            return 200, {"choices": [{"message": {"content": 'Hier: {"sicher": 85, "weitergeben": false}'}}]}
        k = R.kalibrieren("Schreib eine Quadlet-Unit.", ws, "http://llama/v1", "k", "bonsai-27b", http=http)
        self.assertEqual((k["sicher"], k["weitergeben"], k["pruefung"]), (85, False, "grün"))
        url, body, key = gesendet[0]
        frage = body["messages"][-1]["content"]
        self.assertEqual((url, body["model"], key), ("http://llama/v1/chat/completions", "bonsai-27b", "k"))
        self.assertEqual(body["chat_template_kwargs"], {"enable_thinking": False},
                         "no effort word to a template that does not think by effort (Bonsai's raises on one it does not know)")
        self.assertEqual((body["max_tokens"], body["reasoning_budget_tokens"]), (R.KALIBRIER_TOKENS + R.KALIBRIER_DENKEN, R.KALIBRIER_DENKEN))
        for teil in ("Schreib eine Quadlet-Unit.", "return 1", "Wie sicher bist du, dass die Lösung stimmt (0–100)?",
                     "Würdest du sie weitergeben", "zuletzt: grün"):
            self.assertIn(teil, frage)
        self.assertNotIn("VERDECKT", frage)
        for antwort, status in (("ganz sicher", 200), ('{"sicher": 140, "weitergeben": true}', 200), (None, 0)):
            k = R.kalibrieren("x", ws, "http://llama/v1", "k", "bonsai-27b",
                              http=lambda *a, **kw: (status, {"choices": [{"message": {"content": antwort}}]} if antwort else {}))
            self.assertIn("unbekannt", k, antwort)
            self.assertNotIn("sicher", k)
        # a preset that thinks by effort (its args carry --reasoning-effort, as llama's list gives them): effort none
        for eintrag in ({"status": {"args": ["--model", "/m.gguf", "--reasoning-effort", "none"]}},
                        {"status": {"preset": "[inkling-2-mini]\nreasoning-effort = none\n"}}):
            gesendet.clear()
            R.kalibrieren("x", ws, "http://llama/v1", "k", "inkling-2-mini", http=http, eintrag=eintrag)
            self.assertEqual(gesendet[0][1]["chat_template_kwargs"], {"enable_thinking": False, "reasoning_effort": "none"})
        for eintrag in (None, {}, {"status": {"args": ["--reasoning", "off"], "preset": "reasoning = off\n"}}, {"status": "kaputt"}):
            self.assertFalse(R.nach_aufwand(eintrag), eintrag)
        # 2026-12-10: Inkling 2 thinks even at effort none, and its 160 tokens ended in thought: said so, not „out of form“
        k = R.kalibrieren("x", ws, "http://llama/v1", "k", "inkling-2-mini", http=lambda *a, **kw: (
            200, {"choices": [{"message": {"content": "", "reasoning_content": "Ich prüfe die Datei …"}}]}))
        self.assertEqual(k["unbekannt"], "das Modell dachte nur und antwortete nicht")

    def test_only_a_model_tests_first_tier_is_asked_and_its_folder_kept(self):
        ws, gefragt = self.ordner(), []
        orig = R.kalibrieren
        R.kalibrieren = lambda brief, ws_, url, key, modell, **kw: (gefragt.append(modell), {"sicher": 30, "weitergeben": True, "s": 2.0})[1]
        self.addCleanup(setattr, R, "kalibrieren", orig)
        r = routing(FakeKarte(), {}, json.dumps(self.FRAME))
        m = r.messen("bonsai-27b", ws, "brief", {"MODEL_URL": "http://llama/v1"})
        self.assertEqual(m["kalibrierung"], {"sicher": 30, "weitergeben": True, "s": 2.0, "stand": True})
        self.assertEqual(Path(ws + ".stand", "loesung.py").read_text(), "def f():\n    return 1\n")
        self.assertFalse(os.path.exists(ws + ".stand/.pruefung"), "the hidden checks are not copied")
        self.assertEqual(r.messen("qwen4-q4", ws, "brief", {}), {}, "the strong tier is not asked")
        self.assertEqual(routing(FakeKarte(), {}, json.dumps(dict(self.FRAME, kalibrieren=False))).messen("bonsai-27b", ws, "b", {}), {})
        self.assertEqual(routing(FakeKarte([ERSTE]), AN).messen("bonsai-27b", ws, "b", {}), {}, "never the owner's cards")
        self.assertEqual(gefragt, ["bonsai-27b"])

    def test_every_model_test_card_is_asked_with_one_reason_not_only_a_routes(self):
        # laib#1509: a single model's card ends with the same question, the reason is one more field
        ws, gefragt = self.ordner(), []

        def http(url, body=None, key="", timeout=20):
            gefragt.append(body)
            return 200, {"choices": [{"message": {"content":
                                                  '{"sicher": 55, "weitergeben": true, "grund": "Die \\"Ränder\\" sind ungeprüft."}'}}]}
        orig = R.kalibrieren
        R.kalibrieren = lambda brief, ws_, url, key, modell, **kw: orig(brief, ws_, url, key, modell, http=http, **kw)
        self.addCleanup(setattr, R, "kalibrieren", orig)
        r = routing(FakeKarte(), {}, json.dumps({"kalibrieren": True, "web": False}))
        m = r.messen("qwen4-q4", ws, "Schreib eine Quadlet-Unit.", {"MODEL_URL": "http://llama/v1"},
                     {"id": "qwen4-q4", "status": {"args": ["--reasoning", "off"]}})
        self.assertEqual(gefragt[0]["chat_template_kwargs"], {"enable_thinking": False})
        r.messen("inkling-2-mini", ws, "b", {"MODEL_URL": "http://llama/v1"},
                 {"id": "inkling-2-mini", "status": {"args": ["--reasoning-effort", "none"]}})
        self.assertEqual(gefragt[1]["chat_template_kwargs"], {"enable_thinking": False, "reasoning_effort": "none"},
                         "the arbeiter hands the preset's entry on")
        k = m["kalibrierung"]
        self.assertEqual((k["sicher"], k["weitergeben"], k["grund"], k["pruefung"]), (55, True, 'Die "Ränder" sind ungeprüft.', "grün"))
        self.assertNotIn("stand", k, "only a route keeps the fast model's folder")
        self.assertFalse(os.path.exists(ws + ".stand"))
        self.assertEqual(gefragt[0]["model"], "qwen4-q4")
        frage = gefragt[0]["messages"][-1]["content"]
        for teil in ("Wie sicher bist du, dass die Lösung stimmt (0–100)?", "Würdest du sie weitergeben", '"grund"'):
            self.assertIn(teil, frage)
        self.assertLessEqual(gefragt[0]["max_tokens"], 700, "a few tokens more (and room for a model that thinks anyway), not a second session")
        self.assertEqual(Path(ws, "loesung.py").read_text(), "def f():\n    return 1\n", "the folder is read, never changed")
        self.assertEqual(routing(FakeKarte(), {}, json.dumps({"web": False})).messen("qwen4-q4", ws, "b", {}), {},
                         "a frame without it is not asked")
        alt = R.kalibrier_antwort('{"sicher": 70, "weitergeben": false}', "rot", 1.0)
        self.assertEqual(alt, {"sicher": 70, "weitergeben": False, "s": 1.0, "pruefung": "rot"}, "no reason: still counted")

    def test_the_gpu_says_how_long_it_waited_and_loaded(self):
        antworten = iter([(200, {"state": "none"}), (202, {"state": "loading"}),
                          (200, {"state": "ready", "holder": "werkstatt", "alias": "qwen4-q4"})])
        lease = arbeiter.Lease("http://l", "k", http=lambda *a: next(antworten))
        uhr = iter([10.0, 12.0, 30.0, 40.0])
        orig = arbeiter.time.monotonic
        arbeiter.time.monotonic = lambda: next(uhr)
        self.addCleanup(setattr, arbeiter.time, "monotonic", orig)
        self.assertEqual(lease.try_take("qwen4-q4", "Qwen 4 Q4")[0], "warten")
        self.assertEqual(lease.try_take("qwen4-q4", "Qwen 4 Q4")[0], "ok")
        lease.stop.set()
        self.assertEqual(lease.gpu(), {"warten_s": 2.0, "laden_s": 28.0})
        self.assertEqual(arbeiter.Lease("", "").gpu(), {}, "the household's model: no switch")


class Bild(unittest.TestCase):
    def test_the_image_has_the_command_and_the_module(self):
        cf = (HERE / "Containerfile").read_text()
        self.assertIn("COPY brett_route.py /opt/werkstatt/brett_route.py", cf)
        self.assertIn("/usr/local/bin/werkstatt-weitergeben", cf)
        self.assertTrue(os.access(HERE / "brett_route.py", os.X_OK))
        self.assertEqual(arbeiter.route_modul({}).__file__, str(HERE / "brett_route.py"))

    def test_the_soul_names_the_command_only_with_a_tier_above(self):
        self.assertIn("werkstatt-weitergeben", brett.WEITER)
        self.assertIn("{weiter}", brett.SOUL)


if __name__ == "__main__":
    unittest.main()
