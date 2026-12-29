"""The house's radio stations and podcasts as Assist's sentences „Spiele Einslive“ (#933)
and „Spiele den Podcast Lage der Nation“ (#1272), in a file of their own, custom_sentences/de/laib_sender.yaml: pre-start runs this on every apply, and
home-assistant-sender.timer every five minutes, because the family adds stations in Homes
and takes them out there (owner 2026-12-25). The stations are the share's radio/ (#646),
as Music Assistant takes them: a .strm by its file's name, an .m3u by its #EXTINF names.
The podcasts are Homes' (owner 2026-12-27: „Homes ist unsere neue Podcasts App.“): its
.podcasts.json there names each one the household follows and its newest episode's address,
so a new episode is a new file here too.

And the bands (owner 2026-12-29: „Spiele Musik von Air“ came as „Er“, and Music Assistant played the first
name with those letters in it): custom_templates/laib_baender.jinja holds every artist of Music Assistant's
library under how it sounds, and the macro laib_band finds the one a heard name sounds like. LAUT is that
sound, the consonants as German ears sort them (after the Kölner Phonetik), one list for both sides: this
file keys the names with it, the macro the heard word. Music Assistant away keeps the last bands.

Writes only what differs and says so; with HA_TOKEN Home Assistant then reads its
sentences again. Without a station and a podcast the file goes. The stdlib only.

Environment: RADIO, SAETZE, VORLAGEN (the folders), HA_URL, HA_TOKEN, MA_URL, MA_TOKEN."""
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


def podcasts():
    """{name: its newest episode's address}, as Homes keeps them; what is no such list is none"""
    try:
        with open(os.path.join(RADIO, ".podcasts.json"), encoding="utf-8") as f:
            return {" ".join(p["name"].split()): p["url"] for p in json.load(f) if p["name"].strip() and re.fullmatch(r"https?://[^\s\"\\{}]+", p["url"])}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def short(name):
    """how a podcast is called: „Lage der Nation - der Politik-Podcast aus Berlin“ is „Lage der Nation“, „Der Tag“
    also „Tag“ („Spiele den Podcast Tag“ and „die neueste Folge vom Tag“ leave the article out)"""
    first = re.split(r"\s+[-–—|•]\s+|\s*[|(]\s*", name.strip())[0].strip() or name
    out = [first, re.sub(r"(?i)^(der|die|das) |^(der |die |das )?podcast |[ -]podcast$", "", first)]
    return [f for n in out for f in (n, n.replace("&", " und "))]


def values(names, forms_of, out_of):
    """a list's values: a name said once, the first that has it takes it; the whole names before the short ones"""
    said, forms = set(), {n: [] for n in names}
    for of in forms_of:
        for n in names:
            for x in (f for s in of(n) for f in spoken(s)):
                if x.lower() not in said:
                    said.add(x.lower())
                    forms[n].append(x)
    return [{"in": "(" + "|".join(f) + ")", "out": out_of(n)} for n, f in forms.items() if f]


def rendered(names, pods):
    lists, intents = {}, {}
    if v := values(names, [lambda n: [n]], str):
        lists["laib_sender"] = {"values": v}
        intents["LaibRadio"] = {"data": [{"sentences": [PLAY + " [(den Sender|das Radio|Radio) ]{laib_sender}",
                                                        "[(den Sender|das Radio|Radio) ]{laib_sender} " + SAY]}]}
    # the value is „<name> <address>“: the script plays the last word and says the others. „Die aktuelle“ needs no „Podcast“
    if v := values(pods, [lambda n: [n, n.replace("&", " und ")], short], lambda n: short(n)[0] + " " + pods[n]):
        lists["laib_podcast"] = {"values": v}
        intents["LaibPodcast"] = {"data": [{"sentences": [
            PLAY + " [den ]Podcast {laib_podcast}",
            PLAY + " [in ](die|den|der) (aktuelle|aktuellen|neue|neueste|neuesten|letzte) [Folge [(von|vom|des) [Podcast ]]]{laib_podcast}",
            PLAY + " [die ](Folge|Episode) (von|vom|des) [Podcast ]{laib_podcast}"]}]}
    doc = {"language": "de", "lists": lists, "intents": intents}
    return ("# rendered by laib's home-assistant-sender.py (#933); do not edit by hand\n" + json.dumps(doc, ensure_ascii=False, indent=2) + "\n") if lists else ""


LAUT = [(r"^(the|die|der|das) (?=.)", ""), (r"[^a-zäöüß0-9]", ""), ("ä", "a"), ("ö", "o"), ("ü", "u"), ("ph", "f"), ("qu", "kw"), ("x", "ks"), ("sch|sh|ß|z|c(?=[eiy])", "s"),
        ("ck|c|g|q", "k"), ("d", "t"), ("b", "p"), ("v|w", "f"), ("n", "m"), ("h", ""), (r"(.)\1+", r"\1"), ("^[aeiouyj]+|[aeiouyj]+$", "0"), ("[aeiouyj]", ""), (r"(.)\1+", r"\1")]
ENGLISCH = [(r"\bkn", "n"), (r"\bwr", "r"), (r"\bj|dg(?=e)|g(?=e\b)", "tsch"), (r"(?<!s)ch", "CH"), ("gh", ""), ("th", "s"), (r"(?<=[^\Waeiou])e\b", "")]


def laut(name, regeln=LAUT):
    name = name.lower().strip()
    for was, wird in regeln:
        name = re.sub(was, wird, name)
    return name


def klingt(name):
    """every sound a band's name may have here: as it is written, and as English says it („The Smiths“: „Smiss“, „Slayer“: „Släja“)"""
    gesagt = [g for n in {name, name.replace("&", " and "), name.replace("&", " und ")} for g in spoken(n)]
    gesagt += [laut(g, ENGLISCH).replace("CH", ch) for g in gesagt for ch in ("tsch", "sch")]   # „Chicks“, „Machine“
    return {k for g in gesagt + [re.sub(r"er\b", "a", g.lower()) for g in gesagt] if (k := laut(g))}


def bands():
    """{name: its address} in Music Assistant's library; None when it is away, or there is none"""
    if not os.environ.get("MA_TOKEN"):
        return None
    out = {}
    while True:
        body = {"message_id": "laib-baender", "command": "music/artists/library_items", "args": {"limit": 500, "offset": len(out), "order_by": "sort_name"}}
        req = urllib.request.Request(os.environ.get("MA_URL", "http://127.0.0.1:8095").rstrip("/") + "/api", data=json.dumps(body).encode(),
                                     headers={"Authorization": "Bearer " + os.environ["MA_TOKEN"], "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                teil = json.load(r)
            neu = {" ".join(b["name"].split()): f"library://artist/{int(b['item_id'])}" for b in teil}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return None
        vorher = len(out)
        out = {**neu, **out}
        if len(teil) < 500 or len(out) == vorher:
            return out


def baender(alle):
    """the macro's file: laib_band('Er') says „Air|library://artist/7“, or nothing; without any band what was said, as before"""
    nach = {}
    for name, uri in sorted(alle.items()):
        for k in klingt(name):
            nach.setdefault(k, []).append([name, uri])
    lit = lambda s: "'" + s.replace("\\", "\\\\").replace("'", "\\'") + "'"
    regeln = "".join(f" | regex_replace({lit(a)}, {lit(b)})" for a, b in LAUT)
    return ("{# rendered by laib's home-assistant-sender.py (owner 2026-12-29); do not edit by hand #}\n"
            "{% set BAENDER = " + json.dumps(dict(sorted(nach.items())), ensure_ascii=False).replace("{%", "{ %").replace("{{", "{ {") + " %}\n"
            "{% macro laib_band(gesagt) -%}\n"
            "{%- set wort = gesagt | string | lower | trim -%}{%- set f = namespace(l=[], best='', um=99) -%}\n"
            # „Aber“ is Abba too: a German -er at a word's end is said as an a
            "{%- for w in [wort, wort | regex_replace('er\\\\b', 'a')] -%}{%- if not f.l -%}{%- set k = w" + regeln + " -%}\n"
            "{%- set f.l = BAENDER.get(k, []) -%}\n"
            # nothing sounds the same: one sound more, less or another is near enough where a name has five and more
            "{%- if not f.l and k | length > 4 -%}{%- for x in BAENDER if (x | length - k | length) | abs < 2 -%}\n"
            "{%- set g = namespace(v=0, h=0) -%}{%- for i in range(1, [x | length, k | length] | min + 1) -%}\n"
            "{%- if x[:i] == k[:i] -%}{%- set g.v = i -%}{%- endif -%}{%- if x[-i:] == k[-i:] -%}{%- set g.h = i -%}{%- endif -%}{%- endfor -%}\n"
            "{%- if g.v + g.h >= [x | length, k | length] | max - 1 -%}{%- set f.l = f.l + BAENDER[x] -%}{%- endif -%}{%- endfor -%}{%- endif -%}{%- endif -%}{%- endfor -%}\n"
            # of those that sound alike the one written most alike
            "{%- for b in f.l -%}{%- set n = b[0] | lower -%}{%- set um = 0 if n == wort else 1 + (n | list | unique | reject('in', wort) | list | length)\n"
            " + (wort | list | unique | reject('in', n) | list | length) + (n | length - wort | length) | abs / 10 -%}\n"
            "{%- if um < f.um -%}{%- set f.um = um -%}{%- set f.best = b[0] ~ '|' ~ b[1] -%}{%- endif -%}{%- endfor -%}\n"
            "{{- f.best if BAENDER else gesagt ~ '|' ~ gesagt -}}\n"
            "{%- endmacro %}\n")


def baender_schreiben():
    ziel, alle = os.path.join(os.environ["VORLAGEN"], "laib_baender.jinja"), bands()
    if alle is None:
        if os.path.exists(ziel):
            return
        alle = {}   # the sentence imports the macro: the file is always there
    text, was = baender(alle), ""
    if os.path.exists(ziel):
        with open(ziel, encoding="utf-8") as f:
            was = f.read()
    if text == was and not os.path.exists(ziel + ".ungelesen"):
        return
    os.makedirs(os.path.dirname(ziel), exist_ok=True)
    with open(ziel + ".tmp", "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(ziel + ".tmp", ziel)
    open(ziel + ".ungelesen", "w").close()
    if os.environ.get("HA_TOKEN"):
        try:
            ruf("homeassistant/reload_custom_templates")
        except OSError as e:
            sys.exit(f"Bands: Home Assistant liest sie nicht neu ({e})")
        os.remove(ziel + ".ungelesen")
    print(f"Bands: {len(alle)} für „Spiele Musik von …“")


def ruf(dienst):
    urllib.request.urlopen(urllib.request.Request(os.environ.get("HA_URL", "http://127.0.0.1:8123").rstrip("/") + "/api/services/" + dienst, data=b"{}",
                                                  headers={"Authorization": "Bearer " + os.environ["HA_TOKEN"], "Content-Type": "application/json"}), timeout=30).close()


def main():
    baender_schreiben()
    saetze_schreiben()


def saetze_schreiben():
    names, pods = stations(), podcasts()
    text, was = rendered(names, pods), ""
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
    if os.environ.get("HA_TOKEN"):
        try:
            ruf("conversation/reload")
        except OSError as e:   # written, not yet read: the next run tries again
            open(UNREAD, "w").close()
            sys.exit(f"Sender: Home Assistant liest die Sätze nicht neu ({e})")
    if os.path.exists(UNREAD):
        os.remove(UNREAD)
    print(f"Sender: {len(names)} für „Spiele …“, Podcasts: {len(pods)}")


if __name__ == "__main__":
    main()
