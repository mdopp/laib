"""#759, ADR 0030 (amended 2026-12-04): the wake word is „Okay Nabu“, which the Voice PE offers
from the factory. stimme-names, which reads Home Assistant every 15 minutes anyway, also looks at
the satellites' wake-word selects: a device that offers it gets it selected, once, and the
status says „auf dem Gerät“; one that does not is named with what to do. A device on the retired
„Hey Mycroft“ moves to it; one a person set to another word stays."""
import importlib.util, io, json, tempfile, time, unittest
from contextlib import redirect_stdout
from pathlib import Path

T = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("stimme_names", T / "stimme-names.py")
names = importlib.util.module_from_spec(spec)
spec.loader.exec_module(names)

SELECT = "select.home_assistant_voice_0907c9_aktivierungswort"


def house(options, state="Hey Jarvis"):
    return {"registry": [{"entity_id": SELECT, "translation_key": "wake_word"}, {"entity_id": "select.x_wake_word_2", "translation_key": "wake_word_n"},
                         {"entity_id": "light.bambi", "translation_key": None}],
            "states": [{"entity_id": SELECT, "state": state, "attributes": {"friendly_name": "Voice 0907c9 Aktivierungswort", "options": options}},
                       {"entity_id": "light.bambi", "state": "on", "attributes": {}}]}


class FakeWS:
    def __init__(self, h):
        self.h, self.selected = h, []

    def __call__(self, type, **kw):
        if type == "call_service":
            self.selected.append((kw["target"]["entity_id"], kw["service_data"]["option"]))
            return None
        return {"config/entity_registry/list": self.h["registry"], "get_states": self.h["states"]}[type]

    def close(self):
        pass


class OnTheDevice(unittest.TestCase):
    def setUp(self):
        self.micro = Path(tempfile.mkdtemp())

    def look(self, ws):
        with redirect_stdout(io.StringIO()):
            names.wake(lambda: ws, self.micro, "Okay Nabu")
        return json.loads((self.micro / "laib-status.json").read_text())

    def test_offered_it_is_selected_once_and_the_status_says_so(self):
        ws = FakeWS(house(["Okay Nabu", "Hey Jarvis", "Hey Mycroft"]))
        s = self.look(ws)
        self.assertEqual(ws.selected, [(SELECT, "Okay Nabu")])
        self.assertEqual((s["detail"], s["findings"], s["geraet"]), ("Wake-Word „Okay Nabu“ auf dem Gerät „Voice 0907c9“", [], True))
        again = FakeWS(house(["Okay Nabu", "Hey Jarvis"], state="Hey Jarvis"))
        self.look(again)
        self.assertEqual(again.selected, [], "the owner set it back by hand: Stimme selects only when the device first offers it")

    def test_a_device_laib_put_on_hey_mycroft_moves_to_okay_nabu_once(self):
        # ADR 0030, amended 2026-12-04: „Hey Mycroft“ woke the Voice PE 4× in 3 days, every time a false alarm
        (self.micro / "laib-status.json").write_text(json.dumps({"phrase": "Hey Mycroft", "auf": [SELECT]}))
        ws = FakeWS(house(["Okay Nabu", "Hey Jarvis", "Hey Mycroft"], state="Hey Mycroft"))
        out = io.StringIO()
        with redirect_stdout(out):
            names.wake(lambda: ws, self.micro, "Okay Nabu")
        self.assertEqual(ws.selected, [(SELECT, "Okay Nabu")], out.getvalue())
        self.assertIn(f"{SELECT} Hey Mycroft -> Okay Nabu", out.getvalue())
        self.assertIn("retired", out.getvalue())
        again = FakeWS(house(["Okay Nabu", "Hey Jarvis", "Hey Mycroft"], state="Okay Nabu"))
        s = self.look(again)
        self.assertEqual(again.selected, [], "moved once: a second look selects nothing")
        self.assertEqual((s["phrase"], s["auf"]), ("Okay Nabu", [SELECT]))

    def test_a_word_a_person_chose_stays_through_the_change(self):
        # the device was on Laib's word before; a person set it to Hey Jarvis since: the change of word does not take it back
        (self.micro / "laib-status.json").write_text(json.dumps({"phrase": "Hey Mycroft", "auf": [SELECT]}))
        ws = FakeWS(house(["Okay Nabu", "Hey Jarvis", "Hey Mycroft"], state="Hey Jarvis"))
        self.look(ws)
        self.assertEqual(ws.selected, [], "a choice by hand stays")

    def test_a_new_box_word_moves_laibs_word_before_and_a_chosen_one_stays(self):
        # owner 2026-12-04: box.yml wakeword hey_jarvis after okay_nabu. A device on „Okay Nabu“ (Laib's word before,
        # home-assistant's .laib-wakeword.json) moves, before and after post-deploy wrote the new word; one a person
        # put on „Hey Mycroft“ stays
        (self.micro / "laib-status.json").write_text(json.dumps({"phrase": "Okay Nabu", "auf": [SELECT]}))
        for laib in ('{"wort": "Okay Nabu", "vorher": ["Hey Mycroft"]}', '{"wort": "Hey Jarvis", "vorher": ["Okay Nabu"]}'):
            ws = FakeWS(house(["Okay Nabu", "Hey Jarvis", "Hey Mycroft"], state="Okay Nabu"))
            with redirect_stdout(io.StringIO()):
                names.wake(lambda: ws, self.micro, "Hey Jarvis", "hey_jarvis", laib)
            self.assertEqual(ws.selected, [(SELECT, "Hey Jarvis")], laib)
            mine = FakeWS(house(["Okay Nabu", "Hey Jarvis", "Hey Mycroft"], state="Hey Mycroft"))
            with redirect_stdout(io.StringIO()):
                names.wake(lambda: mine, self.micro, "Hey Jarvis", "hey_jarvis", laib)
            self.assertEqual(mine.selected, [], "a choice by hand stays: " + laib)
        s = json.loads((self.micro / "laib-status.json").read_text())
        self.assertEqual(s["phrase"], "Hey Jarvis")
        lacks = FakeWS(house(["Okay Nabu", "Hey Mycroft"], state="Okay Nabu"))
        with redirect_stdout(io.StringIO()):
            names.wake(lambda: lacks, self.micro, "Hey Jarvis", "hey_jarvis", "")
        f = json.loads((self.micro / "laib-status.json").read_text())["findings"][0]
        self.assertIn("hey_jarvis", f["fix"], "the model to put on the device is the box's")

    def test_a_device_without_it_is_named_with_what_to_do_and_no_repair(self):
        s = self.look(FakeWS(house(["Hey Jarvis", "Hey Joshua"])))
        self.assertEqual(s["detail"], "Wake-Word „Okay Nabu“ noch auf keinem Gerät")
        self.assertIs(s["geraet"], False)
        f = s["findings"][0]
        self.assertEqual((f["severity"], f["topic"]), ("gelb", "wakeword"))
        self.assertNotIn("repair", f, "nothing is trained or flashed any more")
        self.assertIn("Voice 0907c9", f["detail"])
        self.assertIn("okay_nabu", f["fix"])

    def test_no_satellite_or_one_away_is_no_measurement(self):
        for h in (dict(house([]), registry=[]), house([], state="unavailable")):
            s = self.look(FakeWS(h))
            self.assertEqual(s["detail"], "Wake-Word „Okay Nabu“ noch auf keinem Gerät")
            self.assertTrue(s["findings"][0]["unmeasured"], s)
            self.assertNotIn("repair", s["findings"][0])

    def test_home_assistant_away_keeps_the_last_look(self):
        (self.micro / "laib-status.json").write_text('{"detail": "vorher"}')

        def away():
            raise ConnectionRefusedError("refused")
        with redirect_stdout(io.StringIO()):
            names.wake(away, self.micro, "Okay Nabu")
        self.assertEqual((self.micro / "laib-status.json").read_text(), '{"detail": "vorher"}')

    def test_the_status_line_counts_the_wakes(self):
        # #825: „heute 2× geweckt, 2 ohne Befehl“ says how often it wakes for nothing
        today, before = time.strftime("%Y-%m-%d"), time.strftime("%Y-%m-%d", time.localtime(time.time() - 86400))
        (self.micro / "laib-wakes.json").write_text(json.dumps({"tage": {before: {"geweckt": 5, "ohne": 1}, today: {"geweckt": 2, "ohne": 2}}}))
        s = self.look(FakeWS(house(["Okay Nabu", "Hey Jarvis"], state="Okay Nabu")))
        self.assertEqual(s["detail"], "Wake-Word „Okay Nabu“ auf dem Gerät „Voice 0907c9“; heute 2× geweckt, 2 ohne Befehl")
        self.assertIn("5× geweckt, 1 ohne Befehl", s["einzelheiten"])
        (self.micro / "laib-wakes.json").write_text(json.dumps({"tage": {before: {"geweckt": 5, "ohne": 1}}}))
        s = self.look(FakeWS(house(["Okay Nabu", "Hey Jarvis"], state="Okay Nabu")))
        self.assertTrue(s["detail"].endswith("; heute nicht geweckt"), s["detail"])

    def test_without_counts_the_line_claims_none(self):
        s = self.look(FakeWS(house(["Okay Nabu", "Hey Jarvis"], state="Okay Nabu")))
        self.assertNotIn("geweckt", s["detail"])

    def test_the_units_hand_it_over(self):
        u, w = (T / "stimme-names.service").read_text(), (T / "stimme-whisper.container").read_text()
        self.assertIn('Environment="WAKE_PHRASE=${WAKEWORD_PHRASE}"', u, "box.yml wakeword; quoted: systemd splits at the space (#627)")
        self.assertIn("Environment=WAKE_ID=${WAKEWORD}", u)
        self.assertIn("homeassistant/.laib-wakeword.json", u, "Laib's word before, as home-assistant's post-deploy keeps it")
        self.assertIn("-e WAKE_PHRASE -e WAKE_ID -e WAKE_LAIB -e TZ", u, "#825: „heute“ is the box's day")
        self.assertIn("Environment=TZ=${TZ}", u)
        self.assertIn("Volume=${DATA_DIR}/stimme/micro:/micro:z", w)
        self.assertNotIn("recordings", w + u, "no household audio is kept")


if __name__ == "__main__":
    unittest.main()
