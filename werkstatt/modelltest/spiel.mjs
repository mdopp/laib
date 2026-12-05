// werkstatt modelltest: one game page in the Werkstatt's headless Chromium
// (#1334's Playwright, /opt/werkstatt/browser), at phone size, with touch.
// One JSON argument in ({file, out}), one JSON line out; the verdict is
// pruefen.py's, this only measures.
//
// Time is Playwright's fake clock (paused: only runFor moves it) and
// Math.random a fixed sequence. A start screen is tapped away first (the
// middle, then a start button if one is still shown); a page still on its
// start screen after that fails „Startbildschirm verlassen“. Then: 3 s alone (does the canvas change by
// itself?), each control held 0.7 s (did a touch, pointer, mouse or click
// listener of the page run?), 1.5 s more (does it still run after the taps?).
// Frames are the largest canvas's own pixels (a screenshot may catch the
// frame before), compared as 6x6-pixel blocks of brightness. Two loads of
// one page are not compared: a game that reads performance.now() at a tap
// drifts apart from itself by the load's few real milliseconds.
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

async function laden(browser, dek, file) {
  const ctx = await browser.newContext({ viewport: { width: W, height: H }, deviceScaleFactor: 1, isMobile: true, hasTouch: true });
  const page = await ctx.newPage();
  const errors = [];
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  page.on("pageerror", (e) => errors.push(String((e && e.message) || e)));
  page.on("requestfailed", (r) => { if (!r.url().startsWith("data:")) errors.push(`request failed: ${r.url()}`); });
  await page.clock.install({ time: new Date("2026-12-05T12:00:00Z") });
  await page.clock.pauseAt(new Date("2026-12-05T12:00:01Z"));
  await page.addInitScript(() => {
    let s = 42;
    Math.random = () => { s = (s * 1103515245 + 12345) % 2147483648; return s / 2147483648; };
    // which of the page's input listeners ran: addEventListener and on… properties, counted
    window.__gerufen = 0;
    const ARTEN = ["touchstart", "touchend", "pointerdown", "pointerup", "mousedown", "mouseup", "click"];
    const gezaehlt = new WeakMap();
    const zaehlen = (f) => {
      if (!gezaehlt.has(f)) gezaehlt.set(f, function (...a) { window.__gerufen++; return typeof f === "function" ? f.apply(this, a) : f.handleEvent(...a); });
      return gezaehlt.get(f);
    };
    const add = EventTarget.prototype.addEventListener, rm = EventTarget.prototype.removeEventListener;
    EventTarget.prototype.addEventListener = function (t, f, o) { return add.call(this, t, ARTEN.includes(t) && f ? zaehlen(f) : f, o); };
    EventTarget.prototype.removeEventListener = function (t, f, o) { return rm.call(this, t, f && gezaehlt.has(f) ? gezaehlt.get(f) : f, o); };
    for (const proto of [HTMLElement.prototype, Document.prototype, Window.prototype]) {
      for (const t of ARTEN) {
        const d = Object.getOwnPropertyDescriptor(proto, "on" + t);
        if (d && d.set) Object.defineProperty(proto, "on" + t, { ...d, set(f) { d.set.call(this, f ? zaehlen(f) : f); } });
      }
    }
  });
  await page.goto("file://" + file, { waitUntil: "load", timeout: 15000 });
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
  return { page, errors, cdp, vorStart };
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
    let best = { breite: 0, flaeche: 0 };
    for (const c of document.querySelectorAll("canvas")) {
      const r = c.getBoundingClientRect();
      const w = Math.max(0, Math.min(r.right, W) - Math.max(r.left, 0)), h = Math.max(0, Math.min(r.bottom, H) - Math.max(r.top, 0));
      if (w * h / (W * H) > best.flaeche) best = { breite: +(w / W).toFixed(3), flaeche: +(w * h / (W * H)).toFixed(3) };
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
    return { canvas: best, knoepfe: knoepfe.slice(0, 8) };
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
const gerufen = (page) => page.evaluate(() => window.__gerufen);

async function main(o) {
  const browser = await chromium.launch();
  try {
    const dek = await (await browser.newContext()).newPage();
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
