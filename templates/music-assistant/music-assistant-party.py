"""The party's door for Homes (owner 2026-12-27: „Dann sollten wir zwischen Party und single Modus unterscheiden“):
one button in the Homes app opens Music Assistant's party for guests and closes it again, without a card.

- GET /party: {"an": bool, "bis": seconds since 1970 or null, "link": the join link or null}
- POST /party {"an": true|false}: opens or closes it, and answers as GET does
Both with the bearer PARTY_KEY, which only Homes is lent. The door can do nothing else: Music Assistant's own
token, an administrator's, stays in here. Who may tap is Homes' to check (an administrator, at home).

A party ends by itself at the next END_HOUR o'clock that is at least MIN_HOURS away; the end is kept in
laib-party.json, so neither a restart nor an apply (post-deploy asks open_until) ends it early or forgets it.
Closing takes guest access away, and Music Assistant then throws every guest out. With PARTY=on in values.yml the
party is always open: then this door only reads. The link is never printed. The stdlib only.

Environment: MA_URL, MA_TOKEN, PARTY, PARTY_KEY, STATUS_DIR; PORT and POLL_S for the tests."""
import datetime, hmac, json, os, signal, sys, threading, time, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# what the party lets a guest do (MA's providers/party): add a song, at most 5 at once and then one every 3 minutes,
# move one up every 20 minutes, never skip; the QR code holds 8 hours
OPEN = {"enable_guest_access": True, "mode": "venue", "party_duration": 8, "enable_rate_limiting": True,
        "enable_add_queue": True, "prevent_duplicate_tracks": True, "add_queue_limit": 5, "add_queue_refill_minutes": 3,
        "enable_boost": True, "boost_limit": 1, "boost_refill_minutes": 20, "enable_skip_song": False}
CLOSED = {"enable_guest_access": False}
END_HOUR, MIN_HOURS = 6, 3
KEEP = "laib-party.json"


def open_until(folder):
    """when the party opened with the button ends, 0 for none"""
    try:
        with open(os.path.join(folder, KEEP)) as f:
            return float(json.load(f)["bis"])
    except (OSError, ValueError, KeyError, TypeError):
        return 0.0


def next_end(now):
    """the next END_HOUR o'clock, never sooner than MIN_HOURS: a party begun at five in the morning is not over at six"""
    end = now.replace(hour=END_HOUR, minute=0, second=0, microsecond=0)
    while end - now < datetime.timedelta(hours=MIN_HOURS):
        end += datetime.timedelta(days=1)
    return end


class Party:
    def __init__(self, env):
        self.ma, self.token = env.get("MA_URL", "http://127.0.0.1:8095").rstrip("/"), env.get("MA_TOKEN", "")
        self.folder, self.always, self.lock = env["STATUS_DIR"], env.get("PARTY", "off").strip() == "on", threading.Lock()

    def cmd(self, command, **args):
        req = urllib.request.Request(self.ma + "/api", data=json.dumps({"message_id": "laib-party", "command": command, "args": args}).encode(),
                                     headers={"Authorization": "Bearer " + self.token, "Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read() or b"null")

    def save(self, values):
        have = self.cmd("config/providers", provider_domain="party") or []
        if not have:
            raise ValueError("Music Assistant has no party plugin")
        for p in have:
            self.cmd("config/providers/save", provider_domain="party", instance_id=p["instance_id"], values=values)

    def keep(self, until):
        path = os.path.join(self.folder, KEEP)
        with open(path + ".tmp", "w") as f:
            json.dump({"bis": until}, f)
        os.replace(path + ".tmp", path)

    def set(self, on):
        """the end is written before the door opens and forgotten only after it closed: a failure in between never leaves it open for good"""
        with self.lock:
            if self.always or on == (open_until(self.folder) > time.time()):
                return
            if on:
                self.keep(next_end(datetime.datetime.now()).timestamp())
                self.save(OPEN)
            else:
                self.save(CLOSED)
                self.keep(0)
            print("Party: " + ("offen" if on else "beendet"), flush=True)

    def state(self):
        until = open_until(self.folder)
        on = self.always or until > time.time()
        return {"an": on, "bis": None if self.always or not on else int(until), "link": self.cmd("party/url") if on else None}

    def tick(self):
        """past its end: close it, and again until Music Assistant took it"""
        with self.lock:
            if not self.always and 0 < open_until(self.folder) <= time.time():
                self.save(CLOSED)
                self.keep(0)
                print("Party: von selbst beendet", flush=True)


def door(party, key):
    class Door(BaseHTTPRequestHandler):
        timeout = 10

        def log_message(self, *a):
            pass

        def say(self, status, body):
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def serve(self, on=None):
            if not key or not hmac.compare_digest(self.headers.get("Authorization", "").encode(), b"Bearer " + key.encode()):
                return self.say(401, {"error": "key"})
            if self.path != "/party":
                return self.say(404, {"error": "path"})
            try:
                if on is not None:
                    want = on()
                    if not isinstance(want, bool):
                        return self.say(400, {"error": "an"})
                    party.set(want)
                self.say(200, party.state())
            except (OSError, ValueError, KeyError) as e:   # HTTPError and a timeout are OSErrors
                print(f"Party: Music Assistant: {type(e).__name__}", flush=True)
                self.say(502, {"error": "music assistant"})

        def do_GET(self):
            self.serve()

        def body(self):
            try:
                return json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 200))).get("an")
            except (ValueError, AttributeError):
                return None

        def do_POST(self):
            self.serve(self.body)

    return Door


def main():
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    party = Party(os.environ)
    server = ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8793"))), door(party, os.environ.get("PARTY_KEY", "")))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    while True:
        try:
            party.tick()
        except (OSError, ValueError, KeyError) as e:
            print(f"Party: beenden geht noch nicht: {type(e).__name__}", flush=True)
        time.sleep(float(os.environ.get("POLL_S", "30")))


if __name__ == "__main__":
    main()
