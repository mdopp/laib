"""The owner picked the voice and two spellings by ear (2026-12-29): „Timer“ and „ist“ said as they are said here.
stimme-aussprache sits between Home Assistant and Supertonic and must never leave the house silent."""
import asyncio, importlib.util, io, json, unittest
from contextlib import redirect_stdout
from pathlib import Path

T = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("stimme_aussprache", T / "stimme-aussprache.py")
aus = importlib.util.module_from_spec(spec)
spec.loader.exec_module(aus)

SATZ = "Der Nudeltimer ist in 5 Minuten fertig, das Listenende ist weit.  Timer"


class Spelling(unittest.TestCase):
    def test_words_are_written_as_they_sound(self):
        for text, want in {
            "Der Timer ist fertig.": "Der Taimer isst fertig.",
            "Dein Nudeltimer klingelt.": "Dein Nudel-Taimer klingelt.",
            "Ist noch ein timer an?": "Isst noch ein Taimer an?",
            "Zwei Timer, zwei Eiertimern": "Zwei Taimer, zwei Eier-Taimern",
            "Er isst Mist, das ist List.": "Er isst Mist, das isst List.",
            "Ein intimer, legitimer, maritimer Ort": "Ein intimer, legitimer, maritimer Ort",
            "Sentimental": "Sentimental",
        }.items():
            self.assertEqual(aus.sprich(text), want)


def info():
    return {"tts": [{"name": "supertonic", "voices": [{"name": "M3", "languages": ["de"]}]}], "asr": []}


class Relay(unittest.TestCase):
    def ask(self, sent, answer=b"", split=5):
        """what Supertonic got, and what Home Assistant got back"""
        got = []

        kinds = [k for k, *_ in aus.wyoming.Events().feed(sent)]

        async def tts(reader, writer):
            e = aus.wyoming.Events()
            while part := await reader.read(4096):
                got.extend(e.feed(part))
                if got and got[-1][0] == kinds[-1]:   # it heard all: it answers and is done
                    break
            writer.write(answer)
            await writer.drain()
            writer.close()

        async def run():
            up = await asyncio.start_server(tts, "127.0.0.1", 0)
            relay = await asyncio.start_server(aus.serve(up.sockets[0].getsockname()[:2]), "127.0.0.1", 0)
            r, w = await asyncio.open_connection(*relay.sockets[0].getsockname()[:2])
            for i in range(0, len(sent), split):
                w.write(sent[i:i + split])
                await w.drain()
            back = await asyncio.wait_for(r.read(), 10)
            w.close()
            up.close()
            relay.close()
            return back

        with redirect_stdout(io.StringIO()) as out:
            back = asyncio.run(run())
        self.assertEqual(out.getvalue(), "", "what the house says is never printed")
        return got, back

    def test_an_answer_asked_for_whole(self):
        got, _ = self.ask(aus.event("synthesize", {"text": "Der Timer ist aus.", "voice": {"name": "de_DE-thorsten-high"}}))
        self.assertEqual([(k, d) for k, d, *_ in got], [("synthesize", {"text": "Der Taimer isst aus."})], "a voice Supertonic does not know silences it")

    def test_a_streamed_answer_is_the_same_text_whole_and_in_parts(self):
        """Supertonic refuses a stream whose whole text is not its parts together"""
        for n in (1, 3, 7, 200):
            sent = aus.event("synthesize-start", {"voice": {"name": "x"}})
            sent += b"".join(aus.event("synthesize-chunk", {"text": SATZ[i:i + n]}) for i in range(0, len(SATZ), n))
            sent += aus.event("synthesize", {"text": SATZ, "voice": {"name": "x"}}) + aus.event("synthesize-stop", {})
            got, _ = self.ask(sent, split=64)
            kinds = [k for k, *_ in got]
            self.assertEqual((kinds[0], kinds[-2:]), ("synthesize-start", ["synthesize", "synthesize-stop"]))
            whole = got[-2][1]["text"]
            self.assertEqual(whole, aus.sprich(SATZ))
            self.assertEqual("".join(d["text"] for k, d, *_ in got if k == "synthesize-chunk"), whole, f"in parts of {n}")
            self.assertNotIn("voice", got[0][1])

    def test_the_voice_answers_for_the_language_assist_asks_for(self):
        _, back = self.ask(aus.event("describe", {}), aus.event("info", info()))
        (kind, data, *_), = aus.wyoming.Events().feed(back)
        self.assertEqual((kind, data["tts"][0]["voices"][0]["languages"]), ("info", ["de", "de_DE"]))

    def test_the_sound_passes_unchanged(self):
        pcm = bytes(range(256)) * 40
        head = {"type": "audio-chunk", "data": {"rate": 44100, "width": 2, "channels": 1}, "payload_length": len(pcm)}
        sound = json.dumps(head).encode() + b"\n" + pcm
        _, back = self.ask(aus.event("synthesize", {"text": "Ja."}), sound)
        self.assertEqual(back, sound)

    def test_supertonic_away_closes_at_once(self):
        async def run():
            free = await asyncio.start_server(lambda r, w: None, "127.0.0.1", 0)
            port = free.sockets[0].getsockname()
            free.close()
            await free.wait_closed()
            relay = await asyncio.start_server(aus.serve(port[:2]), "127.0.0.1", 0)
            r, w = await asyncio.open_connection(*relay.sockets[0].getsockname()[:2])
            got = await asyncio.wait_for(r.read(), 5)
            w.close()
            relay.close()
            return got
        self.assertEqual(asyncio.run(run()), b"")


class Units(unittest.TestCase):
    def test_home_assistant_reaches_the_relay_and_only_the_relay_the_voice(self):
        relay, voice = ((T / f"stimme-{n}.container").read_text() for n in ("aussprache", "supertonic"))
        self.assertEqual([l for l in (T / "stimme-sprache.pod").read_text().splitlines() if l.startswith("PublishPort")], ["PublishPort=127.0.0.1:10200:10200"])
        self.assertIn("TTS=127.0.0.1:10210", relay)
        self.assertIn("WYOMING_PORT=10210", voice)
        self.assertNotIn("PublishPort", relay + voice)
        self.assertIn("TTS_VOICE=M3", voice)
        self.assertIn("@sha256:", next(l for l in (T / "values.example.yml").read_text().splitlines() if l.startswith("TTS_IMAGE:")), "one person's image: a version somebody read")


if __name__ == "__main__":
    unittest.main()
