"""morgenbericht's script (#544, #667, #839): the report's closing lines.
The runner-level tests are operator/record544_test.go and lessons544_test.go."""

import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
spec = importlib.util.spec_from_file_location("morgenbericht", os.path.join(HERE, "run.py"))
run = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run)

DAY = "2026-10-21T07:00:00Z"


def ops(pid, outcome, days, why=""):
    return {"id": pid, "actor": "ops", "reason": "Vorschlag", "status": "approved", "created": f"2026-10-{21 - days:02d}T06:00:00.123456789Z",
            "decided": f"2026-10-{21 - days:02d}T06:00:00Z", "files": ["services/whoami/values.yml"], "finding": "unit whoami", "outcome": outcome, "rejectReason": why}


class Lines(unittest.TestCase):
    def test_rate(self):
        h = [ops(9, "effective", 0), ops(8, "effective", 0), ops(7, "rolled-back", 0), ops(6, "rejected", 0, "der falsche Dienst"), ops(5, "later", 0), ops(4, "", 0),
             {"id": 3, "actor": "human:mdopp", "outcome": "rejected"}]
        old = ops(2, "no-effect", 0)
        old["created"] = "2026-09-01T06:00:00Z"
        self.assertEqual(run.rate(h + [old], run.when(DAY)), "Vorschläge des Operators, 30 Tage: 2 von 4 wirksam (50 %); 2 wirksam, 1 zurückgenommen, 1 abgelehnt.")
        self.assertEqual(run.rate([ops(1, "later", 0)], run.when(DAY)), "")  # a free no is no rate

    def test_stale_lesson(self):
        lesson = {"id": 20, "actor": "ops", "reason": "Lehre: unit whoami — zurück auf v1.10", "status": "approved", "decided": "2026-10-11T07:00:00Z", "files": ["lessons/unit-whoami.md"]}
        before, a, b, ok = ops(19, "no-effect", 11), ops(21, "no-effect", 5), ops(22, "rejected", 2, "wieder dasselbe"), ops(23, "effective", 0)
        self.assertEqual(run.stale([ok, b, a, lesson, before]), "Lehre lessons/unit-whoami.md hilft nicht: 2 spätere Vorschläge ohne Erfolg (#21, #22), zum Entfernen.")
        self.assertEqual(run.stale([ok, a, lesson, before]), "")  # one failure is no pattern

    def test_due(self):
        listed = '{"offen": 3, "faellig": 2, "aufgaben": [{"id": 1, "titel": "Wächter von außen"}, {"id": 4, "titel": "TOTP für mdopp prüfen"}]}'
        self.assertEqual(run.due_line(listed), "Fällige Box-Aufgaben: #1 Wächter von außen, #4 TOTP für mdopp prüfen.")
        for none in ['{"offen": 2, "faellig": 0, "aufgaben": []}', "", "laib: unknown tool", None]:
            self.assertEqual(run.due_line(none), "")


class Routine(unittest.TestCase):
    """ADR 0037: the morning names what applied itself, one line per service, with the way back."""

    def test_one_line_per_service_and_a_take_back(self):
        # Ablauf L-74
        inbox = [{"id": 31, "routine": "normal", "decided": "2026-10-21T04:31:00Z", "outcome": "applied",
                  "changes": [{"service": "immich", "key": "IMAGE", "oldVersion": "v2.4.0", "newVersion": "v2.5.0"}]},
                 {"id": 32, "routine": "sicherheit", "decided": "2026-10-21T04:40:00Z", "outcome": "rolled-back",
                  "changes": [{"service": "llama", "key": "IMAGE", "oldVersion": "b5000", "newVersion": "b5100"}]},
                 {"id": 20, "routine": "normal", "decided": "2026-10-19T04:00:00Z", "changes": [{"service": "alt"}]},
                 {"id": 33, "decided": "2026-10-21T04:00:00Z", "changes": [{"service": "von-hand"}]}]
        self.assertEqual(run.routine_lines(inbox, run.when(DAY)),
                         "Heute Nacht eingespielt: immich v2.4.0 → v2.5.0 · Zurücknehmen: Inbox, Karte #31. "
                         "Heute Nacht zurückgenommen: llama b5100 lief nicht grün, es läuft wieder b5000.")
        self.assertEqual(run.routine_lines(None, run.when(DAY)), "")


class Fallback(unittest.TestCase):
    """#858: a failing model consumed the slot with no report."""

    def test_red_first_from_status_and_journal(self):
        status = {"ready": {"state": "bereit", "services": 3, "green": 2, "yellow": 0, "red": 1},
                  "services": [{"name": "jellyfin", "state": "rot", "detail": "unit failed"}, {"name": "immich", "state": "grün"}]}
        journal = [{"t": "2026-10-21T02:00:00Z", "verb": "backup", "result": "green"},
                   {"t": "2026-10-21T03:10:00Z", "verb": "apply", "service": "jellyfin", "result": "red", "detail": "unit\nfailed"}]
        now = run.when("2026-10-21T07:00:00+02:00")
        self.assertEqual(run.fallback(status, journal, now),
                         "Morgenbericht ohne Modell, aus Status und Journal: Laib bereit, 3 Dienste, 1 rot, 0 gelb. Rot: jellyfin (unit failed). "
                         "Letzte Sicherung 04:00: grün. Im Journal der Nacht 1 roter Eintrag: 05:10 apply jellyfin unit failed.")

    def test_nothing_readable_is_still_a_report(self):
        text = run.fallback({}, None, run.when(DAY))
        self.assertTrue(text.startswith("Morgenbericht ohne Modell") and "0 Einträge, keiner rot" in text, text)


class Aside(unittest.TestCase):
    def test_the_log_reviews_dropped_patterns_once(self):  # #975
        mark = "Aussortiert, kein Wunsch: homes.service 7× während eines geplanten Neustarts (Anwenden von home-assistant 10:08)."
        journal = [{"verb": "note", "detail": "Protokoll-Durchsicht: keine neuen Fehlermuster. Aussortiert, kein Wunsch: alt."},
                   {"verb": "note", "detail": "Immich: 44 Vorschaubilder fehlen. " + mark}, {"verb": "apply", "detail": "x"}]
        self.assertEqual(run.aside(journal), mark)
        self.assertEqual(run.aside([{"verb": "note", "detail": "nichts"}]), "")
        self.assertEqual(run.aside(None), "")
        with open(os.path.join(os.path.dirname(HERE), "durchsicht", "run.py"), encoding="utf-8") as f:
            self.assertIn(f'MARK = "{run.ASIDE}"', f.read())


class ClosedWishes(unittest.TestCase):
    def test_the_measurements_of_the_night(self):
        # Ablauf L-83: what laib measured around an apply, a step back first in its words
        journal = [{"verb": "messung", "service": "home-assistant", "result": "red",
                    "detail": "vorher 2026.11.3: 41 Teile, 812 von 830 antworten; nachher 2026.12.0: 41 Teile, 809 von 830 antworten; Rückschritt: Meross LAN (meross_lan) 3 von 3 Entitäten nicht erreichbar (vorher 0)"},
                   {"verb": "messung", "service": "home-assistant", "result": "green", "detail": "vorher 2026.12.0: 41 Teile, 809 von 830 antworten; nachher 2026.11.3: 41 Teile, 812 von 830 antworten"}]
        self.assertEqual(run.messung_lines(journal), "Gemessen: home-assistant hatte einen Rückschritt, Laib hat zurückgenommen: Meross LAN (meross_lan) 3 von 3 Entitäten nicht erreichbar (vorher 0). "
                         "Gemessen: home-assistant läuft wie vorher (2026.11.3: 41 Teile, 812 von 830 antworten).")
        self.assertEqual(run.messung_lines("kaputt"), "")

    def test_the_wishes_closed_today_once_with_why(self):  # #978
        journal = [{"verb": "wish", "reason": "Wunsch: Homes erreicht HA nicht", "detail": "verworfen: würde heute nicht gemeldet: nur während geplanter Neustarts"},
                   {"verb": "wish", "reason": "Wunsch: llama-lease", "detail": "erledigt: seit Update von llama um 09:22 kein Fehler mehr"},
                   {"verb": "wish", "reason": "Wunsch: Mehr Licht", "detail": "#12 wartet auf Freigabe"}]
        self.assertEqual(run.wishes_line(journal), "Wünsche geschlossen: „Homes erreicht HA nicht“ verworfen: würde heute nicht gemeldet: nur während geplanter Neustarts; "
                                                   "„llama-lease“ erledigt: seit Update von llama um 09:22 kein Fehler mehr.")
        self.assertEqual(run.wishes_line([]), "")


class ModelUse(unittest.TestCase):
    def test_the_last_24_hours(self):  # #859
        ss = [{"skill": "vorfall", "started": "2026-10-20T22:00:00Z", "in": 5000, "out": 200, "modelMs": 90000},
              {"skill": "routineblick", "started": "2026-10-21T03:00:00.5Z", "in": 1000, "out": 50, "modelMs": 30000},
              {"skill": "routineblick", "started": "2026-10-19T03:00:00Z", "in": 9, "out": 9, "modelMs": 9},
              {"skill": "lehre", "started": "2026-10-21T06:00:00Z", "outcome": "idle"}]
        self.assertEqual(run.model_line(ss, run.when(DAY)), "Modell in 24 Stunden: 2 Sitzungen, 6000 Token gelesen, 250 geschrieben, 2 Minuten.")
        self.assertEqual(run.model_line([], run.when(DAY)), "Modell in 24 Stunden: keine Sitzung des Operators.")


class LessonsAndRecurrence(unittest.TestCase):
    def test_the_month(self):  # #861
        def inc(t, finding, queued=0, lessons=()):
            return {"skill": "vorfall", "started": t, "trigger": {"kind": "event", "service": "x", "finding": finding, "queued": queued}, "lessons": list(lessons)}
        ss = [inc("2026-10-02T03:00:00Z", ["unit bote"]),
              inc("2026-10-02T03:20:00Z", ["unit bote"], queued=1),  # its replay: the same incident
              inc("2026-10-05T03:00:00Z", ["status immich"], lessons=["unit bote"]),
              inc("2026-10-09T03:00:00Z", ["unit bote"], lessons=["unit bote"]),
              inc("2026-10-12T03:00:00Z", ["status immich"]),
              {"skill": "vorfall", "started": "2026-10-13T03:00:00Z", "trigger": {"kind": "event", "service": "caddy"}},
              inc("2026-09-01T03:00:00Z", ["unit caddy"])]
        self.assertEqual(run.lessons_line(ss, run.when(DAY)),
                         "Lehren im Monat: unit bote 2× angeboten. Wiedergekommen: unit bote 2× (trotz Lehre), status immich 2×.")
        self.assertEqual(run.lessons_line([], run.when(DAY)), "Lehren im Monat: keine angeboten. Kein Befund kam wieder.")


if __name__ == "__main__":
    unittest.main()
