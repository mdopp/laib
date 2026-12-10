// werkstatt modelltest: what a person sees of one game page, in the Werkstatt's headless Chromium (#1334's
// Playwright, /opt/werkstatt/browser) at phone size, with touch. The public half of the game check: the
// card's folder holds a copy (.pruefung/blick.mjs) and `python3 pruefe.py` runs it on spiel.html; the scoring
// (spiel.mjs) imports the same functions and adds what stays hidden.
//
// Run alone: node blick.mjs '{"file": "/abs/spiel.html", "art": "asteroid|flipper|voxel", "ordner": "/abs/dir"}'
// → one JSON line: the core checks (kern) of the game, a few more, and three screenshots in ordner
// (bild-start.png, bild-5s.png, bild-eingabe.png: right after the start, 5 s later, after a tap or a drag).
//
// Time is Playwright's fake clock (paused: only runFor moves it) and Math.random a fixed sequence. A start
// screen is tapped away first (the middle, then a start button if one is still shown). Frames are the
// largest canvas's own pixels (a WebGL context is made with preserveDrawingBuffer so they can be read),
// compared as 6x6-pixel blocks of brightness.
//
// The core of each game (the owner, 2026-12-10: a game that does not do its one thing is broken, whatever
// else it does):
// - flipper: it does not open on its end („Spiel vorbei“, „Game over“: the page's text and the text it draws
//   on its canvas), a ball gets into play on a tap and moves (a changing spot that wanders, not a light that
//   pulses in place), the whole table is in sight (its drawing covers most of the screen's height, and
//   holding the left or the right half visibly moves something there, below the middle).
// - voxel: the world is in sight (many coloured cubes, at least two colours: several sides), it runs by
//   itself (the picture changes), and the HUD's numbers change (the page's text or the text it draws).
// - asteroid: it leaves its start screen and moves by itself.
//
// What the game tells (the owner, 2026-12-10: „das fertige Programm soll sagen, was es gerade macht“): the task
// asks every game to log its state in one fixed way, `console.debug('[spiel]', JSON.stringify({t, ereignis, …}))`,
// a state line („ereignis": "zustand") at least once a second and one line per notable event. zaehler() keeps
// the page's console with the fake clock's time; erzaehlt() sums it up, protokollUrteil() judges it, and
// protokollText() is the whole log (log.txt), for the card's own check and the scoring alike.
import { createRequire } from "node:module";
import { readFileSync, writeFileSync } from "node:fs";
import { pathToFileURL } from "node:url";

const B = process.env.MODELLTEST_BROWSER || "/opt/werkstatt/browser";
export const { chromium } = createRequire(B + "/")("playwright");
export const W = 390, H = 844, BLOCK = 6, ORIGIN = "http://spiel.test";
// what counts as moving: a pinball's ball or a voxel world seen from afar changes few blocks, a page that stands
// still none (fake clock, fixed random)
export const KAUM = 0.001;
const START = /^\s*(start|starten|spiel starten|spielen|play|los|los geht.s|neues spiel|tippe.*start.*|touch to start)\s*!?\s*$/i;
export const ENDE = /game\s*over|spiel\s*(ist\s*)?(vorbei|aus|zu\s*ende)|keine\s+(kugeln|bälle)\s+mehr/i;

export const warte = (ms) => new Promise((r) => setTimeout(r, ms));

export async function tippen(page, cdp, p, ms) {
  await cdp.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x: p.x, y: p.y }] });
  await page.clock.runFor(ms);
  await cdp.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
  await page.clock.runFor(100);
}

export async function ziehen(page, cdp, von, nach, schritte = 8) {
  await cdp.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [von] });
  for (let i = 1; i <= schritte; i++) {
    const p = { x: von.x + (nach.x - von.x) * i / schritte, y: von.y + (nach.y - von.y) * i / schritte };
    await cdp.send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: [p] });
  }
  await cdp.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
}

// fake time in small steps, with a moment of real time between them: a fake endpoint answers in real time,
// and a page whose timeout ran out in one jump of the clock would never see an answer
export async function laufen(page, ms, schritt = 250) {
  for (let t = 0; t < ms; t += schritt) {
    await page.clock.runFor(Math.min(schritt, ms - t));
    await warte(15);
  }
}

// the page's own counters, set before its first script: which input listeners ran (taps, drags, keys: the
// addEventListener and on… properties, counted), the canvases' contexts (a WebGL one keeps its drawing buffer
// so its pixels can be read), the text it draws on a canvas (with the fake clock's time), and its fetch() calls
// of ./agent
export function zaehler() {
  let s = 42;
  Math.random = () => { s = (s * 1103515245 + 12345) % 2147483648; return s / 2147483648; };
  window.__gerufen = 0; window.__ziehen = 0; window.__tasten = 0; window.__fetchAgent = 0; window.__kontexte = []; window.__gemalt = [];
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
  // text drawn on a canvas: the latest 300 strings, each with when (Date.now: the fake clock)
  for (const name of ["fillText", "strokeText"]) {
    const orig = CanvasRenderingContext2D.prototype[name];
    CanvasRenderingContext2D.prototype[name] = function (t, ...rest) {
      const g = window.__gemalt;
      g.push({ t: Date.now(), s: String(t).slice(0, 80) });
      if (g.length > 300) g.splice(0, g.length - 300);
      return orig.call(this, t, ...rest);
    };
  }
  // the console with the fake clock's time: every line kept for log.txt (the first 300, then the latest 2000), the
  // „[spiel]“ lines parsed and counted here (a game may log 60 a second: the counts must not depend on what is kept)
  const k = window.__konsole = { start: Date.now(), n: 0, erste: [], letzte: [], weg: 0, spiel: 0, zustand: 0, ungueltig: 0,
    ungueltig_bsp: [], ereignisse: {}, ersterZustand: null, letzterZustand: null, zustandZeit: null, luecke: 0, warn: 0, error: 0 };
  const text = (x) => { if (typeof x === "string") return x; try { return JSON.stringify(x); } catch { return String(x); } };
  for (const typ of ["debug", "log", "info", "warn", "error"]) {
    const orig = console[typ];
    console[typ] = function (...a) {
      try {
        const t = Date.now(), zeile = a.map(text).join(" ").slice(0, 800);
        k.n++;
        if (typ === "warn" || typ === "error") k[typ]++;
        if (k.erste.length < 300) k.erste.push({ t, typ, s: zeile });
        else { k.letzte.push({ t, typ, s: zeile }); if (k.letzte.length > 2400) { k.letzte.splice(0, 400); k.weg += 400; } }
        const m = /^\s*\[spiel\]\s*/.exec(zeile);
        if (m) {
          k.spiel++;
          let o = null;
          try { o = JSON.parse(zeile.slice(m[0].length)); } catch { o = null; }
          if (!o || typeof o !== "object" || Array.isArray(o) || typeof o.ereignis !== "string") {
            k.ungueltig++;
            if (k.ungueltig_bsp.length < 3) k.ungueltig_bsp.push(zeile.slice(0, 160));
          } else if (o.ereignis === "zustand") {
            k.zustand++;
            const ohneZeit = { ...o }; delete ohneZeit.t;
            const s = JSON.stringify(ohneZeit).slice(0, 400);
            if (k.ersterZustand === null) k.ersterZustand = { t, s }; else k.luecke = Math.max(k.luecke, t - k.zustandZeit);
            k.letzterZustand = { t, s, felder: Object.keys(ohneZeit).length - 1 };
            k.zustandZeit = t;
          } else {
            const e = o.ereignis.slice(0, 40);
            k.ereignisse[e] = (k.ereignisse[e] || 0) + 1;
          }
        }
      } catch { /* the count never breaks the page */ }
      return orig.apply(this, a);
    };
  }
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

export async function laden(browser, dek, file, agent) {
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
    const html = readFileSync(file);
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
export async function startknopf(page) {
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

// what a person reads now: the page's visible text (not a hidden or transparent element's, not a field's) and
// the text the page drew on a canvas in the last ms milliseconds
export async function lesen(page, ms = 600) {
  return page.evaluate((ms) => {
    const teile = [];
    const gang = document.createTreeWalker(document.body || document.documentElement, NodeFilter.SHOW_TEXT);
    for (let n = gang.nextNode(); n; n = gang.nextNode()) {
      const el = n.parentElement, t = n.textContent.trim();
      if (!t || !el || ["SCRIPT", "STYLE", "TEXTAREA", "NOSCRIPT"].includes(el.tagName)) continue;
      if (el.checkVisibility && !el.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true })) continue;
      const r = el.getBoundingClientRect();
      if (r.width < 1 || r.height < 1 || r.bottom < 0 || r.top > innerHeight || r.right < 0 || r.left > innerWidth) continue;
      teile.push(t);
    }
    const seit = Date.now() - ms;
    const gemalt = [...new Set(window.__gemalt.filter((g) => g.t >= seit).map((g) => g.s))];
    return { seite: teile.join(" ").replace(/\s+/g, " ").slice(0, 4000), gemalt: gemalt.join(" | ").slice(0, 2000) };
  }, ms);
}

export const zahlen = (l) => (`${l.seite} ${l.gemalt}`.match(/\d+(?:[.,]\d+)?/g) || []);

export async function vermessen(page) {
  const WORTE = /links|left|rechts|right|schub|thrust|gas|feuer|fire|schie|shoot|dreh|rotat|turn|[◀▶▲⬅➡⬆↺↻⟲⟳←→↑]/i;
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

// the largest canvas's own pixels as a PNG (a WebGL one first when webgl), else a screenshot; base64
async function png(page, webgl = false) {
  return await page.evaluate((webgl) => {
    const cs = [...document.querySelectorAll("canvas")].sort((a, b) =>
      (webgl ? (/webgl/i.test(b.__art || "") - /webgl/i.test(a.__art || "")) * 1e9 : 0) + b.width * b.height - a.width * a.height);
    try { return cs.length ? cs[0].toDataURL("image/png").split(",")[1] : ""; } catch { return ""; }
  }, webgl) || (await page.screenshot({ type: "png" })).toString("base64");
}

// a frame as brightness per 6x6 block, decoded in a page of its own (no fake clock there); with its width in blocks
export async function bild(page, dek) {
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
    return { b: out, breite: Math.floor(bmp.width / S), skala: bmp.width / 390 };
  }, [await png(page), BLOCK]).then((r) => Object.assign(r.b, { breite: r.breite, skala: r.skala }));
}

export const anders = (p, q) => p.length !== q.length ? 1 : +(p.filter((v, i) => Math.abs(v - q[i]) > 16).length / p.length).toFixed(4);

// the blocks that changed between two frames, and their middle in CSS pixels
export function aenderung(p, q, feld = null) {
  if (p.length !== q.length) return { n: p.length, x: 0, y: 0 };
  let n = 0, sx = 0, sy = 0;
  const br = p.breite || 1, k = BLOCK / (p.skala || 1);
  for (let i = 0; i < p.length; i++) {
    if (Math.abs(p[i] - q[i]) <= 16) continue;
    const x = (i % br + 0.5) * k, y = (Math.floor(i / br) + 0.5) * k;
    if (feld && (x < feld.x0 || x > feld.x1 || y < feld.y0 || y > feld.y1)) continue;
    n++; sx += x; sy += y;
  }
  return n ? { n, x: Math.round(sx / n), y: Math.round(sy / n) } : { n: 0, x: 0, y: 0 };
}

// colours of the canvas (a WebGL one first): the share of coloured pixels (saturated, not dark), how many
// distinct hues they form (peaks of 24 hue bins, each at least 0.2 % of the canvas, 45° apart), and the share
// of rows that hold a drawing (0.5 % of their pixels, three at least, away from the background, the commonest colour)
export async function farben(page, dek, webgl = false) {
  return dek.evaluate(async (b64) => {
    const bmp = await createImageBitmap(new Blob([Uint8Array.from(atob(b64), (c) => c.charCodeAt(0))], { type: "image/png" }));
    const c = new OffscreenCanvas(bmp.width, bmp.height), x = c.getContext("2d");
    x.drawImage(bmp, 0, 0);
    const w = bmp.width, h = bmp.height, d = x.getImageData(0, 0, w, h).data, n = w * h;
    const haeufig = new Map(), bins = new Array(24).fill(0);
    let bunt = 0;
    for (let i = 0; i < d.length; i += 4) {
      const r = d[i], g = d[i + 1], b = d[i + 2], k = (r >> 4) << 8 | (g >> 4) << 4 | b >> 4;
      haeufig.set(k, (haeufig.get(k) || 0) + 1);
      const mx = Math.max(r, g, b), mn = Math.min(r, g, b);
      if (mx < 64 || (mx - mn) / mx < 0.35) continue;
      bunt++;
      let hue = mx === r ? (g - b) / (mx - mn) : mx === g ? 2 + (b - r) / (mx - mn) : 4 + (r - g) / (mx - mn);
      hue = ((hue * 60) % 360 + 360) % 360;
      bins[Math.floor(hue / 15) % 24]++;
    }
    let bg = 0, bgN = -1;
    for (const [k, v] of haeufig) if (v > bgN) { bg = k; bgN = v; }
    const br = (bg >> 8) * 16 + 8, bgg = ((bg >> 4) & 15) * 16 + 8, bb = (bg & 15) * 16 + 8;
    let zeilen = 0;
    for (let y = 0; y < h; y++) {
      let m = 0;
      for (let i = y * w * 4, e = i + w * 4; i < e; i += 4) if (Math.abs(d[i] - br) + Math.abs(d[i + 1] - bgg) + Math.abs(d[i + 2] - bb) > 60) m++;
      if (m >= Math.max(3, w * 0.005)) zeilen++;   // a table drawn in thin lines counts (its walls cross each row)
    }
    const spitzen = [];
    for (const i of [...bins.keys()].sort((a, b) => bins[b] - bins[a])) {
      if (bins[i] < n * 0.002) break;
      if (spitzen.every((j) => Math.min(Math.abs(i - j), 24 - Math.abs(i - j)) >= 3)) spitzen.push(i);
    }
    return { bunt: +(bunt / n).toFixed(4), farben: spitzen.length, zeilen: +(zeilen / h).toFixed(3) };
  }, await png(page, webgl));
}

export async function foto(page, ordner, name) {
  if (!ordner) return null;
  const pfad = `${ordner}/${name}`;
  await page.screenshot({ path: pfad });
  return pfad;
}

// --- what the game tells: its console --------------------------------------------------------------------

export async function konsole(page) {
  return page.evaluate(() => ({ ...window.__konsole, ende: Date.now() }));
}

// the „[spiel]“ log summed up: lines, state lines and how far apart (the longest gap between two, and from the last
// to the end), the events counted by name, the first and the last state, warnings and errors
export function erzaehlt(k) {
  const luecke = k.zustandZeit === null ? null : Math.max(k.luecke, k.ende - k.zustandZeit) / 1000;
  return {
    dauer_s: +((k.ende - k.start) / 1000).toFixed(1), zeilen: k.n, spiel: k.spiel, zustand: k.zustand, ungueltig: k.ungueltig,
    ungueltig_beispiele: k.ungueltig_bsp, ereignisse: k.ereignisse,
    erster_zustand_s: k.ersterZustand ? +((k.ersterZustand.t - k.start) / 1000).toFixed(1) : null,
    luecke_s: luecke === null ? null : +luecke.toFixed(2),
    erster: k.ersterZustand ? k.ersterZustand.s : null, letzter: k.letzterZustand ? k.letzterZustand.s : null,
    felder: k.letzterZustand ? k.letzterZustand.felder : 0,
    aendert: !!(k.ersterZustand && k.letzterZustand && k.ersterZustand.s !== k.letzterZustand.s),
    warnungen: k.warn, fehler: k.error,
  };
}

// the log's verdicts, one place for the card's check and the scoring: there, a state at least every 1.5 s (a
// second as the task asks, with the fake clock's steps) from the first 3 s on, the state changes and says two
// things or more, and events are told one by one
export function protokollUrteil(p) {
  return {
    "[spiel]-Zeilen als JSON": p.spiel > 0 && p.ungueltig <= p.spiel * 0.1,
    "ein Zustand mindestens jede Sekunde": p.zustand > 0 && p.erster_zustand_s !== null && p.erster_zustand_s <= 3 && p.luecke_s <= 1.5,
    "der Zustand ändert sich und sagt mehr als eine Zahl": p.aendert && p.felder >= 2,
    "Ereignisse einzeln erzählt": Object.keys(p.ereignisse).length > 0,
  };
}

// the whole log as text, one line each: seconds since the load, the kind, what the page wrote
export function protokollText(k) {
  const zeile = (e) => `${((e.t - k.start) / 1000).toFixed(3).padStart(8)} ${e.typ.padEnd(5)} ${e.s}`;
  return [...k.erste.map(zeile), ...(k.weg ? [`… ${k.weg} Zeilen ausgelassen …`] : []), ...k.letzte.map(zeile)].join("\n") + "\n";
}

export async function protokoll(page, ordner) {
  const k = await konsole(page), p = erzaehlt(k);
  if (ordner) writeFileSync(`${ordner}/log.txt`, protokollText(k));
  return { ...p, urteil: protokollUrteil(p) };
}

// --- the core of each game ----------------------------------------------------------------------------------

// the ball: frames every half second for 3 s, untouched; moving is a change in most of them, wandering is the
// changed spot's middle moving 30 px or more (a light that pulses stays where it is)
async function kugel(page, dek) {
  const fs = [await bild(page, dek)], spots = [];
  for (let i = 0; i < 6; i++) {
    await page.clock.runFor(500);
    fs.push(await bild(page, dek));
    const a = aenderung(fs[i], fs[i + 1]);
    if (a.n >= 2) spots.push(a);
  }
  let weit = 0;
  for (const p of spots) for (const q of spots) weit = Math.max(weit, Math.hypot(p.x - q.x, p.y - q.y));
  return { bewegt: spots.length >= 4, wandert: Math.round(weit), im_spiel: spots.length >= 4 && weit >= 30 };
}

// holding one side: what changes there, below the middle, in the first 150 ms of the hold, against the same
// 150 ms just before it (a ball passing by changes some blocks either way)
export async function halten(page, dek, cdp, p, ms) {
  const feld = p.x < W / 2 ? { x0: 0, x1: W / 2, y0: H * 0.45, y1: H } : { x0: W / 2, x1: W, y0: H * 0.45, y1: H };
  const f0 = await bild(page, dek);
  await page.clock.runFor(150);
  const f1 = await bild(page, dek);
  await cdp.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x: p.x, y: p.y }] });
  await page.clock.runFor(150);
  const f2 = await bild(page, dek);
  await page.clock.runFor(Math.max(0, ms - 150));
  await cdp.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
  await page.clock.runFor(100);
  const vor = aenderung(f0, f1, feld).n, mit = aenderung(f1, f2, feld).n;
  return { vor, mit, sichtbar: mit >= Math.max(8, 2 * vor + 4) };
}

export async function kernFlipper(page, dek, cdp, ordner) {
  const start = await lesen(page, 800);
  const bilder = { start: await foto(page, ordner, "bild-start.png") };
  let k = await kugel(page, dek);
  let nachTipp = false;
  if (!k.im_spiel) {      // the launch may want one more tap
    await tippen(page, cdp, { x: W / 2, y: H * 0.5 }, 60);
    k = await kugel(page, dek);
    nachTipp = true;
  }
  await page.clock.runFor(2000);
  const fuenf = await lesen(page, 5000);
  bilder["5s"] = await foto(page, ordner, "bild-5s.png");
  const fb = await farben(page, dek);
  const ende = [start, fuenf].flatMap((l) => [l.seite, l.gemalt]).join(" ").match(ENDE);
  return { start, fuenf, kugel: { ...k, nach_tipp: nachTipp }, farben: fb, ende: ende ? ende[0] : null, bilder };
}

export async function kernVoxel(page, dek, ordner) {
  const a = await bild(page, dek), start = await lesen(page);
  const bilder = { start: await foto(page, ordner, "bild-start.png") };
  await laufen(page, 5000);
  const b = await bild(page, dek), fuenf = await lesen(page);
  bilder["5s"] = await foto(page, ordner, "bild-5s.png");
  const fb = await farben(page, dek, true);
  // numbers that changed, place by place (a rate shown alone, „0 Ticks/s“ → „63 Ticks/s“, is one: not a HUD that lives)
  const z0 = zahlen(start), z1 = zahlen(fuenf);
  const geaendert = z1.filter((v, i) => v !== z0[i]).length + Math.max(0, z0.length - z1.length);
  return { a, b, start, fuenf, farben: fb, bilder, bewegung: anders(a, b),
           hud: { zahlen: z1.length, geaendert, aendern: geaendert >= 2 } };
}

// the verdicts of the core: the public check's and the scoring's (spiel.mjs hands them to pruefen.py), one place
export function kernUrteil(art, k) {
  if (art === "flipper") {
    return {
      "startet nicht im Spielende": !k.ende,
      "die Kugel kommt ins Spiel und bewegt sich": k.kugel.im_spiel,
      "der ganze Tisch ist zu sehen": k.farben.zeilen >= 0.5 && k.links_sichtbar && k.rechts_sichtbar,
    };
  }
  if (art === "voxel") {
    return {
      "die Welt ist zu sehen (viele Würfel, mehrere Seiten)": k.farben.bunt >= 0.03 && k.farben.farben >= 2,
      "die Simulation läuft von selbst": k.bewegung > KAUM,
      "das HUD zeigt Zahlen, die sich ändern": k.hud.aendern,
    };
  }
  return { "verlässt den Startbildschirm": k.startbild_verlassen, "bewegt sich von selbst": k.bewegt };
}

// --- run alone: the public check ----------------------------------------------------------------------------

function oeffentlicherAgent() {
  const st = { anrufe: [] };
  st.anfrage = async (r) => {
    const req = r.request();
    let body = null;
    try { body = JSON.parse(req.postData() || ""); } catch { body = null; }
    const ok = !!body && typeof body === "object" && typeof body.seite === "string" && typeof body.prompt === "string" && body.lage !== undefined;
    st.anrufe.push({ ok, post: req.method() === "POST", text: (req.postData() || "").slice(0, 160) });
    await r.fulfill({ status: 200, contentType: "application/json",
      body: JSON.stringify({ zug: "wachsen", begruendung: "Öffentliche Prüfung: wachsen." }) }).catch(() => {});
  };
  return st;
}

async function oeffentlich(o, browser, dek) {
  const ag = o.art === "voxel" ? oeffentlicherAgent() : null;
  const { page, errors, cdp, vorStart } = await laden(browser, dek, o.file, ag);
  const m = await vermessen(page);
  const out = { ok: true, art: o.art, canvas: m.canvas };
  let kern;
  if (o.art === "flipper") {
    const k = await kernFlipper(page, dek, cdp, o.ordner);
    const links = await halten(page, dek, cdp, { x: W * 0.2, y: H * 0.88 }, 700);
    const rechts = await halten(page, dek, cdp, { x: W * 0.8, y: H * 0.88 }, 700);
    k.links_sichtbar = links.sichtbar; k.rechts_sichtbar = rechts.sichtbar;
    k.bilder.eingabe = await foto(page, o.ordner, "bild-eingabe.png");
    kern = kernUrteil("flipper", k);
    Object.assign(out, { kugel: k.kugel, farben: k.farben, ende: k.ende, links, rechts, text: k.fuenf, bilder: k.bilder });
  } else if (o.art === "voxel") {
    const k = await kernVoxel(page, dek, o.ordner);
    await ziehen(page, cdp, { x: W * 0.3, y: H * 0.45 }, { x: W * 0.75, y: H * 0.5 });
    await laufen(page, 1000);
    k.bilder.eingabe = await foto(page, o.ordner, "bild-eingabe.png");
    await laufen(page, 3000);
    const text = await lesen(page);
    kern = kernUrteil("voxel", k);
    Object.assign(out, { start: k.start, farben: k.farben, hud: k.hud, bewegung: k.bewegung, text: k.fuenf, bilder: k.bilder,
      agent: { aufrufe: ag.anrufe.length, gueltig: ag.anrufe.filter((x) => x.ok && x.post).length, beispiele: ag.anrufe.slice(0, 4).map((x) => x.text) },
      begruendung_sichtbar: text.seite.includes("Öffentliche Prüfung") });
  } else {
    const a = await bild(page, dek), start = await lesen(page);
    const bilder = { start: await foto(page, o.ordner, "bild-start.png") };
    await page.clock.runFor(5000);
    const b = await bild(page, dek);
    bilder["5s"] = await foto(page, o.ordner, "bild-5s.png");
    const ziele = [0.125, 0.375, 0.625, 0.875].map((f) => ({ x: W * f, y: H * 0.93 }));
    for (const p of ziele) await tippen(page, cdp, p, 300);
    bilder.eingabe = await foto(page, o.ordner, "bild-eingabe.png");
    const nochStart = !!(await startknopf(page)), gespielt = anders(vorStart, b);
    kern = kernUrteil("asteroid", { bewegt: anders(a, b) > 0.005, startbild_verlassen: !nochStart && gespielt > 0.005 && anders(a, b) > 0.005 });
    Object.assign(out, { text: start, bilder });
  }
  out.kern = kern;
  out.protokoll = await protokoll(page, o.ordner);
  out.errors = [...new Set(errors)].slice(0, 8);
  return out;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const o = JSON.parse(process.argv[2]);
  let out;
  const browser = await chromium.launch();
  try {
    const dek = await (await browser.newContext()).newPage();
    out = await oeffentlich(o, browser, dek);
  } catch (e) {
    const why = String((e && e.message) || e).replace(/\x1b\[[0-9;]*m/g, "").split("\nCall log:")[0];
    out = { ok: false, error: why.split("\n").slice(0, 4).join("\n").trim() };
  } finally {
    await browser.close();
  }
  console.log(JSON.stringify(out));
}
