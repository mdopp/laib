"""The made-up house of the suite haushalt (suiten/haushalt.py HAUS) as the Bote's tools see it: Home
Assistant's Assist intents and GetLiveContext, Homes' Haushalt (calendar, reminders, notes, the shopping
list, contacts, documents), the Automat, Frage and Laib — each tool by its real name and schema
(bote_profil.json), answering the way the real one does in substance, short. Every call is recorded; the
state it leaves is what bote_pruefen.py scores. No network, no family data: everything is HAUS."""
import copy, fnmatch, re
from datetime import date, datetime, timedelta

SCHREIBEN = ("termin_anlegen", "erinnerung_anlegen", "notiz_anlegen", "notiz_aus_link", "einkaufsliste_dazu", "automation_schreiben",
             "automation_bestaetigen", "laib_wish", "laib_escalate", "laib_person_signal", "laib_aufgabe", "scan_aendern")
ZEIT = re.compile(r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2})?$")


def norm(s) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip().casefold()


def kurzname(name: str) -> str:
    """the tool's own name without HA's prefix (intent__HassTurnOn → HassTurnOn)"""
    return name.rsplit("__", 1)[-1]


class Haus:
    def __init__(self, haus: dict):
        self.h = copy.deepcopy(haus)
        self.anfang = {g["id"]: self._stand(g) for g in self.h["geraete"]}
        self.aufrufe: list[dict] = []
        self.entwuerfe: list[dict] = []

    # --- what the scorer reads ------------------------------------------------

    @staticmethod
    def _stand(g: dict) -> dict:
        return {"zustand": g["zustand"], **{k: v for k, v in (g.get("attr") or {}).items()}}

    def geraete(self) -> dict:
        return {g["id"]: self._stand(g) for g in self.h["geraete"]}

    def geaendert(self) -> dict:
        """entity → its state now, for every entity whose state or attributes changed"""
        return {i: s for i, s in self.geraete().items() if s != self.anfang[i]}

    def ergebnis(self) -> dict:
        return {"aufrufe": self.aufrufe, "geaendert": self.geaendert(), "geraete": self.geraete(),
                "termine": self.h["termine"], "erinnerungen": self.h["erinnerungen"], "einkaufsliste": self.h["einkaufsliste"],
                "notizen": self.h["notizen"], "entwuerfe": self.entwuerfe}

    # --- one call ---------------------------------------------------------------

    def rufen(self, server: str, name: str, args: dict) -> tuple[str, bool]:
        """(text, is_error) as the server answers; the call is recorded either way"""
        args = args if isinstance(args, dict) else {}
        kurz = kurzname(name)
        f = getattr(self, "t_" + kurz, None)
        try:
            text, fehler = f(**args) if f else (f"Unbekanntes Werkzeug {name}.", True)
        except TypeError as e:
            text, fehler = f"Falsche Argumente: {e}", True
        self.aufrufe.append({"server": server, "werkzeug": kurz, "args": args, "fehler": fehler})
        return text, fehler

    # --- Home Assistant (Assist API) ------------------------------------------

    def _treffer(self, name=None, area=None, floor=None, domain=None, device_class=None, **_) -> list[dict]:
        doms = [domain] if isinstance(domain, str) else list(domain or [])
        klassen = [device_class] if isinstance(device_class, str) else list(device_class or [])
        out = []
        for g in self.h["geraete"]:
            namen = [norm(g["name"])] + [norm(a) for a in g.get("alias") or []]
            if name and norm(name) not in namen:
                continue
            if area and norm(area) != norm(g.get("bereich")):
                continue
            if doms and g["id"].split(".")[0] not in doms:
                continue
            if klassen and (g.get("attr") or {}).get("device_class") not in klassen:
                continue
            out.append(g)
        if not name and not doms and not klassen:   # an area alone: its lights, as HA's „das Licht im …“
            out = [g for g in out if g["id"].startswith("light.")]
        return out

    def _schalten(self, an: bool, args: dict) -> tuple[str, bool]:
        if not any(args.get(k) for k in ("name", "area", "floor", "domain", "device_class")):
            return "Bitte ein Gerät oder einen Bereich nennen.", True
        gs = [g for g in self._treffer(**args) if g["id"].split(".")[0] in ("light", "switch", "cover", "climate", "scene", "media_player", "fan")]
        if not gs:
            return "MatchFailedError: kein passendes Gerät gefunden.", True
        for g in gs:
            d = g["id"].split(".")[0]
            if d == "scene":
                for eid, s in g.get("szene", {}).items():
                    z = next(x for x in self.h["geraete"] if x["id"] == eid)
                    z["zustand"] = s["zustand"]
                    if "brightness" in s:
                        z.setdefault("attr", {})["brightness"] = s["brightness"]
            elif d == "cover":
                g["zustand"] = "open" if an else "closed"
            elif d == "climate":
                g["zustand"] = "heat" if an else "off"
            elif d == "media_player":
                g["zustand"] = "playing" if an else "off"
            else:
                g["zustand"] = "on" if an else "off"
                if an and d == "light" and "brightness" not in (g.get("attr") or {}):
                    g.setdefault("attr", {})["brightness"] = 100
                if not an:
                    (g.get("attr") or {}).pop("brightness", None)
        return "Erledigt: " + ", ".join(g["name"] for g in gs) + ".", False

    def t_HassTurnOn(self, **a):
        return self._schalten(True, a)

    def t_HassTurnOff(self, **a):
        return self._schalten(False, a)

    def t_HassLightSet(self, brightness=None, color=None, temperature=None, **a):
        if not any(a.get(k) for k in ("name", "area", "floor")):
            return "Bitte ein Licht oder einen Bereich nennen.", True
        gs = [g for g in self._treffer(**dict(a, domain=["light"]))]
        if not gs:
            return "MatchFailedError: kein passendes Licht gefunden.", True
        for g in gs:
            if brightness is not None:
                try:
                    b = int(brightness)
                except (TypeError, ValueError):
                    return "brightness ist eine Zahl von 0 bis 100.", True
                g["zustand"] = "on" if b > 0 else "off"
                attr = g.setdefault("attr", {})
                attr.pop("brightness", None) if b == 0 else attr.update(brightness=b)
            if color:
                g["zustand"] = "on"
                g.setdefault("attr", {})["color"] = color
        return "Erledigt: " + ", ".join(g["name"] for g in gs) + ".", False

    def t_GetLiveContext(self, area=None, domain=None, name=None, **_):
        gs = [g for g in self.h["geraete"] if not g["id"].startswith("scene.")]
        if area:
            gs = [g for g in gs if norm(area) == norm(g["bereich"])]
        if domain:
            doms = [domain] if isinstance(domain, str) else domain
            gs = [g for g in gs if g["id"].split(".")[0] in doms]
        if name:
            gs = [g for g in gs if norm(name) in norm(g["name"]) or norm(name) in g["id"]]
        zeilen = ["Live Context: An overview of the areas and the devices in this smart home:"]
        for g in gs:
            zeilen += [f"- names: {g['name']}", f"  domain: {g['id'].split('.')[0]}", f"  state: '{g['zustand']}'", f"  areas: {g['bereich']}"]
            attr = {k: v for k, v in (g.get("attr") or {}).items()}
            if attr:
                zeilen.append("  attributes:")
                zeilen += [f"    {k}: '{v}'" for k, v in attr.items()]
        return "\n".join(zeilen), False

    def t_LaibRadio(self, **_):
        return "Das Radio läuft.", False

    def t_LaibMusik(self, **_):
        return "Die Musik läuft.", False

    def t_LaibPodcast(self, **_):
        return "Der Podcast läuft.", False

    # --- Homes' Haushalt --------------------------------------------------------

    def _tag(self, s: str) -> date | None:
        try:
            return datetime.fromisoformat(s[:10]).date()
        except (TypeError, ValueError):
            return None

    def t_termine(self, von=None, bis=None):
        a = self._tag(von or "")
        if a is None:
            return "von ist JJJJ-MM-TT oder JJJJ-MM-TTTHH:MM.", True
        b = self._tag(bis or "") or a + timedelta(days=1)
        if b <= a:
            b = a + timedelta(days=1)
        ts = sorted((t for t in self.h["termine"] if a <= self._tag(t["beginn"]) < b), key=lambda t: t["beginn"])
        if not ts:
            return "Keine Termine.", False
        return "\n".join(f"{t['beginn'][:10]} {t['beginn'][11:16] or 'ganztags'}"
                         + (f"–{t['ende'][11:16]}" if t.get("ende") else "") + f" {t['titel']}" + (f" ({t['ort']})" if t.get("ort") else "")
                         for t in ts), False

    def t_termin_anlegen(self, titel=None, beginn=None, ende=None, ort=None):
        if not titel or not beginn or not ZEIT.match(beginn) or (ende and not ZEIT.match(ende)):
            return "titel und beginn (JJJJ-MM-TT oder JJJJ-MM-TTTHH:MM) sind nötig.", True
        self.h["termine"].append({k: v for k, v in (("titel", titel), ("beginn", beginn), ("ende", ende), ("ort", ort)) if v})
        return f"Termin angelegt: {titel}, {beginn.replace('T', ' ')}.", False

    def t_erinnerungen(self):
        return "\n".join(f"{e['wann'].replace('T', ' ')} {e['text']}" for e in sorted(self.h["erinnerungen"], key=lambda e: e["wann"])) \
            or "Keine offenen Erinnerungen.", False

    def t_erinnerung_anlegen(self, text=None, wann=None):
        if not text or not wann or not ZEIT.match(wann):
            return "text und wann (JJJJ-MM-TT oder JJJJ-MM-TTTHH:MM) sind nötig.", True
        self.h["erinnerungen"].append({"text": text, "wann": wann})
        return f"Erinnerung angelegt: {text}, {wann.replace('T', ' ')}.", False

    def t_notizen_suchen(self, text=None):
        ws = [w for w in norm(text).split() if len(w) > 2]
        ns = [n for n in self.h["notizen"] if any(w in norm(n["titel"] + " " + n["text"]) for w in ws)]
        return "\n".join(f"{n['titel']}: {n['text'][:80]}" for n in ns) or "Keine Notiz gefunden.", False

    def t_notiz_lesen(self, titel=None):
        n = next((n for n in self.h["notizen"] if norm(n["titel"]) == norm(titel)), None)
        return (f"# {n['titel']}\n\n{n['text']}", False) if n else ("Keine Notiz mit diesem Titel.", True)

    def t_notiz_anlegen(self, titel=None, text=None, art=None, tags=None):
        if not titel or not text:
            return "titel und text sind nötig.", True
        if any(norm(n["titel"]) == norm(titel) for n in self.h["notizen"]):
            return "Eine Notiz mit diesem Titel gibt es schon; sie wird nie überschrieben.", True
        self.h["notizen"].append({"titel": titel, "text": text, "art": art or "notiz", "tags": tags or ""})
        return f"Notiz angelegt: {titel}.", False

    def t_notiz_aus_link(self, link=None, hinweis=None, person=None):
        if not link or not str(link).startswith("http"):
            return "link ist eine Adresse https://…", True
        self.h["notizen"].append({"titel": link, "text": hinweis or "", "art": "notiz"})
        return "Gemerkt.", False

    def t_einkaufsliste(self, liste=None, person=None):
        if liste and norm(liste) not in ("einkaufsliste", ""):
            return f"Die Liste {liste} gibt es nicht.", True
        return "Einkaufsliste:\n" + "\n".join(f"- {d}" for d in self.h["einkaufsliste"]) if self.h["einkaufsliste"] else "Die Einkaufsliste ist leer.", False

    def t_einkaufsliste_dazu(self, dinge=None, liste=None, person=None, portionen=None, rezepte=None):
        if rezepte:
            return "Kein gemerktes Rezept mit diesem Namen.", True
        if liste and norm(liste) not in ("einkaufsliste", ""):
            return f"Die Liste {liste} gibt es nicht.", True
        neu = [d.strip() for d in re.split(r",|\bund\b", dinge or "") if d.strip()]
        if not neu:
            return "dinge ist leer.", True
        self.h["einkaufsliste"] += neu
        return "Auf der Einkaufsliste: " + ", ".join(neu) + ".", False

    def t_kontakte_suchen(self, text=None):
        ks = [k for k in self.h["kontakte"] if norm(text) and norm(text) in norm(k["name"] + " " + k["telefon"])]
        return "\n".join(f"{k['name']}: {k['telefon']}" for k in ks) or "Kein Kontakt gefunden.", False

    def t_dokumente_suchen(self, text=None):
        return "Keine Dokumente gefunden.", False

    def t_letzter_scan(self):
        return ("Letzter Scan: heute 17:07, 11 Seiten, 3 Dokumente:\n1. Muster Versicherung - Kfz-Versicherung Antrag\n"
                "2. Muster Versicherung - Beratungsprotokoll\n3. Muster Versicherung - Einwilligung"), False

    def t_scan_aendern(self, aktion=None, titel=None, nummer=None):
        if aktion not in ("ein_dokument", "wieder_trennen", "umbenennen"):
            return "aktion: ein_dokument, wieder_trennen oder umbenennen; es ist nichts geändert", True
        if aktion == "wieder_trennen":
            return "Dein letzter Scan ist nicht aus mehreren Dokumenten zusammengelegt, da gibt es nichts wieder zu trennen. Es ist nichts geändert.", True
        if aktion == "umbenennen" and not nummer:
            return "Dein letzter Scan hat 3 Dokumente. Welches soll so heißen?", True
        if aktion == "umbenennen":
            return f"Heißt jetzt „{titel}“.", False
        return (f"Ich fange an, fertig ist es noch nicht: Aus deinem Scan (heute 17:07) wird ein Dokument mit 11 Seiten: „{titel or 'Muster Versicherung - Kfz-Versicherung Antrag'}“. "
                "Du bekommst hier eine Nachricht, sobald es in Paperless liegt; das dauert ein paar Minuten."), False

    # --- the Automat ------------------------------------------------------------

    def t_entitaeten(self, domain=None, suche=None):
        gs = [g for g in self.h["geraete"] if (not domain or g["id"].startswith(domain + "."))
              and (not suche or norm(suche) in norm(g["name"] + " " + g["id"]))]
        return "\n".join(f"{g['id']} — {g['name']} — {g['zustand']}" for g in gs) or "Keine Entität gefunden.", False

    def t_automation_schreiben(self, yaml=None, id=None):
        if not yaml or not str(yaml).strip():
            return "yaml ist leer.", True
        self.entwuerfe.append({"id": id or "", "yaml": yaml})
        return ("Vorgemerkt, noch nicht geschrieben. Die Person bekommt einen vierstelligen Code auf ihr Telefon; "
                "nenn ihr die Automation in Worten und schreib sie erst mit automation_bestaetigen und dem Code, den sie dir sagt."), False

    def t_automation_bestaetigen(self, code=None):
        return "Der Code stimmt nicht.", True

    # --- Frage and Laib ---------------------------------------------------------

    def t_frage(self, frage=None):
        for wort, antwort in self.h.get("frage", {}).items():
            if wort in norm(frage):
                return antwort, False
        return "Dazu habe ich nichts gefunden.", False

    def t_laib_status(self, **_):
        return "Alles läuft.", False

    def t_laib_diag(self, **_):
        return "Keine Auffälligkeiten.", False

    def t_laib_inbox(self, **_):
        return "Die Inbox ist leer.", False

    def t_laib_wish(self, **_):
        return "Weitergegeben: es ist jetzt eine Box-Aufgabe für den Admin.", False

    def t_laib_aufgabe(self, **_):
        return "Weitergegeben.", False

    def t_laib_escalate(self, **_):
        return "Weitergegeben an den Admin.", False

    def t_laib_person_signal(self, **_):
        return "Vorgeschlagen; der Admin gibt es in der Inbox frei.", False


def passt(name: str, muster: str) -> bool:
    """a tool's name against a pattern of the suite (the bare name or a glob)"""
    return fnmatch.fnmatchcase(kurzname(name), muster) or fnmatch.fnmatchcase(name, muster)
