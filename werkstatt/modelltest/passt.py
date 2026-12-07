#!/usr/bin/env python3
"""Does a model fit the box's GPU? (werkstatt modelltest, the skill `modell-pruefen` step a.) An estimate
from the GGUF itself, before anything is downloaded or proposed: only the files' headers are read (HTTP
Range from the hub, a few MB), never the weights.

  python3 passt.py <repo> <datei> [--ctx 98304] [--cache q8_0] [--vram 16] [--reserve 1.5] [--json]
  python3 passt.py --lokal <datei.gguf> …

<datei> is the preset's `file` (a split file names its first shard; every shard is read). What it says:
the weights on the card and in RAM, the KV cache for the window, and the largest number of MoE expert
layers kept on the card (llama's `nCpuMoe`: how many go to RAM) that still fits; for a dense model
whether it fits at all. The box's card is 16 GB (RTX 2000 Ada); while a test model runs the household
model is unloaded (the `full` lease window, `--models-max 1`), so the card is the test model's alone.

Limits, as fields of the result (`nicht_belegt`): an estimate from tensor sizes, not a load. The KV cache
is counted for every attention layer at the full window, a sliding-window layer at its own window,
without any compression of the cache (Qwen 4 compresses some: then it needs less);
the compute buffer is `--reserve` (default 4.6 GB, from the one measurement on the box: RESERVE),
the token embedding is counted in RAM (llama.cpp keeps it on the CPU), a drafter or mmproj
file is not counted unless named with --extra. The answer is the llama log of the first load
(`CUDA0`, `CPU_Mapped`, `offloaded N/M layers`). Exit 0 fits (perhaps with nCpuMoe), 1 does not fit
even with every expert in RAM, 3 could not be read."""
import argparse, json, os, re, struct, sys, urllib.error, urllib.request

HF = os.environ.get("HF_ENDPOINT", "https://huggingface.co").rstrip("/")
GB = 1024 ** 3
# What the card needs beside weights and KV (CUDA context, compute buffers, the MTP head's work), from the one
# measurement on the box (laib#1348, Qwen 4 IQ2_XXS, nCpuMoe 4, q8_0 cache): 9.98 GB of weights with the KV of
# 98304 tokens (1.10 GB) loaded and answered, with that of 131072 (1.47 GB) it ran out of memory: between
# 4.55 and 4.9 GB. Another architecture may need less; the estimate errs on the side of fitting less (it
# gives the household's Qwen 3.6 nCpuMoe 8 at 131072, which runs with llama's own fit and none set).
RESERVE = 4.6
RAM_FREI = 17.0   # GB the box's other services leave free (templates/llama/README.md, Qwen 4 Q4)
CACHE_BYTES = {"f32": 4.0, "f16": 2.0, "bf16": 2.0, "q8_0": 34 / 32, "q5_1": 24 / 32, "q5_0": 22 / 32,
               "q4_1": 20 / 32, "q4_0": 18 / 32, "iq4_nl": 18 / 32}
CPU_TENSOR = re.compile(r"token_embd|engram|ngram", re.I)   # input tensors (also per_layer_token_embd): llama.cpp keeps them on the CPU
EXPERTS = re.compile(r"^blk\.(\d+)\.ffn_(up|down|gate|gate_up)_exps")


class Unlesbar(Exception):
    pass


class Quelle:
    """bytes of one GGUF from the start, read in growing ranges (local file or the hub)"""

    def __init__(self, url: str | None = None, pfad: str | None = None):
        self.url, self.pfad, self.buf, self.groesse = url, pfad, b"", None

    def holen(self, bis: int):
        if self.pfad:
            with open(self.pfad, "rb") as f:
                self.buf = f.read(bis)
            self.groesse = os.path.getsize(self.pfad)
            return
        req = urllib.request.Request(self.url, headers={"Range": f"bytes=0-{bis - 1}", "User-Agent": "werkstatt-modelltest"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                self.buf = r.read(bis)
                cr = r.headers.get("Content-Range", "")
                self.groesse = int(cr.rpartition("/")[2]) if cr.rpartition("/")[2].isdigit() else \
                    int(r.headers.get("Content-Length") or 0) or None
        except (urllib.error.URLError, OSError, ValueError) as e:
            raise Unlesbar(f"{self.url}: {e}") from None

    def lesen(self, pos: int, n: int) -> bytes:
        while pos + n > len(self.buf):
            if self.groesse is not None and len(self.buf) >= self.groesse:
                raise Unlesbar("die Datei endet im Kopf")
            self.holen(max(4 << 20, 2 * len(self.buf), pos + n))
        return self.buf[pos:pos + n]


SKALAR = {0: "<B", 1: "<b", 2: "<H", 3: "<h", 4: "<I", 5: "<i", 6: "<f", 7: "<?", 10: "<Q", 11: "<q", 12: "<d"}


def kopf(q: Quelle) -> tuple[dict, list[tuple[str, int]], int]:
    """(metadata, [(tensor name, bytes)], file size) from a GGUF's header; a tensor's size is the distance to
    the next tensor's offset (no table of quant types needed)"""
    pos = 0

    def nimm(fmt):
        nonlocal pos
        n = struct.calcsize(fmt)
        v = struct.unpack(fmt, q.lesen(pos, n))[0]
        pos += n
        return v

    def text():
        nonlocal pos
        n = nimm("<Q")
        v = q.lesen(pos, n).decode(errors="replace")
        pos += n
        return v

    def wert(t):
        if t in SKALAR:
            return nimm(SKALAR[t])
        if t == 8:
            return text()
        if t == 9:
            et, n = nimm("<I"), nimm("<Q")
            werte = [wert(et) for _ in range(n)]
            return werte if et != 8 and n <= 4096 else len(werte)   # a vocabulary is counted, not kept
        raise Unlesbar(f"unbekannter Typ {t} im Kopf")

    if q.lesen(0, 4) != b"GGUF":
        raise Unlesbar("keine GGUF-Datei")
    pos = 4
    if nimm("<I") < 2:
        raise Unlesbar("GGUF-Version zu alt")
    n_t, n_kv = nimm("<Q"), nimm("<Q")
    meta = {}
    for _ in range(n_kv):
        k = text()
        meta[k] = wert(nimm("<I"))
    infos = []
    for _ in range(n_t):
        name = text()
        dims = nimm("<I")
        pos += 8 * dims
        nimm("<I")
        infos.append((name, nimm("<Q")))
    align = int(meta.get("general.alignment") or 32)
    start = (pos + align - 1) // align * align
    if q.groesse is None:
        raise Unlesbar("die Größe der Datei ist unbekannt")
    infos.sort(key=lambda x: x[1])
    ende = [o for _, o in infos[1:]] + [q.groesse - start]
    return meta, [(n, e - o) for (n, o), e in zip(infos, ende)], q.groesse


def shards(datei: str) -> list[str]:
    m = re.search(r"-00001-of-(\d{5})\.gguf$", datei)
    if not m:
        return [datei]
    return [f"{datei[:m.start()]}-{i:05d}-of-{m.group(1)}.gguf" for i in range(1, int(m.group(1)) + 1)]


def schaetzen(meta: dict, tensoren: list[tuple[str, int]], ctx: int, cache: str, vram_gb: float, reserve_gb: float,
              extra_gb: float = 0.0, ram_gb: float = RAM_FREI) -> dict:
    arch = meta.get("general.architecture", "?")
    m = lambda k, d=None: meta.get(f"{arch}.{k}", d)   # noqa: E731
    lagen = int(m("block_count", 0) or 0)
    kv = m("attention.head_count_kv", m("attention.head_count", 0))
    koepfe = m("attention.head_count", 0)
    if isinstance(koepfe, list):
        koepfe = max(koepfe or [0])
    emb = int(m("embedding_length", 0) or 0)
    k_len = int(m("attention.key_length", 0) or (emb // koepfe if koepfe else 0))
    v_len = int(m("attention.value_length", 0) or k_len)
    rekurrent = m("attention.recurrent_layers")
    intervall = int(m("full_attention_interval", 0) or 0)
    fenster, muster = int(m("attention.sliding_window", 0) or 0), m("attention.sliding_window_pattern")
    k_swa, v_swa = int(m("attention.key_length_swa", 0) or k_len), int(m("attention.value_length_swa", 0) or v_len)
    kv_bytes, kv_lagen = 0.0, 0
    for i in range(lagen):
        h = (kv[i] if i < len(kv) else 0) if isinstance(kv, list) else kv
        if not h:                                                   # no attention in this layer
            continue
        if isinstance(rekurrent, list) and i < len(rekurrent) and rekurrent[i]:
            continue                                                # a hybrid model's recurrent layer
        if not isinstance(kv, list) and not isinstance(rekurrent, list) and intervall and (i + 1) % intervall:
            continue
        swa = fenster and isinstance(muster, list) and i < len(muster) and muster[i]
        kv_lagen += 1                                               # a sliding-window layer keeps its window only
        kv_bytes += h * ((k_swa + v_swa) * min(ctx, fenster) if swa else (k_len + v_len) * ctx) * CACHE_BYTES[cache]
    experten: dict = {}
    gpu, cpu = 0, 0
    for name, b in tensoren:
        if CPU_TENSOR.search(name):
            cpu += b
            continue
        e = EXPERTS.match(name)
        if e:
            experten[int(e.group(1))] = experten.get(int(e.group(1)), 0) + b
        gpu += b
    frei = vram_gb * GB - reserve_gb * GB - extra_gb * GB - kv_bytes
    # llama's --n-cpu-moe N keeps the experts of the first N layers in RAM (layers differ in quant: summed in order)
    n_cpu, im_ram = None, 0
    for n in range(0, len(experten) + 1):
        im_ram = sum(experten.get(i, 0) for i in sorted(experten)[:n])
        if gpu - im_ram <= frei:
            n_cpu = n
            break
    auf_karte = gpu - im_ram if n_cpu is not None else gpu
    je_lage = sum(experten.values()) / len(experten) if experten else 0
    return {"architektur": arch, "lagen": lagen, "kv_lagen": kv_lagen, "ctx": ctx, "cache": cache,
            "gewichte_gb": round((gpu + cpu) / GB, 2), "auf_karte_gb": round(auf_karte / GB, 2),
            "im_ram_gb": round((cpu + (im_ram if n_cpu is not None else 0)) / GB, 2), "kv_gb": round(kv_bytes / GB, 2),
            "reserve_gb": reserve_gb, "extra_gb": extra_gb, "vram_gb": vram_gb,
            "moe": bool(experten), "experten_je_lage_gb": round(je_lage / GB, 3) if experten else None,
            "passt": n_cpu is not None, "n_cpu_moe": n_cpu,
            "ram_knapp": (cpu + (im_ram if n_cpu is not None else 0)) / GB > ram_gb, "ram_frei_gb": ram_gb,
            "summe_karte_gb": round((auf_karte + kv_bytes) / GB + reserve_gb + extra_gb, 2),
            "nicht_belegt": "eine Schätzung aus den Tensorgrößen, kein Laden: KV je Attention-Lage über das Fenster "
                            "(Sliding-Window-Lagen über ihres), ohne Kompression des Caches; Rechenpuffer als Reserve; die "
                            "Antwort ist das llama-Log des ersten Ladens (CUDA0, CPU_Mapped, offloaded N/M)"}


def satz(r: dict) -> str:
    teile = [f"{r['architektur']}, {r['lagen']} Lagen, Gewichte {r['gewichte_gb']} GB, KV-Cache {r['kv_gb']} GB "
             f"bei ctx {r['ctx']} ({r['cache']}), Reserve {r['reserve_gb']} GB, Karte {r['vram_gb']} GB."]
    if not r["passt"]:
        teile.append("Passt nicht auf die Karte, auch nicht mit allen Experten im RAM: kleineres Quant oder kleineres Fenster.")
    elif r["n_cpu_moe"]:
        teile.append(f"Passt mit nCpuMoe {r['n_cpu_moe']} (Experten der ersten {r['n_cpu_moe']} Lagen im RAM, Ø {r['experten_je_lage_gb']} GB je Lage): "
                     f"{r['summe_karte_gb']} GB auf der Karte, {r['im_ram_gb']} GB im RAM.")
    else:
        teile.append(f"Passt ganz auf die Karte: {r['summe_karte_gb']} GB, {r['im_ram_gb']} GB im RAM.")
    if r["passt"] and r["ram_knapp"]:
        teile.append(f"Eng im RAM: mehr als die etwa {r['ram_frei_gb']:g} GB, die die anderen Dienste frei lassen; was nicht "
                     "passt, liest llama je Token wieder von der NVMe (langsamer, `laib auslastung`: Swap).")
    return " ".join(teile) + " Schätzung: " + r["nicht_belegt"] + "."


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="passt.py", description="Passt ein Modell auf die Grafikkarte der Box? (Schätzung aus dem GGUF-Kopf)")
    ap.add_argument("repo", nargs="?")
    ap.add_argument("datei", nargs="?")
    ap.add_argument("--lokal", help="eine GGUF-Datei hier statt aus dem Hub")
    ap.add_argument("--ctx", type=int, default=98304)
    ap.add_argument("--cache", choices=sorted(CACHE_BYTES), default="q8_0")
    ap.add_argument("--vram", type=float, default=16.0)
    ap.add_argument("--reserve", type=float, default=RESERVE,
                    help="GB für CUDA und Rechenpuffer (Standard gemessen an Qwen 4 auf der Box, laib#1348)")
    ap.add_argument("--ram", type=float, default=RAM_FREI, help="GB RAM, die die anderen Dienste frei lassen")
    ap.add_argument("--extra", type=float, default=0.0, help="GB weiterer Dateien auf der Karte (Drafter, mmproj)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        if a.lokal:
            namen = shards(a.lokal)
            quellen = [Quelle(pfad=n) for n in namen]
        elif a.repo and a.datei:
            namen = shards(a.datei)
            quellen = [Quelle(url=f"{HF}/{a.repo}/resolve/main/{n}") for n in namen]
        else:
            ap.error("repo und datei, oder --lokal")
        meta, tensoren = {}, []
        for q in quellen:
            m, t, _ = kopf(q)
            meta = meta or m
            tensoren += t
    except (Unlesbar, OSError) as e:
        print(f"passt.py: nicht lesbar: {e}", file=sys.stderr)
        return 3
    r = schaetzen(meta, tensoren, a.ctx, a.cache, a.vram, a.reserve, a.extra, a.ram)
    r["dateien"] = namen
    print(json.dumps(r, ensure_ascii=False) if a.json else satz(r))
    return 0 if r["passt"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
