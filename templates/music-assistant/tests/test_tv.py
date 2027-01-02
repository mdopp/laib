"""music-assistant-tv.py (owner 2026-12-27) against a fake Music Assistant 2.11: one TV and one
speaker by Cast, its commands dashboard/*, party/* and players/all. No device, no container."""
import json, os, subprocess, sys, tempfile, threading, time, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "music-assistant-tv.py"
TV, ROOM = "chromecast_tv-1", "tv-1"
MA = {}
APP = "tv-1||protocol||use_mass_app"


def player(pid, **kw):
    return {"player_id": pid, "type": "player", "synced_to": None, "group_members": [], "active_output_protocol": "native",
            "protocols": [{"protocol_id": pid, "role": "audio"}], **kw}


def fresh():
    MA.clear()
    MA.update(players={ROOM: player(ROOM), "box-1": player("box-1")}, playing=[], paused=[], active=set(), sessions={}, calls=[],
              screens=[TV], mute=set(), values={ROOM: {APP: True}, "box-1": {"use_mass_app": True}}, party=True, code="AAAA", down=False, refuse=False, looks=0, nobody=0)


class FakeMA(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def answer(self, command, a):
        if command == "player_queues/all":
            MA["looks"] += 1
            return [{"queue_id": p, "active": p not in MA["active"], "state": "playing" if p in MA["playing"] else "paused" if p in MA["paused"] else "idle"} for p in MA["players"]]
        if command == "players/all":
            return list(MA["players"].values())
        if command == "config/players/get":
            if a["player_id"] in MA["mute"]:
                raise ValueError("gone")
            return {"values": {k: {"value": v} for k, v in MA["values"].get(a["player_id"], {}).items()}}
        if command == "config/players/save":
            MA["values"][a["player_id"]].update(a["values"])
            return None
        if command == "player_queues/resume":
            MA["calls"].append(("resume", a["queue_id"], None))
            return None
        if command == "dashboard/dashboards":
            return [{"dashboard_id": s} for s in MA["screens"]]
        if command == "dashboard/sessions":
            return [{"dashboard_id": d, "dashboard": v} for d, v in MA["sessions"].items()]
        if command == "party/player":   # its own choice: the first queue that plays
            if MA["nobody"]:   # the music paused between our two questions
                MA["nobody"] -= 1
                return None
            return next((p for p in MA["players"] if p in MA["playing"]), None)
        if command == "party/url":
            return f"https://music.example/?join={MA['code']}" if MA["party"] else None
        MA["calls"].append((command.split("/")[1], a.get("dashboard"), a.get("player_id")))
        if MA["refuse"] or a["dashboard_id"] not in MA["screens"]:
            raise ValueError("unknown dashboard")
        if command == "dashboard/show":
            MA["sessions"][a["dashboard_id"]] = a["dashboard"]
        elif command == "dashboard/hide":
            MA["sessions"].pop(a["dashboard_id"], None)

    def handle(self):
        try:
            super().handle()
        except OSError:   # the helper was stopped in the middle of a question
            pass

    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        code, out = 503, None
        if self.headers.get("Authorization") != "Bearer ma-token":
            code = 401
        elif not MA["down"]:
            try:
                code, out = 200, self.answer(b["command"], b.get("args") or {})
            except ValueError:
                code = 400
        data = json.dumps(out).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


PARTY, OWN, HIDE, AGAIN = ("show", "party", None), ("show", "now_playing", ROOM), ("hide", None, None), ("resume", ROOM, None)


class TV_(unittest.TestCase):
    def setUp(self):
        fresh()
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeMA)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir, self.p = tmp.name, None
        self.addCleanup(self.stop)

    def run_tv(self, on="on", end="0.8", token="ma-token"):
        env = {"PATH": os.environ["PATH"], "MA_URL": f"http://127.0.0.1:{self.srv.server_port}", "MA_TOKEN": token, "TV_BILD": on,
               "STATUS_DIR": self.dir, "POLL_S": "0.03", "CODE_S": "0.06", "END_S": end}
        self.on = on == "on" and bool(token)   # off, it never looks
        self.p = subprocess.Popen([sys.executable, str(SCRIPT)], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        seen, end = MA["looks"], time.time() + (10 if self.on else 1)
        while MA["looks"] < seen + 2 and time.time() < end:
            time.sleep(0.02)

    def stop(self):
        out = ""
        if self.p:
            self.p.terminate()
            out = self.p.communicate(timeout=10)[0]
            self.p = None
        self.assertNotIn("Traceback", out)
        self.assertNotIn("join=", out)
        return out

    def play(self, *rooms, wait=0.4):
        MA["playing"] = list(rooms)
        seen, t0 = MA["looks"], time.time()
        time.sleep(wait)   # and until the helper saw it, however busy the machine: a fixed wait failed by chance (2027-01-02)
        while self.p and self.p.poll() is None and not MA["down"] and MA["looks"] < seen + 2 and time.time() < t0 + (10 if self.on else 0):
            time.sleep(0.02)

    def calls(self, *want):
        end = time.time() + 10
        while MA["calls"] != list(want) and time.time() < end:
            time.sleep(0.02)
        time.sleep(0.25)   # and nothing more after it
        self.assertEqual(MA["calls"], list(want))

    def test_music_on_the_tv_brings_the_picture_once_and_its_end_takes_it_away(self):
        self.run_tv()
        self.play(ROOM)
        self.calls(PARTY)
        self.play()
        self.calls(PARTY, HIDE)
        self.play(ROOM)
        self.calls(PARTY, HIDE, PARTY)

    def test_a_short_pause_keeps_it(self):
        self.run_tv(end="30")
        self.play(ROOM)
        self.play()
        self.play(ROOM)
        self.calls(PARTY)

    def test_a_pause_between_two_questions_changes_no_picture(self):
        self.run_tv(end="30")
        self.play(ROOM)
        self.calls(PARTY)
        MA["nobody"] = 3
        end = time.time() + 10
        while MA["nobody"] and time.time() < end:
            time.sleep(0.02)
        self.assertEqual(MA["nobody"], 0, "it never asked")
        self.calls(PARTY)

    def test_a_screen_that_shows_a_dashboard_is_left_alone_also_at_the_end(self):
        MA["sessions"][TV] = "party"
        self.run_tv()
        self.play(ROOM)
        self.play(wait=1.3)
        self.calls()

    def test_closed_by_hand_stays_closed_also_when_the_code_changes(self):
        self.run_tv()
        self.play(ROOM)
        self.calls(PARTY)
        MA["sessions"].clear()
        time.sleep(0.3)
        MA["code"] = "BBBB"
        self.calls(PARTY)
        self.play(wait=1.3)
        self.calls(PARTY)   # not ours any more: nothing to take away
        self.play(ROOM)
        self.calls(PARTY, PARTY)

    def test_a_dashboard_someone_put_in_its_place_is_theirs(self):
        self.run_tv()
        self.play(ROOM)
        self.calls(PARTY)
        MA["sessions"][TV] = "now_playing"
        time.sleep(0.3)
        MA["code"] = "BBBB"
        self.play(wait=1.3)
        self.calls(PARTY)
        self.assertEqual(MA["sessions"], {TV: "now_playing"})

    def test_a_new_code_opens_the_picture_again_while_the_music_plays(self):
        self.run_tv()
        self.play(ROOM)
        self.calls(PARTY)
        MA["code"] = "BBBB"
        self.calls(PARTY, PARTY)

    def apps(self, tv, box):
        end, want = time.time() + 3, {ROOM: {APP: tv}, "box-1": {"use_mass_app": box}}
        while MA["values"] != want and time.time() < end:
            time.sleep(0.02)
        self.assertEqual(MA["values"], want)

    def test_without_a_party_everything_is_googles_and_no_picture_comes(self):
        MA["party"] = False
        self.run_tv()
        self.apps(tv=False, box=False)
        self.play(ROOM)
        self.calls()

    def test_a_party_that_opens_while_music_plays_starts_it_again_in_the_app_that_can_show_it(self):
        MA["party"] = False
        self.run_tv()
        self.apps(tv=False, box=False)
        self.play(ROOM)
        MA["party"] = True
        self.apps(tv=True, box=False)   # a speaker has no picture: Google's app also then
        self.calls(AGAIN, PARTY)
        MA["party"] = False
        self.apps(tv=False, box=False)
        self.calls(AGAIN, PARTY, HIDE)
        self.play()
        MA["party"] = True
        self.apps(tv=True, box=False)
        self.play(ROOM)
        self.calls(AGAIN, PARTY, HIDE, PARTY)   # a fresh start is in the right app already

    def test_paused_when_the_party_opened(self):
        MA["party"] = False
        self.run_tv(end="0.1")
        self.play(ROOM)
        MA.update(playing=[], paused=[ROOM])
        time.sleep(0.5)
        MA["party"] = True
        self.apps(tv=True, box=False)
        self.play(ROOM)
        self.calls(AGAIN, PARTY)

    def test_the_party_ended_while_this_was_off(self):
        Path(self.dir, "laib-tv.json").write_text(json.dumps({ROOM: [TV, "party"]}))
        MA.update(party=False, playing=[ROOM], sessions={TV: "party"})
        self.run_tv()
        self.calls(HIDE)

    def test_a_player_that_refuses_holds_up_nobody_and_one_that_comes_is_set(self):
        MA.update(party=False, mute={ROOM})
        self.run_tv()
        self.apps(tv=True, box=False)
        MA["mute"] = set()
        MA["players"]["box-2"] = player("box-2")
        self.apps(tv=False, box=False)

    def test_while_the_party_view_shows_another_room_the_tv_shows_its_own(self):
        MA["players"] = {"box-1": player("box-1"), ROOM: player(ROOM)}
        self.run_tv()
        self.play("box-1", ROOM)
        self.calls(OWN)
        self.play(ROOM)
        self.calls(OWN, PARTY)   # alone again: with the next songs and the code
        self.play("box-1", ROOM)
        self.calls(OWN, PARTY, OWN)

    def test_what_has_no_screen_of_its_own_gets_nothing(self):
        for name, change in {
                "speaker": {"screens": []},
                "group": {"players": {ROOM: player(ROOM, type="group")}},
                "leads others": {"players": {ROOM: player(ROOM, group_members=[ROOM, "box-1"])}},
                "airplay": {"players": {ROOM: player(ROOM, active_output_protocol="ap-1")}},
                "youtube on the tv": {"active": {ROOM}}}.items():
            with self.subTest(name):
                fresh()
                MA.update(change)
                self.run_tv()
                self.play(ROOM)
                self.calls()
                self.stop()

    def test_a_player_that_reaches_its_tv_by_cast_among_others(self):
        MA["players"] = {ROOM: player("room", active_output_protocol="tv-1")}
        MA["players"]["room"] = MA["players"].pop(ROOM)
        self.run_tv()
        self.play("room")
        self.calls(PARTY)

    def test_a_tv_that_refuses_is_asked_three_times(self):
        MA["refuse"] = True
        self.run_tv()
        self.play(ROOM)
        self.calls(PARTY, PARTY, PARTY)
        self.assertIn("HTTP 400", self.stop())

    def test_music_assistant_restarts(self):
        self.run_tv(end="30")
        self.play(ROOM)
        self.calls(PARTY)
        MA.update(down=True, playing=[], sessions={})
        time.sleep(0.3)
        MA["down"] = False
        time.sleep(0.3)
        self.play(ROOM)
        self.calls(PARTY, PARTY)
        self.assertEqual(self.stop().count("antwortet nicht"), 1)

    def test_its_own_restart_forgets_nothing_and_startles_nobody(self):
        self.run_tv()
        self.play(ROOM)
        self.stop()
        MA["sessions"].clear()   # closed by hand meanwhile
        self.run_tv()
        self.calls(PARTY)
        self.stop()
        MA["sessions"][TV] = "party"
        Path(self.dir, "laib-tv.json").write_text(json.dumps({ROOM: [TV, "party"]}))
        MA["playing"] = []
        self.run_tv()
        self.calls(PARTY, HIDE)

    def test_music_that_already_plays_gets_no_picture(self):
        MA["playing"] = [ROOM]
        self.run_tv()
        self.calls()

    def test_off_takes_its_own_picture_away_and_rests(self):
        self.run_tv()
        self.play(ROOM)
        self.stop()
        self.run_tv(on="off")
        self.calls(PARTY, HIDE)
        self.play()
        self.play(ROOM)
        self.calls(PARTY, HIDE)

    def test_without_a_token_it_rests(self):
        MA["playing"] = [ROOM]
        self.run_tv(token="")
        self.assertIsNone(self.p.poll())
        self.assertIn("kein Zugang", self.stop())


if __name__ == "__main__":
    unittest.main()
