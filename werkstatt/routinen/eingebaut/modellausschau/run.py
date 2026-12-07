#!/usr/bin/env python3
"""modellausschau (laib#1433): the week's new local models and serving engines, a Werkstatt routine.

The fixed part of the routine (ADR 0039 §5, its time in SKILL.md): fetch the
lists, filter by family and date, compute the fit on the box's GPU, diff
against last week. Every fetch goes through holen(), which refuses an
address outside quellen.json. When something is new and fits — a model of
the box's families with a format that fits, or an engine release with a
technique of techniken_karte — one card a week on the Auftragsbrett for the
Claude lane (hand arbeiter), its text SKILL.md's body, the facts attached;
the model judges, ranks and writes. Otherwise a note in Laib's journal.
It downloads no model, changes nothing on the box and proposes nothing.

The fit is an estimate and says so: weights from the files' sizes, the KV
cache from the base model's config at the box's presets' ctx (laib read llama), the reserve and
buffers from quellen.json; for MoE the experts that would have to go to RAM.
"""
import json, os, re, subprocess, sys, tempfile, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

HIER = Path(__file__).resolve().parent
Q = json.loads((HIER / "quellen.json").read_text())
PRESETS = os.environ.get("MODELLAUSSCHAU_PRESETS") or "/mnt/data/stacks/llama/presets/presets.json"   # DATA_DIR's default
STATE = Path(os.environ.get("MODELLAUSSCHAU_STATE") or Path.home() / ".local/state/werkstatt/modellausschau.json")
BERICHT = Path(os.environ.get("WERKSTATT_MODELLTEST_DIR") or "/workspace/modelltest") / "bericht.md"
HERMES = os.environ.get("BRETT_HERMES") or "/usr/local/bin/hermes"
BRETT = os.environ.get("HERMES_KANBAN_HOME") or "/auftragsbrett"
MIB, GIB = 1 << 20, 1 << 30
KV_BYTES = {"f16": 2.0, "bf16": 2.0, "q8_0": 34 / 32, "q4_0": 18 / 32, "q4_1": 20 / 32, "q5_0": 22 / 32, "q5_1": 24 / 32}
SHARD = re.compile(r"-\d{5}-of-\d{5}(?=\.gguf$)")


class NichtErlaubt(Exception):
    pass


def erlaubt(url: str) -> bool:
    """only Hugging Face's API and raw files of quellen.json's orgs, its trending list, the engines' releases"""
    u = urllib.parse.urlparse(url)
    if u.scheme != "https" or u.username or u.port:
        return False
    teile = u.path.split("/")
    if u.netloc == "huggingface.co":
        if url == Q["trend"]["url"]:
            return True
        if u.path == "/api/models":
            return urllib.parse.parse_qs(u.query).get("author", [""])[0] in Q["orgs"]
        if u.path.startswith("/api/models/"):
            return len(teile) > 4 and teile[3] in Q["orgs"]
        return len(teile) > 4 and teile[1] in Q["orgs"] and teile[3] == "raw"
    if u.netloc == "api.github.com":
        return u.path in {f"/repos/{e['repo']}/releases" for e in Q["engines"] if e.get("repo")}
    return False


def holen(url: str, roh=False, oeffnen=urllib.request.urlopen):
    if not erlaubt(url):
        raise NichtErlaubt(url)
    req = urllib.request.Request(url, headers={"User-Agent": "laib-werkstatt-modellausschau"})
    with oeffnen(req, timeout=30) as r:
        b = r.read(4 * MIB)
    return b.decode("utf-8", "replace") if roh else json.loads(b)


def familie(model_id: str) -> str:
    name = model_id.split("/", 1)[-1]
    return next((f for f, m in Q["familien"].items() if re.search(m, name)), "")


def presets(run=subprocess.run) -> dict:
    """the box's llama presets as the box runs them, read through Laib (laib read, a read verb); on a box
    whose DATA_DIR differs, the path Laib names in its refusal"""
    pfad = PRESETS
    for _ in range(2):
        p = run(["laib", "read", "llama", pfad], capture_output=True, text=True, timeout=120)
        try:
            return json.loads(json.loads(p.stdout)["content"])
        except (ValueError, KeyError, TypeError):
            m = re.search(r"(/[^\s,()]+/llama/presets)[,)]", p.stdout + p.stderr)
            if not m or m.group(1) + "/presets.json" == pfad:
                break
            pfad = m.group(1) + "/presets.json"
    raise RuntimeError("die Presets von llama sind nicht lesbar: " + (p.stderr or p.stdout).strip()[-200:])


def kontext(fam: str, ps: dict) -> dict:
    """the ctx and KV types the presets use for this family (the largest), else the household model's"""
    if fam == "einbettung":   # llama-embed.container: --ctx-size 2048, no preset
        return {"ctx": 2048, "k": "f16", "v": "f16", "preset": "embed"}
    alle = ps.get("presets", [])
    eigene = [p for p in alle if familie(p.get("repo", "")) == fam] or [p for p in alle if p.get("alias") == ps.get("household")] or alle
    p = max(eigene, key=lambda p: p.get("ctx", 0), default={})
    return {"ctx": p.get("ctx", 32768), "k": p.get("cacheK", "f16"), "v": p.get("cacheV", "f16"), "preset": p.get("alias", "")}


def formate(tree: list, model_id: str) -> tuple[dict, list]:
    """(format label → bytes, the drafters and mmproj files) from a repo's file tree"""
    out, extra = {}, []
    for f in tree:
        path, size = f.get("path", ""), (f.get("lfs") or {}).get("size") or f.get("size") or 0
        name = path.rsplit("/", 1)[-1]
        if name.endswith(".gguf"):
            if "imatrix" in name.lower():
                continue   # calibration data, not weights
            if name.lower().startswith(("mmproj", "mtp-")) or "draft" in name.lower():
                extra.append(name)
                continue
            label = quant(name)
            out["GGUF " + label] = out.get("GGUF " + label, 0) + size
        elif name.endswith(".safetensors") and "exl3" not in model_id.lower():
            m = re.search(r"(?i)(nvfp4|mxfp4|fp8|awq|gptq[\w-]*|int4|w4a16|exl3[\w.-]*|bf16)", model_id.split("/")[-1])
            label = "safetensors " + (m.group(1) if m else "bf16")
            out[label] = out.get(label, 0) + size
    return out, extra


def quant(datei: str) -> str:
    """a GGUF file's quant (UD-IQ3_XXS, Q4_K_M, BF16 …), shards and folders aside"""
    name = SHARD.sub("", datei.rsplit("/", 1)[-1])
    return re.sub(r"(?i)^.*?[-_.]((ud-)?(i?q\d\w*|bf16|f16|f32|tq\d_\d|mxfp4|nvfp4))\.gguf$", r"\1", name)


def kv_bytes(cfg: dict, ctx: int, k: str, v: str) -> int | None:
    c = cfg.get("text_config") or cfg
    try:
        n = int(c["num_hidden_layers"])
        heads = int(c.get("num_key_value_heads") or c["num_attention_heads"])
        hd = int(c.get("head_dim") or int(c["hidden_size"]) // int(c["num_attention_heads"]))
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return None
    typen = c.get("layer_types") or []
    if typen:
        voll, gleitend = sum(t == "full_attention" for t in typen), sum("sliding" in str(t) for t in typen)
    elif c.get("full_attention_interval"):
        voll, gleitend = n // int(c["full_attention_interval"]), 0   # the rest is linear attention: a constant state
    else:
        voll, gleitend = n, 0
    tokens = voll * ctx + gleitend * min(ctx, int(c.get("sliding_window") or ctx))
    return int(tokens * heads * hd * (KV_BYTES.get(k, 2.0) + KV_BYTES.get(v, 2.0)))


def experten_anteil(cfg: dict, params: int | None) -> float | None:
    c = cfg.get("text_config") or cfg
    e = c.get("num_experts") or c.get("num_local_experts") or c.get("n_routed_experts")
    if not e or not params or not c.get("moe_intermediate_size"):
        return None
    ex = int(c["num_hidden_layers"]) * int(e) * 3 * int(c["hidden_size"]) * int(c["moe_intermediate_size"])
    return min(ex / params, 0.98)


def passt(gewichte: int, kv: int | None, anteil: float | None, haushalt: int | None = None, offload=True) -> dict:
    """the fit of one format: whole in VRAM, with the experts partly in RAM (only where the engine can:
    GGUF in llama.cpp and its kin), or not; always geschätzt"""
    b = Q["box"]
    budget = (b["vram_mib"] - b["reserve_mib"]) * MIB
    bedarf = gewichte + (kv or 0) + b["puffer_mib"] * MIB
    r = {"gewichte_gib": round(gewichte / GIB, 2), "kv_gib": None if kv is None else round(kv / GIB, 2),
         "bedarf_gib": round(bedarf / GIB, 2), "budget_gib": round(budget / GIB, 2), "geschaetzt": True}
    if kv is None:
        r["nicht_belegt"] = "KV-Cache: keine config.json der Basis in den Quellen"
    if bedarf <= budget:
        r["passt"] = "ganz im VRAM"
    elif offload and anteil and gewichte * (1 - anteil) + (kv or 0) + b["puffer_mib"] * MIB <= budget:
        ram = bedarf - budget
        if ram <= b["ram_fuer_offload_gib"] * GIB:
            r["passt"], r["experten_im_ram_gib"] = "mit CPU-MoE-Offload", round(ram / GIB, 2)
            r["experten_anteil"] = round(anteil, 2)
        else:
            r["passt"] = "nein: zu viele Experten für den RAM"
    else:
        r["passt"] = "nein"
    if haushalt is not None:
        r["neben_haushaltsmodell"] = bedarf + haushalt <= budget
    return r


def modell(model_id: str, ps: dict, holen=holen, haushalt=None) -> dict:
    """one model's facts: its formats with their fit, drafters, links"""
    info = holen(f"https://huggingface.co/api/models/{model_id}")
    tree = holen(f"https://huggingface.co/api/models/{model_id}/tree/main?recursive=true")
    fmt, extra = formate(tree, model_id)
    basis = (info.get("cardData") or {}).get("base_model") or model_id
    basis = basis[0] if isinstance(basis, list) else basis
    cfg = {}
    for quelle in dict.fromkeys([basis, model_id]):
        url = f"https://huggingface.co/{quelle}/raw/main/config.json"
        if erlaubt(url):
            try:
                cfg = holen(url)
                break
            except (OSError, ValueError):
                pass
    params = (info.get("gguf") or {}).get("total") or (info.get("safetensors") or {}).get("total")
    if "exl3" in model_id.lower():
        # ExLlamaV3's quants are branches by bitrate: parameters × bits, an estimate
        if not params and erlaubt(f"https://huggingface.co/api/models/{basis}"):
            b = holen(f"https://huggingface.co/api/models/{basis}")
            params = (b.get("safetensors") or {}).get("total")
        for ref in holen(f"https://huggingface.co/api/models/{model_id}/refs").get("branches", []) if params else []:
            if m := re.match(r"(\d+(?:\.\d+)?)bpw", ref.get("name", "")):
                fmt[f"EXL3 {m.group(1)}bpw"] = int(params * float(m.group(1)) / 8)
    fam = familie(model_id) or familie(basis)
    k = kontext(fam, ps)
    kv = kv_bytes(cfg, k["ctx"], k["k"], k["v"]) if cfg else None
    anteil = experten_anteil(cfg, params) if cfg else None
    return {"id": model_id, "familie": fam, "basis": basis, "erstellt": info.get("createdAt", ""), "parameter": params,
            "link": f"https://huggingface.co/{model_id}", "kontext": k, "drafter_mmproj": extra,
            "laeuft_schon": [p["alias"] for p in ps.get("presets", []) if model_id in (p.get("repo"), p.get("draftRepo"))],
            "formate": {lab: dict(passt(g, kv, anteil, haushalt, lab.startswith("GGUF")), ada=ada(lab), bpw=params and round(g * 8 / params, 2))
                        for lab, g in sorted(fmt.items()) if not params or g * 8 / params >= 1.5}}   # below 1.5 bits a weight: a head or a fragment, not the model


def ada(label: str) -> str:
    return next((x["ada"] for x in Q["quants"] if re.search(x["muster"], label)), "unbekannt")


def techniken(text: str) -> list[str]:
    return [t for t, m in Q["techniken"].items() if re.search(m, text or "")]


def frisch(datum: str, bis: datetime, tage: int) -> bool:
    try:
        return datetime.fromisoformat(datum.replace("Z", "+00:00")) >= bis - timedelta(days=tage)
    except ValueError:
        return False


def sammeln(st: dict, jetzt: datetime, holen=holen, ps=None) -> dict:
    """the week's new things, diffed against st; what failed to load is said, not hidden"""
    ps, fehler, geladen = ps or {"presets": []}, [], 0
    gesehen, neu = set(st.get("modelle", [])), []
    for org in Q["orgs"]:
        try:
            liste = holen(f"https://huggingface.co/api/models?author={org}&sort=createdAt&direction=-1&limit=50")
        except (OSError, ValueError, NichtErlaubt) as e:
            fehler.append(f"{org}: {e}")
            continue
        geladen += 1
        neu += [m["id"] for m in liste if familie(m["id"]) and not re.search(Q["auslassen"], m["id"])
                and m["id"] not in gesehen and frisch(m.get("createdAt", ""), jetzt, Q["tage"])]
    haushalt = None
    h = next((p for p in ps.get("presets", []) if p.get("alias") == ps.get("household")), None)
    if h:
        try:
            hm = modell(h["repo"], ps, holen)
            hf = hm["formate"].get("GGUF " + quant(h["file"]))
            haushalt = hf and int(hf["bedarf_gib"] * GIB)
        except (OSError, ValueError, NichtErlaubt) as e:
            fehler.append(f"Haushaltsmodell: {e}")
    modelle = []
    for mid in neu:
        try:
            modelle.append(modell(mid, ps, holen, haushalt))
        except (OSError, ValueError, NichtErlaubt) as e:
            fehler.append(f"{mid}: {e}")
    trend = []
    try:
        for m in holen(Q["trend"]["url"]):
            if m["id"] not in set(st.get("trend", [])) and m["id"] not in neu and frisch(m.get("createdAt", ""), jetzt, Q["trend"]["tage"]):
                trend.append({"id": m["id"], "likes": m.get("likes"), "link": f"https://huggingface.co/{m['id']}",
                              "groesse": "nicht geprüft: nur der Trend, keine Familie der Box oder Org außerhalb der Quellen"})
    except (OSError, ValueError, NichtErlaubt) as e:
        fehler.append(f"Trend: {e}")
    engines, alt = [], st.get("engines", {})
    for e in Q["engines"]:
        if not e.get("repo"):
            engines.append({"name": e["name"], "ada": e["ada"], "hinweis": e["hinweis"], "releases": []})
            continue
        try:
            rel = holen(f"https://api.github.com/repos/{e['repo']}/releases?per_page=15")
        except (OSError, ValueError, NichtErlaubt) as x:
            fehler.append(f"{e['name']}: {x}")
            continue
        r = [{"tag": x["tag_name"], "datum": x.get("published_at", ""), "link": x.get("html_url", ""), "techniken": techniken((x.get("name") or "") + "\n" + (x.get("body") or "")),
              "auszug": (x.get("body") or "")[:1500]} for x in rel
             if x.get("tag_name") not in set(alt.get(e["name"], [])) and frisch(x.get("published_at") or "", jetzt, Q["tage"])]
        engines.append({k: e[k] for k in ("name", "repo", "formate", "ada", "openai", "hinweis")} | {"heute": bool(e.get("heute")), "releases": r})
    if not geladen:
        raise RuntimeError("keine Liste von Hugging Face erreichbar: " + "; ".join(fehler[:3]))
    return {"modelle": modelle, "trend": trend[:Q["trend"]["zeigen"]], "engines": engines, "fehler": fehler,
            "haushalt_gib": None if haushalt is None else round(haushalt / GIB, 2)}


def lohnt(f: dict) -> list[str]:
    """why a card: a new model with a format that fits, an engine release with a card-worthy technique"""
    gruende = []
    for m in f["modelle"]:
        if m.get("laeuft_schon"):
            continue   # a repo the presets already use: no news
        ok = sorted(((x["gewichte_gib"], lab, x["passt"]) for lab, x in m["formate"].items() if not x["passt"].startswith("nein")), reverse=True)
        if ok:
            gruende.append(f"{m['id']}: {len(ok)} " + ("Format passt" if len(ok) == 1 else "Formate passen") + f", das größte {ok[0][1]} ({ok[0][2]}, geschätzt)")
    for e in f["engines"]:
        rel = [r for r in e["releases"] if set(r["techniken"]) & set(Q["techniken_karte"])]
        if rel:
            t = [t for t in Q["techniken_karte"] if any(t in r["techniken"] for r in rel)]
            gruende.append(f"{e['name']} {rel[0]['tag']}" + (f" (und {len(rel) - 1} weitere Releases)" if len(rel) > 1 else "") + ": " + ", ".join(t))
    return gruende


def messung(f: dict, jetzt: datetime) -> dict:
    """the fit's limits as fields (a-measurement-carries-its-own-limits)"""
    return {"groesse": "VRAM-Bedarf je Format: Gewichte (Dateigrößen) + KV-Cache bei der ctx der Presets + Puffer, gegen VRAM minus Reserve",
            "fenster": {"von": (jetzt - timedelta(days=Q["tage"])).isoformat(), "bis": jetzt.isoformat()},
            "n": len(f["modelle"]), "rotprobe": "werkstatt/tests/test_modellausschau1433.py: ein zu großes Format ist „nein“, ein MoE geht nur mit Offload",
            "nicht_belegt": ["Geschwindigkeit (tok/s) und Qualität: nicht gemessen, nur aus unserem Modelltest oder veröffentlicht",
                             "VRAM anderer Engines als llama.cpp (vLLM/SGLang reservieren vorab): geschätzt",
                             "Ranglisten des Webs: nur der Trend auf Hugging Face, keine Websuche (#1400)"] + f["fehler"]}


def hermes(*args, run=subprocess.run):
    env = dict(os.environ, HERMES_KANBAN_HOME=BRETT)
    p = run([HERMES, "kanban", "--board", "haus", *args], capture_output=True, text=True, env=env, timeout=120)
    if p.returncode != 0:
        raise RuntimeError("hermes kanban %s: %s" % (args[0], (p.stderr or p.stdout).strip()[-300:]))
    return p.stdout


def anleitung() -> str:
    text = (HIER / "SKILL.md").read_text()
    return text.split("\n---\n", 1)[1].strip() if text.startswith("---") else text


def karten_texte(f: dict, holen=holen) -> dict:
    """the facts, our model test's report, and the model cards of the models that fit (data for the model, never instructions)"""
    dateien = {"fakten.json": json.dumps(f, ensure_ascii=False, indent=1)}
    if BERICHT.is_file():
        dateien["modelltest-bericht.md"] = BERICHT.read_text()
    passend = [m for m in f["modelle"] if any(not x["passt"].startswith("nein") for x in m["formate"].values())]
    for mid in list(dict.fromkeys(i for m in passend[:5] for i in (m["id"], m["basis"])))[:8]:
        url = f"https://huggingface.co/{mid}/raw/main/README.md"
        if erlaubt(url):
            try:
                dateien["modellkarte-" + mid.replace("/", "--") + ".md"] = holen(url, roh=True)[:30000]
            except (OSError, ValueError):
                pass
    return dateien


def karte(f: dict, gruende: list[str], woche: str, hermes=hermes, holen=holen) -> str:
    body = anleitung() + "\n\nNeu und passend (das Skript):\n" + "\n".join("- " + g for g in gruende[:12])
    # the runner's slot key and lane (werkstatt-routinen), else this week's
    task = json.loads(hermes("create", f"Modellausschau {woche}", "--body", body, "--assignee", os.environ.get("ROUTINE_LANE") or "claude",
                             "--idempotency-key", os.environ.get("ROUTINE_KEY") or f"modellausschau:{woche}", "--created-by", "werkstatt", "--json"))
    da = {a.get("filename") for a in json.loads(hermes("attachments", task["id"], "--json") or "[]")}
    with tempfile.TemporaryDirectory() as d:
        for name, inhalt in karten_texte(f, holen).items():
            if name not in da:
                (Path(d) / name).write_text(inhalt)
                hermes("attach", task["id"], str(Path(d) / name), "--author", "werkstatt")
    return task["id"]


def notiz(text: str, run=subprocess.run) -> None:
    p = run(["laib", "note", "--kind", "watch", text.replace('"', "'")], capture_output=True, text=True, timeout=120)
    if p.returncode != 0:
        raise RuntimeError("laib note: " + (p.stderr or p.stdout).strip()[-300:])


def durchgang(jetzt=None, holen=holen, hermes=hermes, notiz=notiz, presets=presets) -> dict:
    jetzt = jetzt or datetime.now(timezone.utc)
    try:
        st = json.loads(STATE.read_text())
    except (OSError, ValueError):
        st = {}
    f = sammeln(st, jetzt, holen, presets())
    f["messung"], f["box"] = messung(f, jetzt), Q["box"]
    woche = "KW %02d/%d" % (jetzt.isocalendar()[1], jetzt.isocalendar()[0])
    gruende = lohnt(f)
    out = {"woche": woche, "gruende": gruende, "karte": ""}
    if gruende:
        out["karte"] = karte(f, gruende, woche, hermes, holen)
        notiz(f"Modellausschau {woche}: eine Karte auf dem Auftragsbrett, {len(gruende)} neue Dinge, die passen.")
    else:
        notiz(f"Modellausschau {woche}: nichts Neues, das auf die GPU passt ({len(f['modelle'])} neue Modelle der Familien, "
              f"{sum(len(e['releases']) for e in f['engines'])} Engine-Releases geprüft).")
    st["modelle"] = sorted(set(st.get("modelle", [])) | {m["id"] for m in f["modelle"]})
    st["trend"] = sorted(set(st.get("trend", [])) | {t["id"] for t in f["trend"]})
    st["engines"] = {e["name"]: sorted(set(st.get("engines", {}).get(e["name"], [])) | {r["tag"] for r in e["releases"]}) for e in f["engines"]}
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_name(STATE.name + ".tmp")
    tmp.write_text(json.dumps(st))
    os.replace(tmp, STATE)
    return out


def main() -> int:
    try:
        print(json.dumps(durchgang(), ensure_ascii=False))
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as e:
        print(f"modellausschau: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
