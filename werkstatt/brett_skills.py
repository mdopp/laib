#!/usr/bin/env python3
"""Which of the guide's skills an order gets, on both lanes (owner 2026-12-22: „Ja mach das“).

Until then a worker was only offered the guide's skills and decided itself: on the board a guide skill was opened
in 8 of 22 real orders of the lane qwen, the one on writing for people in 2, and Hermes shows a worker 60
characters of each description. A step that must always happen is code (rule 1 of laib's CLAUDE.md), so:

- **waehlen()** gives an order at most MAX skills, by this table alone, no model: the skills its text names, then
  the ones its words ask for (WOERTER), then its kind's (JE_ART; the kind is brett_route.py's, by its rules);
- it gets their **short form**, the section „## Kurz“ of each SKILL.md (KURZ_MAX characters at most, a test holds
  it): the household's models have small windows, and the whole text is one skill_view away;
- the rules for writing to a person (IMMER) are in every worker's instructions already, whatever the order is;
- the worker may still open any skill.

What an order was given and what its worker opened is on its run, `skills: {"gegeben": [{name, titel}],
"geoeffnet": [...]}` (Homes shows the titles). Stdlib only: werkstatt-brett, its arbeiter, the plugin laib-kontext
and the Claude lane load this file."""
import json, os, re

GUIDE = os.environ.get("BRETT_GUIDE") or "/opt/werkstatt/guide"
IMMER = "schreib-fuer-menschen"   # in the SOUL and the Claude lane's protocol, on every order
MAX = 2                           # besides it
KURZ_MAX = 1100

# the kind of the card (brett_route.KINDS) → its skills, when nothing more special filled the places
JE_ART = {"code": ("fertig-pruefen",), "termine": ("fertig-pruefen",), "recherche": ("fertig-pruefen",),
          "dokumente": ("fertig-pruefen",), "haushalt": (), "plaudern": ()}

# words that ask for one skill, the most special first; matched on title and brief in lower case. „haus“ alone is no
# device: an order for a voxel house once opened geraete-im-haus
WOERTER = (
    ("modell-pruefen", r"modelltest|modellvergleich|\bgguf\b|\bquant(en|s|isierung)?\b|(neues|anderes|welches) (sprach)?modell|modelle? (prüf|test|vergleich)\w*"),
    ("alte-platte-einlesen", r"(alte|externe|usb)[ns]?[- ]?(fest)?platte\b.*(einles|import|kopier|foto|bilder|musik)|usb-?stick\b.*(einles|import|kopier|foto|bilder|musik)"),
    ("does-this-belong-in-laib", r"gehör\w*\b.{0,60}\bin laib\b"),
    ("geraete-im-haus", r"\b(?!\w*(pflicht|öffentlicht|schlicht))\w*(licht|lichter|lampen?|leuchten?)\b|heizung\w*|thermostat\w*|rolll[aä]den\b|\brollos?\b|jalousien?\b|steckdosen?\b|"
                        r"lichtschalter|bewegungsmelder|(tür|fenster)(kontakt|sensor)\w*|home[ -]?assistant|sprachassistent\w*|staubsauger|waschmaschine|"
                        r"\bautomation(en)?\b"),
    ("tor-nach-wirkung", r"freigaberegel\w*|freigabestufe\w*|wer .{0,40}(freigeben|genehmigen) (muss|darf)|berechtigungs\w*|rechtekonzept\w*"),
    ("pruefung-bauen", r"\b(health-?checks?|gesundheitsprüfung|tests?|prüfung(en)?|probe)\b.{0,30}\b(schreib|bau|ergänz|einricht)\w*|"
                       r"\b(schreib|bau|ergänz|richte)\w*\b.{0,30}\b(health-?checks?|gesundheitsprüfung|tests?|prüfung(en)?)\b"),
    ("fuehre-mich", r"führ mich|eine frage nach der anderen|(mehrere|alle|offenen?) (entscheidungen|fragen)"),
    ("these-log-auswertung", r"\b(?!beispiel)\w*spiel\b|simulation\w*|web-?seite\b|\bseite\b.{0,60}\b(bau|erstell|mach|programmier)\w*|(bau|erstell|mach|programmier)\w*\b.{0,60}\b(seite|app|skript|programm|dienst)\b|voxel\w*"),
)


def _teil(name, guide=None):
    """a skill's SKILL.md; "" when there is none (a name is a folder's name, never a path)"""
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,80}", str(name or "")):
        return ""
    try:
        with open(os.path.join(str(guide or GUIDE), "skills", name, "SKILL.md"), encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def alle(guide=None):
    """the guide's skills by name"""
    try:
        return sorted(n for n in os.listdir(os.path.join(str(guide or GUIDE), "skills")) if _teil(n, guide))
    except OSError:
        return []


def titel(name, guide=None):
    """what a person reads for a skill: its `titel`, else its name"""
    m = re.search(r"(?m)^titel: *(.+?) *$", _teil(name, guide).split("\n---\n", 1)[0])
    return m.group(1) if m else str(name)


def kurz(name, guide=None):
    """a skill's short form: its section „## Kurz“; "" when it has none"""
    m = re.search(r"(?ms)^## Kurz\n\n(.+?)(?=\n\n(?!- )|\Z)", _teil(name, guide))
    return m.group(1).strip() if m else ""


def waehlen(text, art=None, guide=None):
    """the skills an order gets besides IMMER, at most MAX, by the table: named in its text, its words, its kind"""
    t = (text or "").lower()
    da = alle(guide)
    genannt = [n for n in da if re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(n), t)]
    worte = [n for n, m in WOERTER if re.search(m, t)]
    out = []
    for n in genannt + worte + list(JE_ART.get(art or "", ())):
        if n in da and n != IMMER and n not in out:
            out.append(n)
    return out[:MAX]


def mit_titel(namen, guide=None):
    return [{"name": n, "titel": titel(n, guide)} for n in namen]


def vorgabe(namen, ganz, guide=None):
    """the given skills as the worker reads them, "" for none; ganz: how the lane opens a whole one (%s: its name)"""
    teile = ["### %s (%s)\n%s" % (titel(n, guide), n, kurz(n, guide)) for n in namen if kurz(n, guide)]
    if not teile:
        return ""
    return ("Für diesen Auftrag gilt außerdem, in Kurzform (die Werkstatt hat es nach der Art des Auftrags ausgesucht; "
            "den ganzen Text gibt " + ganz + "):\n\n" + "\n\n".join(teile) + "\n")


def geoeffnet(tool, args, guide=None):
    """the guide's skill this tool call opens, else None: Hermes' skill_view and Claude Code's Skill by name, a file
    read or a command by its path (…/skills/<name>/SKILL.md). A name the guide does not have opened nothing."""
    args = args if isinstance(args, dict) else {}
    if tool == "skill_view":
        namen = [args.get("name")]
    elif tool == "Skill":
        namen = [args.get("skill") or args.get("command")]
    elif tool in ("read_file", "Read", "terminal", "Bash"):
        namen = re.findall(r"skills/(?:laib/)?([a-z0-9-]+)/SKILL\.md", str(args.get("path") or args.get("file_path") or args.get("command") or ""))
    else:
        return None
    for n in namen:
        n = str(n or "").split(":")[-1].split("/")[-1]
        if _teil(n, guide):
            return n
    return None


def lesen(pfad):
    """the run's record in the file the arbeiter keeps for it; None when there is none"""
    try:
        with open(pfad) as f:
            d = json.load(f)
    except (OSError, ValueError, TypeError):
        return None
    return d if isinstance(d, dict) and isinstance(d.get("gegeben"), list) and isinstance(d.get("geoeffnet"), list) else None


def merken(stand, name, guide=None):
    """name added to what the run opened; False when it is there already"""
    if any(isinstance(x, dict) and x.get("name") == name for x in stand["geoeffnet"]):
        return False
    stand["geoeffnet"].append({"name": name, "titel": titel(name, guide)})
    return True
