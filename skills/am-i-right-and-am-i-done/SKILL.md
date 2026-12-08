---
name: am-i-right-and-am-i-done
description: "Am I right, and am I done? Load this before you finish any task: before kanban_complete, before writing the final answer or result file, before saying done, fixed or correct — and whenever you are deciding whether to stop or keep checking. Five checks: where each claim comes from, a second route, every given fact used, one test per sentence of the requirement (the edges first), and an honest stop rule."
metadata:
  wer: lesen
---

# Am I right, and am I done?

**Answer first:** you are done when every sentence of the requirement has a
check that could have failed and passed. Until then you are not done, however
finished the result looks. Something you cannot check is not "done": stop,
and name it as the open uncertainty.

A result that looks complete and was produced by one route has been checked
by nobody. The misses below were all *confident* answers: each passed the
check the worker ran, and each was wrong.

## 1. Every claim has an origin

Go through your result claim by claim and give each one of three origins:

| Origin | What it is | Check it by |
|---|---|---|
| **given** | stated in the task or its input | reading it again in the task text, word for word |
| **derived** | computed, inferred, concluded by you | a second route (part 2) |
| **assumed** | what you "know", a default, a convention | looking it up — or writing it down as an assumption |

The dangerous ones are the assumed claims that feel like given ones. A rule
that holds in one place, one year, one version is not a fact about the case
in front of you.

- *Miss, 2026-12-06:* a worker counting leave days took a holiday that holds
  in some German states as a holiday in the state the task named. It is not
  one there. The arithmetic was right; the result was off by one day. Nothing
  in the task said that day was a holiday: the claim had no origin but
  memory, and it was neither looked up nor stated.

## 2. Check on a different route than the one that produced the result

A check that repeats the same steps repeats the same mistake. Change the route:

- counted by hand → count with code (a loop over the dates, not a formula);
- wrote code → compute one example by hand and compare with the code's output;
- read a log top-down → search it for the one key you concluded from;
- derived a cause → predict one more symptom from it and look for that
  symptom in the input.

When the two routes disagree, you have found something. Do not average them
and do not pick the one you like: find out why they differ.

## 3. Every fact in the input is used — or you can say why it does not matter

Make a list of the facts the task gives you (every number, every line of a
measurement, every condition). After your answer, tick off each one: used,
or "does not matter because …". **An unused fact is a warning**, not noise:
whoever wrote the task put it there.

- *Miss, 2026-12-06:* a worker diagnosing why a phone could not reach a
  service at home built a clean explanation from the router and the box, and
  never mentioned one line of the phone's own network info. That line was
  the cause. The explanation was coherent; it just did not account for all
  of the evidence.

## 4. One test per sentence of the requirement — the edges first

Split the requirement (the docstring, the task text, the "Fertig, wenn") into
sentences. Each sentence gets at least one test of its own. A visible or
provided check is usually *one* case of several: passing it says little
about the rest.

Write the edge tests first, they are where the misses are:

- the first item and the last one;
- an inclusive bound ("bis einschließlich", "up to and including"): the
  bound itself is in, the day after is out;
- an exception, and **two exceptions in a row** (a shifted value that lands
  on the next exception);
- what happens *after* an exception: does the rhythm, the count, the state
  go back to normal?
- empty input, one element, a value exactly on a threshold.

- *Miss, 2026-12-06:* a worker fixed a schedule function until the task's own
  check was green, and stopped. The hidden cases covered the bound and the
  exceptions in a row — two of five failed. Each of those was a sentence of
  the docstring that had no test.

## 5. The stop rule

**Done** when every requirement has a check that could have failed and
passed, every claim has its origin, and every input fact is used or
explained.

**Think on** (do not stop yet) when:

- an assumption is unchecked;
- a fact of the input is unused and you cannot say why it does not matter;
- two routes gave different answers;
- a check passed that could not have failed (it tested your own assumption
  against itself — see `a-probe-that-cannot-fail-is-not-a-check`).

**Stop honestly** when something cannot be checked here (no source to look
it up, no way to run it, a limit of time or tools): deliver the result, and
name the uncertainty in the result itself — which claim, why it is
unchecked, what would check it. "Probably" in a closing sentence is not
naming it; a line "Annahme: … (nicht geprüft, weil …)" is.

## Before you complete: the short list

1. Each claim: given, derived or assumed? Assumptions looked up or written down.
2. One result checked on a second route.
3. Every input fact ticked off.
4. One test per requirement sentence, edges included, all green.
5. Anything unchecked is named in the result.

## Related

`a-probe-that-cannot-fail-is-not-a-check` (a green that could not have been
red), `a-measurement-carries-its-own-limits` (the limits as fields, not as a
subordinate clause).

---
From the model test of 2026-12-06 (`werkstatt modelltest`, the agentic run):
the misses of the strongest local models were not arithmetic but checking.
Measure its effect with `werkstatt modelltest run … --skill
am-i-right-and-am-i-done` against `--ohne-skill …` (guide/modelltest.md).
