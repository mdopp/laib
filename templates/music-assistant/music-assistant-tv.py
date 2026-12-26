"""What plays, on the TV it plays on (owner 2026-12-27): when music starts on a player with a
screen, Music Assistant's party view (cover, title, the next songs) comes up there by itself, as
its button „Dashboard anzeigen“ would do it. The QR code on it is PARTY's alone: while that is
off, Music Assistant hands out no code and the page has none to draw.

- Once per playback: a picture someone closed while it played stays closed until the music was off for END_S.
  A screen that shows a dashboard already is left alone.
- Only a single Cast device that plays with Music Assistant's own receiver app: opening the
  picture on any other way of playing would start that app and cut the music.
- The party view chooses its room itself. While it chooses another one, this screen gets
  „now playing“ of its own player instead (cover, title, time; no next songs, no QR code).
- A code lives party_duration hours (post-deploy: 8), and the page asks for it only when it
  loads. Every CODE_S this looks whether the code is still the one the page got, and opens the
  picture again when it is not. The code itself is never printed or kept in a file.
- END_S after the music stopped it takes its picture away, never one somebody else opened.
  Kept in laib-tv.json, so a restart does not forget it.

Asks Music Assistant's command API every few seconds what plays, and more only where a picture
is due or stands. Music that already plays when this starts gets no picture. The stdlib only.

Environment: MA_URL, MA_TOKEN, TV_BILD (on|off), STATUS_DIR; POLL_S, CODE_S and END_S for the tests."""
import json, os, signal, sys, time, urllib.error, urllib.request

E = os.environ
MA, TOKEN = E.get("MA_URL", "http://127.0.0.1:8095").rstrip("/"), E.get("MA_TOKEN", "")
KEEP = os.path.join(E.get("STATUS_DIR", "/data"), "laib-tv.json")
POLL_S, CODE_S, END_S = (float(E.get(k, d)) for k, d in (("POLL_S", "3"), ("CODE_S", "10"), ("END_S", "300")))
TRIES = 3


def cmd(command, **args):
    req = urllib.request.Request(MA + "/api", data=json.dumps({"message_id": "laib-tv", "command": command, "args": args}).encode(),
                                 headers={"Authorization": "Bearer " + TOKEN, "Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=60) as r:   # a TV may take 30 s to open the app
        return json.loads(r.read() or b"null")


def say(text):
    print("Fernseher: " + text, flush=True)


def endpoint(player):
    """the screen this player plays on through Cast, or None: a group, a pair, a speaker, another way of playing"""
    if player.get("type") != "player" or player.get("synced_to") or set(player.get("group_members") or []) - {player["player_id"]}:
        return None
    protocols, out = player.get("protocols") or [], player.get("active_output_protocol")
    if out in (None, "", "native"):
        ways = [p["protocol_id"] for p in protocols if len(protocols) == 1 or p.get("role") != "audio"] or [player["player_id"]]
    else:
        ways = [out]
    screens = {d["dashboard_id"]: d for d in cmd("dashboard/dashboards") or []}
    found = next((i for i in ("chromecast_" + w for w in ways) if i in screens), None)
    if not found:
        return None
    values = (cmd("config/players/get", player_id=player["player_id"]) or {}).get("values") or {}
    if any(k.split("||")[-1] == "use_mass_app" and v.get("value") is False for k, v in values.items()):
        return None
    return found


def session(screen):
    return next((s for s in cmd("dashboard/sessions") or [] if s.get("dashboard_id") == screen), None)


def view(queue):
    """the party view while it would show this room, else this player's own page"""
    try:
        return "party" if cmd("party/player") == queue else "now_playing"
    except urllib.error.HTTPError:
        return "now_playing"   # someone removed the party plugin


def code():
    """the join link the party page draws now, None while PARTY is off; asking mints a new one when the last expired"""
    try:
        return cmd("party/url")
    except urllib.error.HTTPError:
        return None


def run_of(screen=None, seen=None, tries=0):
    return {"screen": screen, "view": seen, "tries": tries, "quiet": None, "code": None, "ask": 0.0, "paused": False}


class Watch:
    def __init__(self):
        self.first = True
        try:
            with open(KEEP) as f:
                self.runs = {q: run_of(s, v, TRIES) for q, (s, v) in json.load(f).items()}
        except (OSError, ValueError):
            self.runs = {}

    def keep(self):
        with open(KEEP + ".tmp", "w") as f:
            json.dump({q: [r["screen"], r["view"]] for q, r in self.runs.items() if r["screen"]}, f)
        os.replace(KEEP + ".tmp", KEEP)

    def show(self, queue, run, screen, v):
        run["ask"] = time.monotonic() + CODE_S   # also the wait after a refusal
        link = code() if v == "party" else None
        cmd("dashboard/show", dashboard_id=screen, dashboard=v, **({"player_id": queue} if v == "now_playing" else {}))
        run.update(screen=screen, view=v, code=link, paused=False)
        self.keep()
        say("Bild an" if v == "party" else "Bild an, nur dieser Raum")

    def start(self, queue, run):
        run["tries"] += 1
        player = next((p for p in cmd("players/all") or [] if p.get("player_id") == queue), None)
        screen = endpoint(player) if player else None
        if screen and not session(screen):
            self.show(queue, run, screen, view(queue))
        run["tries"] = TRIES

    def follow(self, queue, run):
        """our picture while the music plays: closed by someone, gone with the music, or out of date"""
        s = session(run["screen"])
        if s is None and run["paused"]:   # it went while the music was off (the app quit, Music Assistant restarted): a new start
            return self.show(queue, run, run["screen"], view(queue))
        if s is None or s.get("dashboard") != run["view"]:
            run["screen"] = None
            return self.keep()
        run["paused"] = False
        if time.monotonic() < run["ask"]:
            return
        run["ask"] = time.monotonic() + CODE_S
        v = view(queue)
        if v != run["view"] or v == "party" and code() != run["code"]:
            self.show(queue, run, run["screen"], v)

    def end(self, queue, run):
        try:
            s = session(run["screen"]) if run["screen"] else None
            if run["screen"] and (s is None or s.get("dashboard") == run["view"]):
                cmd("dashboard/hide", dashboard_id=run["screen"])   # where no picture is left it does nothing
                say("Bild aus")
        except urllib.error.HTTPError as e:
            say(f"Bild aus: Music Assistant lehnt ab: HTTP {e.code}")
        del self.runs[queue]
        self.keep()

    def tick(self):
        playing = {q["queue_id"] for q in cmd("player_queues/all") or [] if q.get("active") and q.get("state") == "playing"}
        for queue in playing:
            run = self.runs.setdefault(queue, run_of(tries=TRIES if self.first else 0))
            run["quiet"] = None
        self.first = False
        for queue, run in list(self.runs.items()):
            try:
                if queue not in playing:
                    run["quiet"], run["paused"] = run["quiet"] or time.monotonic(), True
                    if time.monotonic() - run["quiet"] >= END_S:
                        self.end(queue, run)
                elif run["screen"]:
                    self.follow(queue, run)
                elif run["tries"] < TRIES:
                    self.start(queue, run)
            except urllib.error.HTTPError as e:   # this screen's refusal; Music Assistant itself answers
                say(f"Music Assistant lehnt ab: HTTP {e.code}")


def main():
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    watch, on, silent = Watch(), E.get("TV_BILD", "off").strip() == "on", False
    if not TOKEN or not on and not watch.runs:
        say("aus" if TOKEN else "noch kein Zugang zu Music Assistant")
        while True:
            signal.pause()
    while on or watch.runs:
        try:
            if on:
                watch.tick()
            else:   # switched off: take our own picture away, then rest
                for queue, run in list(watch.runs.items()):
                    watch.end(queue, run)
            silent = False
        except (OSError, ValueError, KeyError) as e:
            if not silent:
                say(f"Music Assistant antwortet nicht: {type(e).__name__}: {e}")
            silent = True
        time.sleep(POLL_S)
    say("aus")
    while True:
        signal.pause()


if __name__ == "__main__":
    main()
