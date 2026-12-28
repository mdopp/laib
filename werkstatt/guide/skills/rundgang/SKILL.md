---
name: rundgang
titel: Rundgang durch alle Seiten
description: "Walking through every screen of the Homes app and Laib's own pages to find what is illogical, double or inconsistent. Load this for the monthly card „Rundgang“, before a fixed version of the app is tagged, and whenever the owner asks whether the pages hold together („passt das alles noch zusammen?“, „warum sieht das hier anders aus?“): all pages side by side, the same questions every time, every finding checked in the code and listed, a proposal with a picture, and nothing rebuilt before the owner's yes."
---

# The walk through every page

## Kurz

- Alle Seiten nebeneinander ansehen, nicht eine nach der anderen aus dem Gedächtnis.
- Jede Seite mit denselben Fragen (unten). „Sieht gut aus“ ist keine Antwort.
- Jeden Fund im Programm nachsehen, bevor du ihn behauptest: ein Bild kann alt sein.
- **Alle** Funde nennen, die wichtigsten zuerst, je einer mit Bild und Vorschlag. Nie eine Höchstzahl.
- Nichts umbauen vor dem Ja des Besitzers. Hilfreiche Erklärtexte sind kein Fund.
- Was er annimmt, wird Regel und, wo es geht, eine Prüfung. Eine Regel ohne Prüfung ist ein Wunsch.

**Why it exists.** 2026-12-28 the owner found in minutes what every test had
passed: a word that looked like a tab and opened a page, a sheet that closed
when one scrolled up. The walk that followed found 27 more, among them two
real errors. A program counts sizes and doubled words; it does not notice
that two pages do the same thing in two ways. That takes eyes on all of them
at once.

## 1. Get the pictures

- **The app:** every build of main carries `bilder.zip` in its pre-release at
  github.com/mdopp/homes-android: one picture per screen, invented data. On
  the card „Rundgang“ they hang as sheets of eight (`bogen-*.png`).
- **Laib's pages:** `internal/pages/testdata/*.html` in github.com/mdopp/laib,
  drawn with `laib-app look <file> --phone`. On the card: `laib-*.png`.
  Homes' remaining web pages: `go run ./cmd/homesdemo`, then the same.
- A picture of something that no longer exists, or a page without a picture,
  is a finding too: the next walk would not see it.

Open every sheet. Read each with fresh eyes, as somebody who has never seen it.

## 2. The questions, for every page

1. **Does what looks alike act alike?** A word in the row of parts, an arrow, a
   plus, a filled button: does each do here what it does elsewhere?
2. **Is it there twice?** Two buttons to one thing on a page, two ways to add,
   two rows of controls, two drawings of the same sheet, two words for one thing.
3. **Does the name fit the content?** The title, the tile that leads here, the
   sentence below: do they say what one finds?
4. **Is the order the person's?** What is needed most, or is new, on top; the
   dangerous last and apart; the same order as on the neighbouring page.
5. **Where does back lead?** To where one came from, from every way in.
6. **Does it say what happens?** While it runs, when it failed, when it is empty.
7. **Does it say the benefit first?** A number, a version or a technical name
   where a person wants to know what it means for them is a finding.
8. **Form:** the rules of gestaltung `docs/adr/0002-page-patterns.md`: head,
   field, parts, rows, sheet, type, space, one colour one job.

Then lay pages of one kind side by side (all lists, all sheets, all empty
pages, all „hinzufügen“) and ask what differs without a reason.

## 3. Check before you claim

Look each one up in the code: which file, does it still look so on main, is it
meant? Decisions are in the ADRs and in the tests' comments with the owner's
words. A finding that was wrong is said so, not dropped in silence.

An explanation that helps is no finding; it goes only with his yes.

## 4. Tell the owner

All of them, the most important first, in his words (`schreib-fuer-menschen`):

> **Podcasts hinzufügen geht auf zwei Wegen.** Oben über das Plus und unten
> über einen Knopf. Vorschlag: nur das Plus. (Bild)

A picture says more to him than a paragraph: today beside the proposal. More
than ten: group them, still all. End with one question, which of them to do
(all, a choice, none), and say that nothing changes without his answer.

## 5. After his yes

- One change of one kind at a time through every place, not one page's repair.
- The rule goes to gestaltung ADR 0002 with his words, the check to where the
  pages are: the app's `scripts/einmal.py`, `ReiterTest`, `KopfTest`; Homes'
  `scripts/`; Laib's golden pages. See the check red once (`pruefung-bauen`).
- Pictures before and after. A finding he declines is noted in the card's
  answer, so the next walk does not bring it again.
