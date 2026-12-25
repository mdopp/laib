"""The house's radio stations as Assist's sentence „Spiele Einslive“ (#933), in a file of
their own, custom_sentences/de/laib_sender.yaml: pre-start runs this on every apply, and
home-assistant-sender.timer every five minutes, because the family adds stations in Homes
and takes them out there (owner 2026-12-25). The stations are the share's radio/ (#646),
as Music Assistant takes them: a .strm by its file's name, an .m3u by its #EXTINF names.

Writes only what differs and says so; with HA_TOKEN Home Assistant then reads its
sentences again. Without a station the file goes. The stdlib only.

Environment: RADIO, SAETZE (the folders), HA_URL, HA_TOKEN."""
import json, os, re, sys, urllib.request

RADIO, SAETZE = os.environ["RADIO"], os.environ["SAETZE"]
FILE, UNREAD = os.path.join(SAETZE, "laib_sender.yaml"), os.path.join(SAETZE, ".laib_sender.ungelesen")
PLAY, SAY = "(spiel|spiele|spieler|spielt)", "(spielen|abspielen|anmachen|einschalten)"   # as Whisper writes „Spiele“ (pre-start)
WORDS = dict(zip("0123456789", ("null", "eins", "zwei", "drei", "vier", "fünf", "sechs", "sieben", "acht", "neun")))


def spoken(name):
    """how a station's name is said and written by Whisper: as it is, digits as words joined and apart
    („1LIVE“: „Einslive“, „eins live“), without hassil's template characters"""
    plain = re.sub(r"\s+", " ", re.sub(r"[^\w\s&'.-]", " ", re.sub(r"\([^)]*\)", " ", name))).strip()
    out = [plain]
    if re.search(r"\d", plain):
        apart = re.sub(r"\s+", " ", re.sub(r"\d", lambda m: " " + WORDS[m.group()] + " ", plain)).strip()
        out += [apart] + ([apart.replace(" ", "").capitalize()] if " " not in plain else [])
        # the digit kept but apart from the word: Whisper wrote „Spieler 1 live.“ (2026-10-31)
        out.append(re.sub(r"\s+", " ", re.sub(r"(?<=\d)(?=[^\W\d])|(?<=[^\W\d])(?=\d)", " ", plain)).strip())
    return [x for i, x in enumerate(out) if x and x.lower() not in (y.lower() for y in out[:i])]


def stations():
    names = []
    for f in sorted(os.listdir(RADIO)) if os.path.isdir(RADIO) else []:
        if f.startswith("."):
            continue
        if f.endswith(".strm"):
            names.append(f[:-5])
        elif f.endswith((".m3u", ".m3u8")):
            with open(os.path.join(RADIO, f), encoding="utf-8-sig", errors="replace") as m3u:
                said = [re.sub(r'[\w-]+="[^"]*"', "", l) for l in m3u if l.startswith("#EXTINF")]
            names += [l.split(",", 1)[1].strip() for l in said if "," in l]
    return [n for i, n in enumerate(names) if n and n not in names[:i]]


def rendered(names):
    said, values = set(), []
    for n in names:   # a name said once: the first station that has it takes it
        if forms := [x for x in spoken(n) if x.lower() not in said]:
            said |= {x.lower() for x in forms}
            values.append({"in": "(" + "|".join(forms) + ")", "out": n})
    doc = {"language": "de", "lists": {"laib_sender": {"values": values}},
           "intents": {"LaibRadio": {"data": [{"sentences": [PLAY + " [(den Sender|das Radio|Radio) ]{laib_sender}",
                                                             "[(den Sender|das Radio|Radio) ]{laib_sender} " + SAY]}]}}}
    return ("# rendered by laib's home-assistant-sender.py (#933); do not edit by hand\n" + json.dumps(doc, ensure_ascii=False, indent=2) + "\n") if values else ""


def main():
    names = stations()
    text, was = rendered(names), ""
    if os.path.exists(FILE):
        with open(FILE, encoding="utf-8") as f:
            was = f.read()
    if text == was and not os.path.exists(UNREAD):
        return
    if text:
        os.makedirs(SAETZE, exist_ok=True)
        with open(FILE + ".tmp", "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(FILE + ".tmp", FILE)
    elif was:
        os.remove(FILE)
    if tok := os.environ.get("HA_TOKEN"):
        try:
            urllib.request.urlopen(urllib.request.Request(os.environ.get("HA_URL", "http://127.0.0.1:8123").rstrip("/") + "/api/services/conversation/reload", data=b"{}",
                                                          headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json"}), timeout=30).close()
        except OSError as e:   # written, not yet read: the next run tries again
            open(UNREAD, "w").close()
            sys.exit(f"Sender: Home Assistant liest die Sätze nicht neu ({e})")
    if os.path.exists(UNREAD):
        os.remove(UNREAD)
    print(f"Sender: {len(names)} für „Spiele …“")


if __name__ == "__main__":
    main()
