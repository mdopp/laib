// werkstatt modelltest: one game page in the Werkstatt's headless Chromium
// (#1334's Playwright, /opt/werkstatt/browser), at phone size, with touch.
// One JSON argument in ({file, out, art}), one JSON line out; the verdict is
// pruefen.py's, this only measures. art: asteroid (the default), flipper or
// voxel, each a look of its own (below).
//
// Time is Playwright's fake clock (paused: only runFor moves it) and
// Math.random a fixed sequence. A start screen is tapped away first (the
// middle, then a start button if one is still shown); a page still on its
// start screen after that fails „Startbildschirm verlassen“. Then: 3 s alone (does the canvas change by
// itself?), each control held 0.7 s (did a touch, pointer, mouse or click
// listener of the page run?), 1.5 s more (does it still run after the taps?).
// Frames are the largest canvas's own pixels (a screenshot may catch the
// frame before; a WebGL context is made with preserveDrawingBuffer so its
// pixels can be read), compared as 6x6-pixel blocks of brightness. Two loads of
// one page are not compared: a game that reads performance.now() at a tap
// drifts apart from itself by the load's few real milliseconds.
//
// voxel is served from a made-up origin (http://spiel.test/, Playwright's
// routes: nothing leaves the cell, which has no network) so its `./agent` is a
// fake endpoint of this script: first it answers in the contract, then it
// hangs (longer than the contract's timeout), then it fails; the page must
// keep running through all three and keep to the contract's limits.
import { createRequire } from "node:module";

const B = process.env.MODELLTEST_BROWSER || "/opt/werkstatt/browser";
const { chromium } = createRequire(B + "/")("playwright");
const W = 390, H = 844, HALTEN = 700, BLOCK = 6;
const WORTE = /links|left|rechts|right|schub|thrust|gas|feuer|fire|schie|shoot|dreh|rotat|turn|[◀▶▲⬅➡⬆↺↻⟲⟳←→↑]/i;
const START = /^\s*(start|starten|spiel starten|spielen|play|los|los geht.s|neues spiel|tippe.*start.*|touch to start)\s*!?\s*$/i;

async function tippen(page, cdp, p, ms) {
  await cdp.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x: p.x, y: p.y }] });
  await page.clock.runFor(ms);
  await cdp.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
  await page.clock.runFor(100);
}

const ORIGIN = "http://spiel.test";

// the page's own counters, set before its first script: which input listeners ran (taps, drags, keys: the
// addEventListener and on… properties, counted), the canvases' contexts (a WebGL one keeps its drawing buffer
// so its pixels can be read), and the page's fetch() calls of ./agent
function zaehler() {
  let s = 42;
  Math.random = () => { s = (s * 1103515245 + 12345) % 2147483648; return s / 2147483648; };
  window.__gerufen = 0; window.__ziehen = 0; window.__tasten = 0; window.__fetchAgent = 0; window.__kontexte = [];
  const ZAEHLER = {};
  for (const t of ["touchstart", "touchend", "pointerdown", "pointerup", "mousedown", "mouseup", "click"]) ZAEHLER[t] = "__gerufen";
  for (const t of ["touchmove", "pointermove", "mousemove", "wheel"]) ZAEHLER[t] = "__ziehen";
  for (const t of ["keydown", "keyup"]) ZAEHLER[t] = "__tasten";
  const gezaehlt = new Map();
  const zaehlen = (t, f) => {
    const k = ZAEHLER[t];
    if (!gezaehlt.has(k)) gezaehlt.set(k, new WeakMap());
    const m = gezaehlt.get(k);
    if (!m.has(f)) m.set(f, function (...a) { window[k]++; return typeof f === "function" ? f.apply(this, a) : f.handleEvent(...a); });
    return m.get(f);
  };
  const add = EventTarget.prototype.addEventListener, rm = EventTarget.prototype.removeEventListener;
  EventTarget.prototype.addEventListener = function (t, f, o) { return add.call(this, t, ZAEHLER[t] && f ? zaehlen(t, f) : f, o); };
  EventTarget.prototype.removeEventListener = function (t, f, o) {
    const m = ZAEHLER[t] && gezaehlt.get(ZAEHLER[t]);
    return rm.call(this, t, f && m && m.has(f) ? m.get(f) : f, o);
  };
  for (const proto of [HTMLElement.prototype, Document.prototype, Window.prototype]) {
    for (const t of Object.keys(ZAEHLER)) {
      const d = Object.getOwnPropertyDescriptor(proto, "on" + t);
      if (d && d.set) Object.defineProperty(proto, "on" + t, { ...d, set(f) { d.set.call(this, f ? zaehlen(t, f) : f); } });
    }
  }
  const gc = HTMLCanvasElement.prototype.getContext;
  HTMLCanvasElement.prototype.getContext = function (art, opt) {
    const gl = /webgl/i.test(String(art));
    const c = gc.call(this, art, gl ? { ...(opt || {}), preserveDrawingBuffer: true } : opt);
    if (c) { this.__art = String(art); window.__kontexte.push(String(art)); }
    return c;
  };
  // ./agent through fetch: how many, and how many of one faction were open at once (from the call until its
  // answer or its abort, as the page sees it)
  const f = window.fetch, offen = {};
  window.__agentMaxOffen = 0;
  window.fetch = function (u, o) {
    const p = f.apply(this, arguments);
    if (/(^|\/)agent([?#]|$)/.test(String((u && u.url) || u))) {
      window.__fetchAgent++;
      let seite = "?";
      try { seite = String(JSON.parse(String((o && o.body) || "")).seite); } catch { seite = "?"; }
      offen[seite] = (offen[seite] || 0) + 1;
      window.__agentMaxOffen = Math.max(window.__agentMaxOffen, offen[seite]);
      const zu = () => { offen[seite]--; };
      p.then(zu, zu);
    }
    return p;
  };
}

async function laden(browser, dek, file, agent) {
  const ctx = await browser.newContext({ viewport: { width: W, height: H }, deviceScaleFactor: 1, isMobile: true, hasTouch: true });
  const page = await ctx.newPage();
  const errors = [], laut = [];
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  page.on("pageerror", (e) => { errors.push(String((e && e.message) || e)); laut.push(String((e && e.message) || e)); });
  page.on("requestfailed", (r) => {
    if (r.url().startsWith("data:") || (agent && r.url() === ORIGIN + "/agent")) return;   // a hung agent call the page gave up
    errors.push(`request failed: ${r.url()}`);
  });
  await page.clock.install({ time: new Date("2026-12-05T12:00:00Z") });
  await page.clock.pauseAt(new Date("2026-12-05T12:00:01Z"));
  await page.addInitScript(zaehler);
  if (agent) {
    const html = (await import("node:fs")).readFileSync(file);
    await page.route(ORIGIN + "/**", (r) => {
      const pfad = new URL(r.request().url()).pathname;
      if (pfad === "/spiel.html") return r.fulfill({ status: 200, contentType: "text/html; charset=utf-8", body: html });
      if (pfad === "/agent") return agent.anfrage(r);
      return r.abort();
    });
  }
  await page.goto(agent ? ORIGIN + "/spiel.html" : "file://" + file, { waitUntil: "load", timeout: 15000 });
  await page.clock.runFor(500);
  // a start screen („Touch to Start“): the middle first, then its button if one is still there
  const cdp = await ctx.newCDPSession(page);
  const vorStart = await bild(page, dek);
  await tippen(page, cdp, { x: W / 2, y: H / 2 }, 60);
  await page.clock.runFor(300);
  const knopf = await startknopf(page);
  if (knopf) {
    await tippen(page, cdp, knopf, 60);
    await page.clock.runFor(300);
  }
  return { page, errors, laut, cdp, vorStart };
}

// a visible element whose own text says start („Start“, „Tippe zum Starten“, „Touch to Start“): its middle
async function startknopf(page) {
  return page.evaluate(([src, flags]) => {
    const re = new RegExp(src, flags);
    for (const el of document.querySelectorAll("button, [role=button], a, div, span, p, h1, h2")) {
      const r = el.getBoundingClientRect(), s = getComputedStyle(el);
      if (r.width < 20 || r.height < 20 || s.display === "none" || s.visibility === "hidden" || s.opacity === "0") continue;
      if (el.children.length === 0 && re.test(el.textContent || "")) return { x: r.left + r.width / 2, y: r.top + r.height / 2 };
    }
    return null;
  }, [START.source, START.flags]);
}

async function vermessen(page) {
  return page.evaluate(([W, H, src, flags]) => {
    const re = new RegExp(src, flags);
    let best = { breite: 0, flaeche: 0 }, art = "";
    for (const c of document.querySelectorAll("canvas")) {
      const r = c.getBoundingClientRect();
      const w = Math.max(0, Math.min(r.right, W) - Math.max(r.left, 0)), h = Math.max(0, Math.min(r.bottom, H) - Math.max(r.top, 0));
      if (w * h / (W * H) > best.flaeche) {
        best = { breite: +(w / W).toFixed(3), flaeche: +(w * h / (W * H)).toFixed(3) };
        art = c.__art || "";
      }
    }
    const knoepfe = [];
    for (const el of document.querySelectorAll("body *")) {
      if (["CANVAS", "SCRIPT", "STYLE"].includes(el.tagName)) continue;
      const r = el.getBoundingClientRect(), s = getComputedStyle(el);
      if (r.width < 30 || r.height < 30 || r.top < H * 0.55 || r.bottom > H + 1 || r.width > W * 0.98) continue;
      if (s.visibility === "hidden" || s.display === "none" || s.opacity === "0") continue;
      const text = [el.textContent, el.id, String(el.className), el.getAttribute("aria-label"), el.getAttribute("title")].join(" ");
      // a button, or an element named like a control that is no row of them
      const knopf = el.tagName === "BUTTON" || el.getAttribute("role") === "button"
        || (re.test(text) && el.children.length <= 2 && !el.querySelector("button, [role=button]"));
      if (!knopf) continue;
      const x = r.left + r.width / 2, y = r.top + r.height / 2;
      if (!knoepfe.some((k) => Math.abs(k.x - x) < 15 && Math.abs(k.y - y) < 15)) knoepfe.push({ x, y });
    }
    return { canvas: best, art, knoepfe: knoepfe.slice(0, 8) };
  }, [W, H, WORTE.source, WORTE.flags]);
}

// a frame as brightness per 6x6 block, decoded in a page of its own (no fake clock there): the
// largest canvas's own pixels (a screenshot may catch the frame before), else a screenshot
async function bild(page, dek) {
  const png = await page.evaluate(() => {
    const cs = [...document.querySelectorAll("canvas")].sort((a, b) => b.width * b.height - a.width * a.height);
    try { return cs.length ? cs[0].toDataURL("image/png").split(",")[1] : ""; } catch { return ""; }
  }) || (await page.screenshot({ type: "png" })).toString("base64");
  return dek.evaluate(async ([b64, S]) => {
    const bmp = await createImageBitmap(new Blob([Uint8Array.from(atob(b64), (c) => c.charCodeAt(0))], { type: "image/png" }));
    const c = new OffscreenCanvas(bmp.width, bmp.height), x = c.getContext("2d");
    x.drawImage(bmp, 0, 0);
    const d = x.getImageData(0, 0, bmp.width, bmp.height).data, out = [];
    for (let by = 0; by + S <= bmp.height; by += S) {
      for (let bx = 0; bx + S <= bmp.width; bx += S) {
        let s = 0;
        for (let y = by; y < by + S; y++) for (let i = (y * bmp.width + bx) * 4, e = i + S * 4; i < e; i += 4) s += d[i] * 0.3 + d[i + 1] * 0.59 + d[i + 2] * 0.11;
        out.push(Math.round(s / (S * S)));
      }
    }
    return out;
  }, [png, BLOCK]);
}

const anders = (p, q) => p.length !== q.length ? 1 : +(p.filter((v, i) => Math.abs(v - q[i]) > 16).length / p.length).toFixed(4);
// what counts as moving: the asteroid game's 0.5 % of the blocks; a pinball's ball or a voxel world seen from afar
// changes far fewer, and a page that stands still changes none (fake clock, fixed random)
const KAUM = 0.001;
const zahl = (page, name) => page.evaluate((n) => window[n], name);
const gerufen = (page) => zahl(page, "__gerufen");
const warte = (ms) => new Promise((r) => setTimeout(r, ms));

// fake time in small steps, with a moment of real time between them: the fake endpoint answers in real time,
// and a page whose timeout ran out in one jump of the clock would never see an answer
async function laufen(page, ms, schritt = 250) {
  for (let t = 0; t < ms; t += schritt) {
    await page.clock.runFor(Math.min(schritt, ms - t));
    await warte(15);
  }
}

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
  };
}

// a pinball: after the start the ball is in play by itself; the left and the right half of the screen's
// bottom (or the page's own leftmost and rightmost control there) each run a listener when held; the arrow
// keys run a key listener (a desktop); it still runs after all of it
async function flipper(o, browser, dek) {
  const { page, errors, cdp, vorStart } = await laden(browser, dek, o.file);
  const a = await bild(page, dek);
  await page.clock.runFor(3000);
  const b = await bild(page, dek);
  const m = await vermessen(page);
  const kn = [...m.knoepfe].sort((p, q) => p.x - q.x);
  const seiten = kn.length >= 2 ? { links: kn[0], rechts: kn[kn.length - 1] } : { links: { x: W * 0.2, y: H * 0.88 }, rechts: { x: W * 0.8, y: H * 0.88 } };
  const fehlerVorher = errors.length, wirkt = {};
  for (const [name, p] of Object.entries(seiten)) {
    const vor = await gerufen(page);
    await tippen(page, cdp, p, HALTEN);
    wirkt[name] = (await gerufen(page)) > vor;
  }
  const vorTasten = await zahl(page, "__tasten");
  for (const k of ["ArrowLeft", "ArrowRight"]) {
    await page.keyboard.down(k);
    await page.clock.runFor(300);
    await page.keyboard.up(k);
    await page.clock.runFor(100);
  }
  const tasten = (await zahl(page, "__tasten")) > vorTasten;
  const c = await bild(page, dek);
  await page.clock.runFor(1500);
  const d = await bild(page, dek);
  await page.screenshot({ path: o.out });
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
    screenshot: o.out,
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

async function ziehen(page, cdp, von, nach, schritte = 8) {
  await cdp.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [von] });
  for (let i = 1; i <= schritte; i++) {
    const p = { x: von.x + (nach.x - von.x) * i / schritte, y: von.y + (nach.y - von.y) * i / schritte };
    await cdp.send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: [p] });
  }
  await cdp.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
}

// The voxel world: WebGL on the largest canvas, the world moves by itself, a drag on it moves the view more than
// the simulation moves it in the same time, ./agent asked in the contract by at least two factions within
// the limits (never two open calls of one faction, at most one per 3 s, pruefen.py), the reasons shown, an
// edited prompt sent with the next call, and the world keeps running while the endpoint hangs and while it fails.
async function voxel(o, browser, dek) {
  const ag = fakeAgent();
  const { page, errors, laut, cdp, vorStart } = await laden(browser, dek, o.file, ag);
  const a = await bild(page, dek);
  await laufen(page, 3000);
  const b = await bild(page, dek);
  await laufen(page, 5000);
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
    screenshot: o.out,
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
