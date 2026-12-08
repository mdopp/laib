---
name: a-page-is-not-done-until-you-looked
description: "A page is not done until you looked at it. You changed a page, a style, a script or anything a person sees in a browser or the app's web view — or you are about to say a page works, is fixed or looks right. Read this before the summary: green tests and a 200 are not a look."
metadata:
  wer: lesen
---

# A page is not done until you looked

**Answer first:** look at the page in the Werkstatt's own browser, on a phone
and on the phone unfolded, open both screenshots yourself, and attach them.
A page with a console error is not done. A page you could not look at is
"not looked at", in those words, never "done".

## Look

```sh
laib-app look <url> --phone --out phone.png    # 412x915, the family's phones
laib-app look <url> --fold  --out fold.png     # 884x1104, the same phone unfolded
```

Add `--full` for the whole page, not only the first screen. Each run prints
the HTTP status, the title, every console and script error, the failed
requests, and where the screenshot is. Exit 0 looked and clean; 8 a console
error, a script error or a non-2xx answer; 9 could not look (the browser, the
name, a timeout) — that is no result, say so.

- **Your own work, before the PR:** start it here (`go run ./cmd/homesdemo`,
  the app on a local port) and look at `http://127.0.0.1:<port>/…`.
- **On the box:** the box's names (`laib net`) go through its Caddy on their
  own. A route behind the login shows Authelia (`auth.<domain>`): the output
  says so. That proves the route and the login page, not the app behind it —
  for that, look at it locally or ask the owner to look.

## Read what you got

1. **Open the screenshots** (Read the PNG). A clean exit with an empty white
   page, a cut-off button or English where German belongs is not done. The
   exit code knows nothing about layout.
2. **Every console error is a finding**, also a 404 for an icon: fix it or
   say why it stays. A `SyntaxError` in a script is a broken page that every
   HTTP-level check calls green — it happened here.
3. **Both widths.** What fits at 412 can break at 884 and the other way round.
4. **The states**, where the page has them: a button's running, done, failed
   and timed-out state (laib `CLAUDE.md`, "Every touch answers at once").
   A repo's e2e (Playwright, homes' `e2e/`) runs here too and drives them;
   `laib-app look` is the first look, not a substitute for those tests.

## Report

Attach the screenshots (phone and unfolded) to the PR or the message, with
the numbers you read: status, console errors 0, failed requests. "Looks
good" without a picture is a claim, not a look.

## A diagram

`laib-app mermaid in.mmd out.svg` draws a Mermaid diagram as SVG in the
same browser (labels as SVG text, so it shows outside a browser too) — for
`laib net --mermaid` and anything you send as a picture.
