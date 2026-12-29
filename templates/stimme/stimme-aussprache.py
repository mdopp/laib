"""How it is pronounced (owner 2026-12-29: „Timer und "ist" sind wohl problemzohnen … "timmer" und "is" wird meist gesagt“).

Home Assistant's Wyoming entry for speaking points here (AUSSPRACHE_LISTEN, 10200); everything goes on to
Supertonic (TTS, 127.0.0.1:10210 in their pod) and back, but for three things:

- the words it says wrong are written as they sound: „Nudeltimer“ -> „Nudel-Taimer“, „ist“ -> „isst“. The spelling is the
  one the owner picked by ear. A new one is a line in `sprich` and a case in tests/test_aussprache.py;
- the house has one voice: a voice asked for by name (Home Assistant remembers the one before) is left out, else
  Supertonic refuses and the house is silent;
- the voice also answers for „de_DE“, the language Piper had and Assist's pipeline still asks for.

Nothing it speaks is kept or printed. The standard library only.
"""
import asyncio
import importlib.util
import json
import os
import pathlib
import re

spec = importlib.util.spec_from_file_location("stimme_wakes", pathlib.Path(__file__).with_name("stimme-wakes.py"))
wyoming = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wyoming)

KEIN_TIMER = {"in", "legi", "illegi", "mari", "ul", "ver"}   # „intimer“, „legitimer“, „maritimer“
TIMER = re.compile(r"\b(\w*?)timer(s|n)?\b", re.I)
IST = re.compile(r"\b([Ii])st\b")


def sprich(text: str) -> str:
    """text as Supertonic has to read it to say it right; no rule looks past a space, so a stream may be cut there"""
    def timer(m):
        if m[1].lower() in KEIN_TIMER:
            return m[0]
        return (m[1] + "-" if m[1] else "") + "Taimer" + (m[2] or "")
    return IST.sub(r"\1sst", TIMER.sub(timer, text))


def event(kind: str, data: dict) -> bytes:
    body = json.dumps(data, ensure_ascii=False).encode()
    return json.dumps({"type": kind, "data_length": len(body)}).encode() + b"\n" + body


class Run:
    """one connection, both directions"""

    def __init__(self):
        self.rest = ""   # the word a chunk of a streamed answer ended in

    def see(self, kind, data, payload, raw: bytes) -> bytes:
        """the event's bytes as they go on"""
        if kind == "synthesize-chunk":
            text = self.rest + str(data.get("text") or "")
            cut = max((i + 1 for i, c in enumerate(text) if c.isspace()), default=0)
            self.rest = text[cut:]
            return event(kind, {**data, "text": sprich(text[:cut])}) if cut else b""
        if kind in ("synthesize", "synthesize-start", "synthesize-stop"):
            data.pop("voice", None)
            if "text" in data:
                data["text"] = sprich(str(data["text"]))
            rest, self.rest = self.rest, ""
            return (event("synthesize-chunk", {"text": sprich(rest)}) if rest else b"") + event(kind, data)
        if kind == "info":
            for program in data.get("tts") or []:
                for voice in program.get("voices") or []:
                    voice["languages"] = sorted({"de", "de_DE", *(voice.get("languages") or [])})
            return event(kind, data)
        return raw


def serve(tts: tuple):
    async def handle(reader, writer):
        try:
            ur, uw = await asyncio.open_connection(*tts)
        except OSError:
            writer.close()   # Supertonic is away or still fetches its models: Home Assistant sees it as before
            return
        run = Run()
        await asyncio.gather(wyoming.pump(reader, uw, wyoming.Events(), run), wyoming.pump(ur, writer, wyoming.Events(), run), return_exceptions=True)
    return handle


async def main() -> None:
    host, port = wyoming.hostport(os.environ.get("AUSSPRACHE_LISTEN", "127.0.0.1:10200"))
    server = await asyncio.start_server(serve(wyoming.hostport(os.environ.get("TTS", "127.0.0.1:10210"))), host, port)
    print(f"stimme-aussprache: on {host}:{port}, Supertonic behind it", flush=True)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main())
