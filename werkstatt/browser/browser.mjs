// The Werkstatt's headless browser (#1334), driven by `laib-app look` and
// `laib-app mermaid`: one JSON argument in, one JSON line out. The verdict
// (exit 0/8/9, the summary) is laib-app's; this only measures.
//
//   node browser.mjs look    '{"url", "width", "height", "mobile", "out", "full", "timeout", "resolve",
//                              "login", "spieltest", "rahmen"}'
//   node browser.mjs mermaid '{"src", "out", "timeout"}'
//
// login (laib#1577, Q1): the name of the Werkstatt's test account; when the page sends to Authelia's portal
// (auth.<domain>), it signs in there with the password from LAIB_APP_LOGIN_PASSWORT — the environment, never
// argv, where ps shows it — and looks at the page it is sent back to.
// spieltest (laib#1577, point 3): a page's own play test, {"schritte": [...]} from its spieltest.json, played
// after the load (spielen below); rahmen: the CSS selector of the frame the game runs in (the Spielhalle's
// player: "#spiel"), else the page itself.
import { chromium } from "playwright";
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));

async function launch(resolve) {
  // the box's own names go to its Caddy (`resolve`: "MAP name ip, …"), as `laib-app check` does
  const args = resolve ? [`--host-resolver-rules=${resolve}`] : [];
  return chromium.launch({ args });
}

const AUTH = /^https?:\/\/auth\./;

// Authelia's portal (4.38+): name, password, „Anmelden“; then the page it sends back to
async function anmelden(page, o) {
  const pw = process.env.LAIB_APP_LOGIN_PASSWORT || "";
  if (!o.login || !pw || !AUTH.test(page.url())) return false;
  await page.locator("#username-textfield").fill(o.login, { timeout: o.timeout });
  await page.locator("#password-textfield").fill(pw);
  await Promise.all([page.waitForURL((u) => !AUTH.test(String(u)), { timeout: o.timeout }), page.locator("#sign-in-button").click()]);
  await page.waitForLoadState("load", { timeout: o.timeout }).catch(() => {});
  return true;
}

// the play test: each step one action or one check; a check holds when its expression is truthy in the game's
// frame, or its [spiel] event (console.debug('[spiel]', JSON.stringify({t, ereignis, …})), the model test's
// convention) was logged, within „bis“ ms (default 3000). Every step is bounded; nothing waits for ever.
async function spielen(page, o, got) {
  const frame = o.rahmen ? await (await page.waitForSelector(o.rahmen, { timeout: 10000 })).contentFrame() : page.mainFrame();
  const ziel = (sel) => frame.locator(sel).first();
  got.punkte = [];
  let seit = 0, vorher = true;   // an ereignis counts when the game said it since the last run of actions began
  for (const s of (o.spieltest && o.spieltest.schritte) || []) {
    const tut = s.warte || s.tippe || s.druecke || s.halte;
    if (tut && !vorher) seit = got.ereignisse.length;
    vorher = !!tut;
    try {
      if (s.warte) await page.waitForTimeout(Math.min(+s.warte || 0, 20000));
      if (s.tippe) {
        if (Array.isArray(s.tippe)) await (o.mobile ? page.touchscreen.tap(s.tippe[0], s.tippe[1]) : page.mouse.click(s.tippe[0], s.tippe[1]));
        else await (o.mobile ? ziel(s.tippe).tap({ timeout: 5000 }) : ziel(s.tippe).click({ timeout: 5000 }));
      }
      for (let i = 0; s.druecke && i < Math.min(+s.mal || 1, 200); i++) await page.keyboard.press(s.druecke);
      if (s.halte) {
        await page.keyboard.down(s.halte);
        await page.waitForTimeout(Math.min(+s.ms || 300, 10000));
        await page.keyboard.up(s.halte);
      }
    } catch (e) {
      // a step the game does not offer (no such button) is the play test's red, not a browser that failed
      const was = s.tippe ? `tippe ${JSON.stringify(s.tippe)}` : s.druecke ? `druecke ${s.druecke}` : s.halte ? `halte ${s.halte}` : "warte";
      got.punkte.push({ satz: `Schritt ${was}`, ok: false, grund: String(e && e.message || e).split("\n")[0].slice(0, 200) });
      return;
    }
    if (!s.pruefe && !s.ereignis) continue;
    const bis = Date.now() + Math.min(+s.bis || 3000, 30000);
    let ok = false, grund = "";
    for (;;) {
      if (s.ereignis) ok = got.ereignisse.slice(seit).includes(s.ereignis);
      else {
        // a string, so CDP evaluates it: a page's CSP does not stop the check
        const r = await frame.evaluate(`(() => { try { return !!(${s.pruefe}); } catch (e) { return "Fehler: " + e.message; } })()`).catch((e) => "Fehler: " + e.message);
        ok = r === true;
        grund = typeof r === "string" ? r.slice(0, 200) : "";
      }
      if (ok || Date.now() >= bis) break;
      await page.waitForTimeout(100);
    }
    got.punkte.push({ satz: String(s.satz || s.pruefe || s.ereignis).slice(0, 200), ok, grund: ok ? "" : grund || (s.ereignis ? `kein [spiel]-Ereignis „${s.ereignis}“` : "nicht erfüllt") });
  }
}

async function look(o) {
  const got = { url: o.url, status: 0, finalUrl: "", title: "", console: [], pageErrors: [], failed: [], screenshot: "", ereignisse: [], angemeldet: false };
  const browser = await launch(o.resolve);
  try {
    const ctx = await browser.newContext({
      viewport: { width: o.width, height: o.height },
      deviceScaleFactor: o.mobile ? 2 : 1, isMobile: !!o.mobile, hasTouch: !!o.mobile,
    });
    const page = await ctx.newPage();
    page.on("console", (m) => {
      if (m.type() === "error") got.console.push(m.text());
      const t = m.text();
      if (t.startsWith("[spiel]")) { try { const e = JSON.parse(t.slice(7).trim()).ereignis; if (e) got.ereignisse.push(String(e)); } catch (_) {} }
    });
    page.on("pageerror", (e) => got.pageErrors.push(String(e && e.message || e)));
    page.on("requestfailed", (r) => got.failed.push(`${r.failure()?.errorText || "failed"} ${r.url()}`));
    // the main document's own status is `status`, not a failed request
    const main = (r) => r.request().isNavigationRequest() && r.frame() === page.mainFrame();
    page.on("response", (r) => {
      if (main(r)) got.status = r.status();   // the last page the tab landed on, also after the login
      else if (r.status() >= 400) got.failed.push(`${r.status()} ${r.url()}`);
    });
    await page.goto(o.url, { waitUntil: "load", timeout: o.timeout });
    got.angemeldet = await anmelden(page, o);
    // a page that fetches after load gets a moment; one that never rests is still looked at
    await page.waitForLoadState("networkidle", { timeout: Math.min(5000, o.timeout) }).catch(() => {});
    if (o.spieltest) await spielen(page, o, got);
    got.finalUrl = page.url();
    got.title = await page.title();
    // how wide the page wants to be against the width asked for (a page without a viewport meta is laid out at 980)
    got.sicht = o.width;
    got.breite = await page.evaluate("document.documentElement.scrollWidth").catch(() => 0);
    got.viewport = await page.evaluate("!!document.querySelector('meta[name=viewport]')").catch(() => true);
    await page.screenshot({ path: o.out, fullPage: !!o.full });
    got.screenshot = o.out;
  } finally {
    await browser.close();
  }
  return got;
}

async function mermaid(o) {
  const browser = await launch("");
  try {
    const page = await browser.newPage();
    await page.setContent("<!DOCTYPE html><html><body></body></html>");
    await page.addScriptTag({ content: readFileSync(join(HERE, "mermaid.min.js"), "utf8") });
    // labels as SVG text, not HTML in a foreignObject: the file is shown outside a browser too
    const svg = await page.evaluate(async (src) => {
      window.mermaid.initialize({ startOnLoad: false, securityLevel: "strict", htmlLabels: false, flowchart: { htmlLabels: false } });
      const { svg } = await window.mermaid.render("d", src);
      return svg;
    }, o.src);
    writeFileSync(o.out, svg);
    return { out: o.out, bytes: Buffer.byteLength(svg) };
  } finally {
    await browser.close();
  }
}

const [mode, arg] = process.argv.slice(2);
const run = { look, mermaid }[mode];
if (!run) {
  console.error("usage: browser.mjs look|mermaid '<json>'");
  process.exit(2);
}
try {
  console.log(JSON.stringify({ ok: true, ...(await run(JSON.parse(arg))) }));
} catch (e) {
  // Playwright's own call log and colours are not the reason
  const why = String(e && e.message || e).replace(/\x1b\[[0-9;]*m/g, "").split("\nCall log:")[0];
  console.log(JSON.stringify({ ok: false, error: why.split("\n").slice(0, 6).join("\n").trim() }));
}
