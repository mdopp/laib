// The Werkstatt's headless browser (#1334), driven by `laib-app look` and
// `laib-app mermaid`: one JSON argument in, one JSON line out. The verdict
// (exit 0/8/9, the summary) is laib-app's; this only measures.
//
//   node browser.mjs look    '{"url", "width", "height", "mobile", "out", "full", "timeout", "resolve"}'
//   node browser.mjs mermaid '{"src", "out", "timeout"}'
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

async function look(o) {
  const got = { url: o.url, status: 0, finalUrl: "", title: "", console: [], pageErrors: [], failed: [], screenshot: "" };
  const browser = await launch(o.resolve);
  try {
    const ctx = await browser.newContext({
      viewport: { width: o.width, height: o.height },
      deviceScaleFactor: o.mobile ? 2 : 1, isMobile: !!o.mobile, hasTouch: !!o.mobile,
    });
    const page = await ctx.newPage();
    page.on("console", (m) => { if (m.type() === "error") got.console.push(m.text()); });
    page.on("pageerror", (e) => got.pageErrors.push(String(e && e.message || e)));
    page.on("requestfailed", (r) => got.failed.push(`${r.failure()?.errorText || "failed"} ${r.url()}`));
    // the main document's own status is `status`, not a failed request
    const main = (r) => r.request().isNavigationRequest() && r.frame() === page.mainFrame();
    page.on("response", (r) => { if (r.status() >= 400 && !main(r)) got.failed.push(`${r.status()} ${r.url()}`); });
    const res = await page.goto(o.url, { waitUntil: "load", timeout: o.timeout });
    got.status = res ? res.status() : 0;
    // a page that fetches after load gets a moment; one that never rests is still looked at
    await page.waitForLoadState("networkidle", { timeout: Math.min(5000, o.timeout) }).catch(() => {});
    got.finalUrl = page.url();
    got.title = await page.title();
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
