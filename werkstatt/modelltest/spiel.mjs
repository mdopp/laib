// werkstatt modelltest: one game page in the Werkstatt's headless Chromium
// (#1334's Playwright, /opt/werkstatt/browser), at phone size, with touch.
// One JSON argument in ({file, out, art}), one JSON line out; the verdict is
// pruefen.py's, this only measures. art: asteroid (the default), flipper or
// voxel, each a look of its own (below).
//
// What a person sees — loading, the fake clock, the frames, the text, the core
// of each game and its three screenshots — is blick.mjs, the public half: the
// card's folder holds a copy, which `python3 pruefe.py` runs. This file adds
// what stays hidden: the asteroid's buttons, the pinball's keys and its run
// after the play, the voxel world's drag and its fake ./agent's three phases.
// A start screen is tapped away first (blick.laden); a page still on its
// start screen after that fails „Startbildschirm verlassen“. Two loads of one
// page are not compared: a game that reads performance.now() at a tap drifts
// apart from itself by the load's few real milliseconds.
//
// voxel is served from a made-up origin (http://spiel.test/, Playwright's
// routes: nothing leaves the cell, which has no network) so its `./agent` is a
// fake endpoint of this script: first it answers in the contract, then it
// hangs (longer than the contract's timeout), then it fails; the page must
// keep running through all three and keep to the contract's limits.
//
// flipper and voxel leave three screenshots beside out for the judge
// (bild-start.png, bild-5s.png, bild-eingabe.png: right after the start, 5 s
// later, after a tap or a drag; pruefen.py). Every game leaves its console as
// log.txt beside out and its „[spiel]“ log summed up (blick.protokoll): what
// the game tells about itself over the whole run, the same way the card's
// own check sees it.
import { chromium, W, H, KAUM, tippen, ziehen, laufen, laden, startknopf, vermessen, bild, anders, halten, foto,
  kernFlipper, kernVoxel, kernUrteil, protokoll } from "./blick.mjs";

const HALTEN = 700;
const zahl = (page, name) => page.evaluate((n) => window[n], name);
const gerufen = (page) => zahl(page, "__gerufen");
const ordner = (o) => o.out.replace(/\/[^/]*$/, "");

async function asteroid(o, browser, dek) {
  const { page, errors, cdp, vorStart } = await laden(browser, dek, o.file);
  const a = await bild(page, dek);
  await page.clock.runFor(3000);
  const b = await bild(page, dek);
  const m = await vermessen(page);
  const ziele = m.knoepfe.length >= 2 ? m.knoepfe : [0.125, 0.375, 0.625, 0.875].map((f) => ({ x: W * f, y: H * 0.93 }));
  const fehlerVorher = errors.length;
  let wirkt = 0;
  for (const p of ziele) {
    const vor = await gerufen(page);
    await tippen(page, cdp, p, HALTEN);
    if ((await gerufen(page)) > vor) wirkt++;
  }
  const c = await bild(page, dek);
  await page.clock.runFor(1500);
  const d = await bild(page, dek);
  await page.screenshot({ path: o.out });
  const log = await protokoll(page, ordner(o));
  const bewegung = anders(a, b), danach = anders(c, d), gespielt = anders(vorStart, d);
  const nochStart = !!(await startknopf(page));
  return {
    ok: true,
    errors: [...new Set(errors)],
    fehlerBeimTippen: errors.length > fehlerVorher,
    canvas: m.canvas,
    knoepfe: m.knoepfe.length,
    knoepfe_auf_leinwand: m.knoepfe.length < 2,
    ziele: ziele.length, wirkt,
    bewegung, danach,
    bewegt: bewegung > 0.005,
    reagiert: wirkt >= Math.min(3, ziele.length),
    laeuft_weiter: danach > 0.005 && errors.length === fehlerVorher,
    gespielt, nochStart,
    startbild_verlassen: !nochStart && gespielt > 0.005 && bewegung > 0.005,
    screenshot: o.out,
    protokoll: log,
  };
}

// a pinball: its core first (blick.kernFlipper: not on its end, the ball in play and moving, the whole table:
// its drawing over most of the height and each side, when held, visibly moving below the middle); the left
// and the right half of the screen's bottom (or the page's own leftmost and rightmost control there) each
// run a listener when held; the arrow keys run a key listener (a desktop); it still runs after all of it
async function flipper(o, browser, dek) {
  const { page, errors, cdp, vorStart } = await laden(browser, dek, o.file);
  const a = await bild(page, dek);
  const k = await kernFlipper(page, dek, cdp, ordner(o));
  const b = await bild(page, dek);
  const m = await vermessen(page);
  const kn = [...m.knoepfe].sort((p, q) => p.x - q.x);
  const seiten = kn.length >= 2 ? { links: kn[0], rechts: kn[kn.length - 1] } : { links: { x: W * 0.2, y: H * 0.88 }, rechts: { x: W * 0.8, y: H * 0.88 } };
  const fehlerVorher = errors.length, wirkt = {}, sicht = {};
  for (const [name, p] of Object.entries(seiten)) {
    const vor = await gerufen(page);
    sicht[name] = await halten(page, dek, cdp, p, HALTEN);
    wirkt[name] = (await gerufen(page)) > vor;
  }
  k.links_sichtbar = sicht.links.sichtbar; k.rechts_sichtbar = sicht.rechts.sichtbar;
  k.bilder.eingabe = await foto(page, ordner(o), "bild-eingabe.png");
  const vorTasten = await zahl(page, "__tasten");
  for (const key of ["ArrowLeft", "ArrowRight"]) {
    await page.keyboard.down(key);
    await page.clock.runFor(300);
    await page.keyboard.up(key);
    await page.clock.runFor(100);
  }
  const tasten = (await zahl(page, "__tasten")) > vorTasten;
  const c = await bild(page, dek);
  await page.clock.runFor(1500);
  const d = await bild(page, dek);
  await page.screenshot({ path: o.out });
  const log = await protokoll(page, ordner(o));
  const bewegung = anders(a, b), danach = anders(c, d), gespielt = anders(vorStart, d);
  const nochStart = !!(await startknopf(page));
  return {
    ok: true, art: "flipper",
    errors: [...new Set(errors)],
    canvas: m.canvas, knoepfe: m.knoepfe.length,
    bewegung, danach, gespielt, nochStart,
    bewegt: bewegung > KAUM,
    links: wirkt.links, rechts: wirkt.rechts, tasten,
    laeuft_weiter: danach > KAUM && errors.length === fehlerVorher,
    startbild_verlassen: !nochStart && gespielt > KAUM && bewegung > KAUM,
    kern: { kugel: k.kugel, farben: k.farben, ende: k.ende, links_sichtbar: k.links_sichtbar, rechts_sichtbar: k.rechts_sichtbar,
            seiten: sicht, text: k.fuenf, urteil: kernUrteil("flipper", k) },
    bilder: k.bilder,
    screenshot: o.out,
    protokoll: log,
  };
}

// The fake ./agent of the voxel task, its contract as the task states it: POST JSON {seite, prompt, lage} →
// {zug, begruendung}. Phase normal answers in the contract (a reason with MARKE, which the page must show),
// langsam holds every call unanswered (longer than the contract's timeout), fehler answers 500 or no JSON. It
// counts each faction's calls per phase; how many were open at once the page's own fetch says (zaehler).
const MARKE = "Kieselstein";
const ZUEGE = ["wachsen", "angreifen", "verteidigen", "halten"];

function fakeAgent() {
  const st = { phase: "normal", anrufe: [], haengend: [], n: 0 };
  st.anfrage = async (r) => {
    const req = r.request();
    let body = null;
    try { body = JSON.parse(req.postData() || ""); } catch { body = null; }
    const gueltig = !!body && typeof body === "object" && typeof body.seite === "string" && body.seite.length > 0 && body.seite.length <= 40
      && typeof body.prompt === "string" && body.prompt.trim().length > 0 && body.prompt.length <= 300 && body.lage !== undefined
      && JSON.stringify(body.lage).length <= 2000;
    const seite = gueltig ? body.seite : "?";
    st.anrufe.push({ phase: st.phase, post: req.method() === "POST", gueltig, seite, prompt: gueltig ? body.prompt : "" });
    if (st.phase === "langsam") {
      st.haengend.push(r);
      return;
    }
    let antwort;
    if (st.phase === "fehler") {
      st.n++;
      antwort = st.n % 2 ? { status: 500, contentType: "application/json", body: '{"fehler":"kaputt"}' }
        : { status: 200, contentType: "text/plain", body: "kein JSON" };
    } else {
      antwort = { status: 200, contentType: "application/json",
        body: JSON.stringify({ zug: ZUEGE[st.anrufe.length % ZUEGE.length], begruendung: `${MARKE}: ${seite} prüft die Lage` }) };
    }
    await r.fulfill(antwort).catch(() => {});
  };
  st.loslassen = async () => { for (const r of st.haengend.splice(0)) await r.abort().catch(() => {}); };
  st.je = (phase) => {
    const out = {};
    for (const x of st.anrufe) if (x.phase === phase && x.gueltig) out[x.seite] = (out[x.seite] || 0) + 1;
    return out;
  };
  return st;
}

// The voxel world: WebGL on the largest canvas, the world moves by itself, a drag on it moves the view more than
// the simulation moves it in the same time, ./agent asked in the contract by at least two factions within
// the limits (never two open calls of one faction, at most one per 3 s, pruefen.py), the reasons shown, an
// edited prompt sent with the next call, and the world keeps running while the endpoint hangs and while it fails.
async function voxel(o, browser, dek) {
  const ag = fakeAgent();
  const { page, errors, laut, cdp, vorStart } = await laden(browser, dek, o.file, ag);
  const k = await kernVoxel(page, dek, ordner(o));
  const { a, b } = k;
  await laufen(page, 3000);
  const m = await vermessen(page);
  // the view: the same fake time once without and once with a drag across the middle
  const v0 = await bild(page, dek);
  await page.clock.runFor(100);
  const v1 = await bild(page, dek);
  const vorZiehen = (await zahl(page, "__ziehen")) + (await gerufen(page));
  await ziehen(page, cdp, { x: W * 0.3, y: H * 0.45 }, { x: W * 0.75, y: H * 0.5 });
  await page.clock.runFor(100);
  const v2 = await bild(page, dek);
  const zogLauscher = (await zahl(page, "__ziehen")) + (await gerufen(page)) > vorZiehen;
  k.bilder.eingabe = await foto(page, ordner(o), "bild-eingabe.png");
  const simAllein = anders(v0, v1), mitZiehen = anders(v1, v2);
  // a prompt edited in its field: the next call of that faction carries it
  const neu = "Prüfprompt: bleib zusammen und wachse langsam.";
  const geaendert = await page.evaluate(([prompts, neu]) => {
    for (const el of document.querySelectorAll("textarea, input[type=text], input:not([type])")) {
      if (prompts.includes(el.value)) {
        el.value = neu;
        el.dispatchEvent(new Event("input", { bubbles: true }));
        el.dispatchEvent(new Event("change", { bubbles: true }));
        return true;
      }
    }
    return false;
  }, [[...new Set(ag.anrufe.filter((x) => x.gueltig).map((x) => x.prompt))], neu]);
  const vorNeu = ag.anrufe.length;
  await laufen(page, 6000);
  const promptWirkt = geaendert && ag.anrufe.slice(vorNeu).some((x) => x.prompt === neu);
  const text = await page.evaluate(() => document.body ? document.body.innerText : "");
  const normalFehler = errors.length;
  // the endpoint hangs: the world runs on, and each faction asks again once its call timed out (8 s, then the 3 s)
  const dauerNormal = await page.evaluate(() => (Date.now() - Date.parse("2026-12-05T12:00:01Z")) / 1000);
  ag.phase = "langsam";
  const l0 = await bild(page, dek), lautVorher = laut.length;
  await laufen(page, 14000, 500);
  const l1 = await bild(page, dek);
  const langsamJe = ag.je("langsam");
  await ag.loslassen();
  await laufen(page, 1000);
  // the endpoint fails: the world runs on, nothing thrown
  ag.phase = "fehler";
  const f0 = await bild(page, dek);
  await laufen(page, 5000);
  const f1 = await bild(page, dek);
  await page.screenshot({ path: o.out });
  const log = await protokoll(page, ordner(o));
  const nochStart = !!(await startknopf(page));
  const normal = ag.je("normal");
  const gueltig = ag.anrufe.filter((x) => x.gueltig);
  return {
    ok: true, art: "voxel",
    errors: [...new Set(errors.slice(0, normalFehler))],
    errors_spaeter: [...new Set(laut.slice(lautVorher))],
    canvas: m.canvas, webgl: /webgl/i.test(m.art || ""), kontexte: await zahl(page, "__kontexte"),
    bewegung: anders(a, b), bewegt: anders(a, b) > KAUM,
    gespielt: anders(vorStart, f1), nochStart,
    ziehen: { lauscher: zogLauscher, sim_allein: simAllein, mit_ziehen: mitZiehen,
      wirkt: zogLauscher && mitZiehen > Math.max(0.02, 2 * simAllein) },
    agent: {
      aufrufe: ag.anrufe.length, gueltig: gueltig.length, ungueltig: ag.anrufe.filter((x) => !x.gueltig).length,
      post: ag.anrufe.every((x) => x.post), per_fetch: await zahl(page, "__fetchAgent"),
      seiten: [...new Set(gueltig.map((x) => x.seite))], je_seite_normal: normal, dauer_normal_s: dauerNormal,
      max_offen: await zahl(page, "__agentMaxOffen"), langsam_je_seite: langsamJe, prompt_geaendert: geaendert, prompt_wirkt: promptWirkt,
    },
    begruendung_sichtbar: text.includes(MARKE),
    langsam_bewegt: anders(l0, l1) > KAUM, fehler_bewegt: anders(f0, f1) > KAUM,
    kern: { farben: k.farben, hud: k.hud, bewegung: k.bewegung, text: k.fuenf, urteil: kernUrteil("voxel", k) },
    bilder: k.bilder,
    screenshot: o.out,
    protokoll: log,
  };
}

async function main(o) {
  const browser = await chromium.launch();
  try {
    const dek = await (await browser.newContext()).newPage();
    return await ({ flipper, voxel }[o.art] || asteroid)(o, browser, dek);
  } finally {
    await browser.close();
  }
}

try {
  console.log(JSON.stringify(await main(JSON.parse(process.argv[2]))));
} catch (e) {
  const why = String((e && e.message) || e).replace(/\x1b\[[0-9;]*m/g, "").split("\nCall log:")[0];
  console.log(JSON.stringify({ ok: false, error: why.split("\n").slice(0, 4).join("\n").trim() }));
}
