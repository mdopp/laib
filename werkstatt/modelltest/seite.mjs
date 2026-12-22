// werkstatt modelltest: a repaired page as a person sees it (suite skills, the art „seite“), at the two widths of
// the family's phones (laib-app look --phone and --fold). Scoring only: the card's folder does not hold it.
// node seite.mjs '{"file": "/abs/seite.html", "zeigt": "regex", "knopf": "#id", "danach": "regex"}' → one JSON line
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";

const B = process.env.MODELLTEST_BROWSER || "/opt/werkstatt/browser";
const { chromium } = createRequire(B + "/")("playwright");
const a = JSON.parse(process.argv[2]);
const out = { ok: true, blicke: {} };
let browser;
try {
  browser = await chromium.launch({ args: ["--no-sandbox"] });
  for (const [name, width, height] of [["handy", 412, 915], ["aufgeklappt", 884, 1104]]) {
    const ctx = await browser.newContext({ viewport: { width, height }, hasTouch: true, isMobile: true, deviceScaleFactor: 1 });
    const page = await ctx.newPage(), fehler = [];
    page.on("pageerror", (e) => fehler.push(String(e).slice(0, 200)));
    page.on("console", (m) => { if (m.type() === "error" && !/favicon/.test(m.text())) fehler.push(m.text().slice(0, 200)); });
    await page.route("**/*", (r) => r.request().url() === "http://seite.test/"
      ? r.fulfill({ contentType: "text/html; charset=utf-8", body: readFileSync(a.file, "utf8") }) : r.fulfill({ status: 204, body: "" }));
    await page.goto("http://seite.test/", { timeout: 20000 });
    await page.waitForTimeout(500);
    const text = () => page.evaluate(() => document.body.innerText);
    const b = { zeigt: new RegExp(a.zeigt).test(await text()) };
    // isMobile without a viewport meta lays the page out at 980 px: the page is then as small as on a real phone
    Object.assign(b, await page.evaluate((sel) => {
      const k = document.querySelector(sel), r = k && k.getBoundingClientRect(), w = document.documentElement.clientWidth;
      const h = window.innerHeight;
      return { breite: w, passt: document.documentElement.scrollWidth <= w + 1,
        knopf: !!r && r.width > 0 && r.height > 0 && r.left >= 0 && r.right <= w + 1 && r.top >= 0 && r.bottom <= h + 1 };
    }, a.knopf));
    b.passt = b.passt && b.breite <= width + 1;
    try { await page.click(a.knopf, { timeout: 3000 }); await page.waitForTimeout(300); } catch { /* not reachable: danach stays red */ }
    b.danach = new RegExp(a.danach).test(await text());
    b.fehler = fehler.slice(0, 5);
    out.blicke[name] = b;
    await ctx.close();
  }
} catch (e) {
  out.ok = false;
  out.error = String(e).slice(0, 300);
}
await browser?.close();
console.log(JSON.stringify(out));
