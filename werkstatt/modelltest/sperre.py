"""One model test at a time (owner 2026-12-11: „Ich kann im Interface leider nicht sagen, dass ein Modell alle Tests
JETZT durchführen soll.“): the night's plan, the poller of „Jetzt starten“ (`werkstatt modelltest sofort`) and a
command line's `werkstatt modelltest run` share one lock, an flock on `laeuft.lock` in the test's folder. The kernel
lets it go when the process ends, however it ends, so a killed test never leaves it held. The holder writes who it is
into the file, so the one who waits can say for whom.

A test started by an older image takes no lock: `fremd()` sees its process (`modelltest run|plan`) all the same."""
import fcntl
import os
import re
import subprocess
import time
from pathlib import Path

NAME = "laeuft.lock"
LAUF = re.compile(r"modelltest(\.py)?\s+(run|plan)\b")


class Sperre:
    def __init__(self, ordner: Path, was: str):
        self.pfad, self.was, self.f = Path(ordner) / NAME, was, None

    def _oeffnen(self):
        self.pfad.parent.mkdir(parents=True, exist_ok=True)
        return open(self.pfad, "a+")

    def versuchen(self) -> bool:
        """take it if nobody holds it; True when this process holds it now"""
        if self.f is not None:
            return True
        f = self._oeffnen()
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            f.close()
            return False
        self.f = f
        f.seek(0)
        f.truncate()
        f.write(f"{self.was}, seit {time.strftime('%H:%M')}\n")
        f.flush()
        return True

    def warten(self, say=print, sleep=time.sleep, alle_s: float = 30):
        """take it, waiting as long as another test holds it; said once, with whom"""
        gesagt = False
        while not self.versuchen():
            if not gesagt:
                say(f"Ein anderer Modelltest läuft ({self.halter()}); dieser wartet, bis er fertig ist …")
                gesagt = True
            sleep(alle_s)

    def halter(self) -> str:
        return wer(self.pfad.parent)

    def freigeben(self):
        if self.f is not None:
            self.f.close()   # closing drops the flock
            self.f = None


def wer(ordner: Path) -> str:
    """who holds the lock, as the holder wrote it; „ein Test“ when it says nothing"""
    try:
        return (Path(ordner) / NAME).read_text().strip() or "ein Test"
    except OSError:
        return "ein Test"


def fremd(ps: list[str] | None = None, eigen: set[str] | None = None) -> str | None:
    """a model test's process this lock does not know of (an older image's run, a hand's script), said as „von Hand:
    <model>, <suite>“; None when there is none"""
    zeilen = ps if ps is not None else subprocess.run(["ps", "-eo", "pid=,args="], capture_output=True, text=True).stdout.splitlines()
    eigen = eigen if eigen is not None else {str(os.getpid()), str(os.getppid())}
    for z in zeilen:
        teile = z.split(None, 1)
        if len(teile) == 2 and teile[0] not in eigen and (m := LAUF.search(teile[1])):
            if m.group(2) == "plan":
                return "der Plan der Nacht"
            rest = teile[1][m.end():].split()
            modelle = [w for w in rest if not w.startswith("-")][:1]
            suite = rest[rest.index("--suite") + 1] if "--suite" in rest[:-1] else "alle"
            return f"von Hand: {', '.join(modelle) or '?'}, {suite}"
    return None
