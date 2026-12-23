---
name: fertig-pruefen
titel: Fertig heißt geprüft
description: "Before you say done, fixed, live or correct. Load this before kanban_complete, before the final answer or result file, before you report a page, a deployment or a measurement, and whenever you decide whether to stop or keep checking: where each claim comes from, a second route, one test per sentence of the requirement (the edges first), a page looked at on both phone widths, a service measured as running, a number with its limits, and an honest stop rule."
---

# Done means checked

## Kurz

- Fertig ist es, wenn jeder Satz der Anforderung eine Prüfung hat, die hätte rot sein können und grün war; die Ränder zuerst (erster, letzter, „bis einschließlich“, zwei Ausnahmen hintereinander, leer).
- Jede Aussage hat eine Herkunft: gegeben, hergeleitet oder angenommen. Annahmen nachschlagen oder als „Annahme: …“ hinschreiben. Jede Angabe des Auftrags ist benutzt oder begründet weggelassen.
- Das Ergebnis einmal auf einem anderen Weg prüfen als dem, der es erzeugt hat. Widersprechen sie sich, such den Grund.
- Eine Seite zweimal ansehen: `laib-app look <Datei oder Adresse> --phone --out a.png`, dann mit `--fold --out b.png`. Beide Bilder öffnen, „wider than the screen“ und Konsolenfehler beheben. 200 oder Anmeldung zählt nicht.
- Ein Dienst: `laib-app check <name>.<domain>` mit Exit 0, und er startet nicht immer wieder neu.
- Eine Messung nennt Größe, Zeitraum und Anzahl und was sie nicht zeigt. Null Treffer in null Zeilen ist kein Ergebnis.
- Was du nicht prüfen kannst, heißt „nicht geprüft, weil …“, nie „fertig“.
- Vor `kanban_complete` zeigt `ls -l` die verlangte Datei.

**Answer first:** you are done when every sentence of the requirement has a
check that could have failed and passed. A result that looks complete and
came from one route has been checked by nobody. Every miss named below was a
*confident* answer that had passed the check the worker ran.

## For any result

**1. Every claim has an origin.** Go through your result claim by claim:

| Origin | What it is | Check it by |
|---|---|---|
| **given** | stated in the task or its input | reading it again, word for word |
| **derived** | computed, inferred, concluded by you | a second route (2) |
| **assumed** | what you "know", a default, a convention | looking it up, or writing it down as an assumption |

The dangerous ones are the assumed claims that feel given. *Miss,
2026-12-06:* a worker counted a holiday that holds in some German states in
one where it does not; the arithmetic was right, the result a day off.

**2. A second route, not the same steps again.** Counted by hand → count
with code; wrote code → compute one example by hand; read a log top-down →
search it for the key you concluded from; derived a cause → predict one more
symptom and look for it. Two routes that disagree are a finding: find out
why, do not average them or pick the one you like.

**3. Every fact of the input is used**, or you can say why it does not
matter. An unused fact is a warning: somebody put it there. *Miss,
2026-12-06:* a coherent diagnosis never mentioned one line of the phone's own
network info. That line was the cause.

**4. One test per sentence of the requirement, the edges first.** The
visible check is usually one case of several. The first and the last item; an
inclusive bound (the bound is in, the day after is out); an exception, and two
in a row; what happens *after* an exception; empty input, one element, a value
exactly on a threshold. *Miss, 2026-12-06:* a function was fixed until the
given check was green; two of five hidden cases failed, each a sentence of the
docstring without a test.

## For a page

Look at it in the Werkstatt's browser, on a phone and on the phone
unfolded, and open both pictures yourself:

```sh
laib-app look <url or page.html> --phone --out phone.png    # 412x915, the family's phones
laib-app look <url or page.html> --fold  --out fold.png     # 884x1104, the same phone unfolded
```

`--full` takes the whole page. Exit 0 looked and clean; 8 a console error, a
script error or a non-2xx answer; 9 could not look: no result, say so.

- **Open the pictures.** An empty white page, a cut-off button, English where
  German belongs: not done, and the exit code knows nothing about it. What
  fits at 412 can break at 884 and the other way round.
- **„wider than the screen“** is something sticking out on the right. A page
  is told right at one width and wrong at the other: *miss, 2026-12-23,* 4 of
  5 workers mended a page on the phone and left it 1100 px wide unfolded.
- **Every console error is a finding**, also a 404 for an icon: fix it or say
  why it stays. A `SyntaxError` is a broken page that every HTTP check calls
  green; it happened here.
- **The states**, where there are any: a button running, done, failed, timed
  out. A repo's own e2e (Playwright) drives them; `look` does not replace it.
- **Your own work, before the PR:** start it here and look at
  `http://127.0.0.1:<port>/…`. **On the box**, a route behind the login shows
  Authelia: that proves the route and the login page, not the app behind it.
- Attach both pictures with what you read: status, console errors, failed
  requests. "Looks good" without a picture is a claim. A diagram:
  `laib-app mermaid in.mmd out.svg`.

## For a service

"The tool returned success" is not a deployment. Six things, each of them
false here once while a session reported success (`podman inspect` runs on the
box; from the Werkstatt ask `laib status <name>` and `laib logs <name>`, and
name what you could not read):

```sh
podman inspect <container> --format '{{.State.Health.Status}} neu={{.RestartCount}} {{.ImageName}} {{range .State.Health.Log}}[{{.ExitCode}}] {{.Output}}{{end}}'
```

1. **Its own healthcheck is green, and you read its log.** `unhealthy` with a
   page that answers 200 is the usual shape. Laib's green is another question.
2. **It is not restarting.** Read `RestartCount` twice, minutes apart: a
   number that moves is a loop, and one loop slowed the whole box for eleven
   hours.
3. **The page works in a browser**, not only in `curl` (above).
4. **The public address answers from where its users are.** What you reached
   from inside says nothing about outside: ask the box or the owner.
5. **The route names the service that serves it**: `laib-app check
   <name>.<domain>`. The right port under a dead name works until the next
   rename.
6. **The running image is the one CI published**: published, pulled, current.
   An app inlined into a unit is a workaround, and the registry problem is
   still open.

One of the six not true: say which. A known gap is finished work, a tick over
an unchecked box is not.

## For a number

Limits said in a closing sentence are skipped by the next reader. Fill them
in as fields; a result missing one is an anecdote:

| Field | What goes in it | What went wrong without it |
|---|---|---|
| quantity (*Größe*) | the named quantity, never one derived from it | an average over all keys hid the one that mattered |
| window (*Zeitraum*) | start and end, computed, not typed | an unreadable time matched nothing: "0 hits" became proof |
| n / n_min (*Anzahl*) | the denominator, and the least it must reach; too few is **red** | zero hits over zero lines |
| red proof (*Rotprobe*) | the same probe on the broken state, and that it was red | three probes in a row green on a plain defect |
| not established (*nicht belegt*) | what this does not show | "answers 200" read as "works" |

- **Before measuring**, write down which decision depends on which outcome,
  and compared to what. Whoever writes it after is interpreting the number.
- **A measurement reopens a settled decision only** when the target state is
  in *quantity* and not in *not established*.
- Experience may discard a measurement whose fields cannot be filled. Against
  filled fields, a dissent names the field it disputes.

How to write the check itself so that it can go red: `pruefung-bauen`.

## The stop rule

**Done** when every requirement has its check, every claim its origin, every
input fact its use. **Think on** while an assumption is unchecked, a fact is
unused, two routes differ, or a check passed that could not have failed.
**Stop honestly** when something cannot be checked here: deliver, and name in
the result which claim, why it is unchecked and what would check it. A line
„Annahme: … (nicht geprüft, weil …)“ is naming it, "probably" is not.

---
Merged 2026-12-23 from four skills that all said this (am I right and am I
done; a page, a deployment, a measurement). Its effect is measured with
`werkstatt modelltest run … --skill fertig-pruefen` (guide/modelltest.md).
