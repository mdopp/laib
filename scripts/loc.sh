#!/usr/bin/env sh
# One budget per program (ADR 0023, ADR 0005 amendment #309): the kernel
# (cmd/, internal/), the Operator (operator/) and each program that moved out
# of the kernel. Each: production under its cap; test lines are counted
# but not capped (owner, 2026-10-18). They meet over MCP, files or HTTP,
# never by import.
#
# Crossing a cap means raising it in the same PR, with its reason next to
# the number and the owner's approval; at 95 % this warns, and on main CI
# opens or updates the "Kern-Diät" issue (scripts/kern-diaet.sh). Lines are
# counted as gofmt writes them; CI fails on a file gofmt would change (#866).
#
# --diet prints that issue's body and exits 0 when the kernel is at 95 % or
# more, 3 when it is not.
set -e
cd "$(dirname "$0")/.."
bad=0
budget() { # budget <name> <cap> <dir…>
  name=$1 cap=$2; shift 2
  prod=$(find "$@" -name '*.go' ! -name '*_test.go' -exec cat {} + 2>/dev/null | wc -l)
  test=$(find "$@" -name '*_test.go' -exec cat {} + 2>/dev/null | wc -l)
  [ "$name" = kernel ] && kernel=$prod kernelcap=$cap
  [ -n "$diet" ] && return
  echo "$name production: $prod  tests: $test  (cap $cap)"
  [ "$prod" -lt "$cap" ] || { echo "$name over $cap lines (ADR 0005, 0023)"; bad=1; }
  [ "$((prod * 100))" -lt "$((cap * 95))" ] || [ "$prod" -ge "$cap" ] || echo "warning: $name at $prod of $cap lines, 95 % or more (#309)"
}
diet=""
[ "${1:-}" = --diet ] && diet=1
lines() { find "$@" -name '*.go' ! -name '*_test.go' -exec cat {} + 2>/dev/null | wc -l; }
# 26,580: only laib writes what an approval runs, the card names it, and a refused end of an access keeps the
# Signal number (#1766; owner 2026-12-30, „Repariere es bitte“, told that the kernel would grow for it). The kernel
# at 26,527 on main, 26,579 with it, the cap one above.
# 26,477: a route's userHeader left with File Browser (owner 2026-12-22, „files.dopp.cloud kann heute weg“): the
# kernel at 26,478 on main, 26,471 with it, the cap lowered by the same 7.
# 26,484: ADR 0042, the gate between the box's programs: an address per service, the nftables chains and their
# set, the finding, the route's check (owner 2026-12-22, „Ja“ to exactly this: Laib's kernel may grow by 160
# lines, 26,324 → 26,484, for separating the programs). The kernel at 26,323 on main, 26,483 with it.
# 25,476: ADR 0039 §7, the box's own skills (owner 2026-12-06, Addendum 2; „Ja darfst du für die ganze Aktion“):
# laib propose --skill, one card with the folder and its binding, a hand above propose only with its ceiling named,
# whole files written only under skills/, the shipped version an override replaces kept beside it, and the
# release's diff card for an overridden skill. The kernel at 25,265 with the list (25,276 with §5's routines), 25,475 with it, the cap one above.
# 25,266: ADR 0039 §6, the contract of laib skill list for Homes' Skills area (owner 2026-12-06, „Ja darfst du für
# die ganze Aktion“): each entry's kind, source laib|box, hand, body, its time in German words, its last run from the
# Operator's /ready and its next; the Werkstatt's guide skills Laib ships (embedded) and its knowledge, read inside
# its data path. The kernel at 25,010 with the binding, 25,265 with it, the cap one above.
# 25,011: ADR 0039 §3, one hand per skill (owner 2026-12-06, „Ja darfst du für die ganze Aktion“): policy.yml
# skillHands binds each skill to a hand, the default policy ships pflicht-lesen and pflicht-vorschlagen and binds
# the ten, the skill gate holds a call to bound hand ∩ caller ∩ allowed-tools, diag and the update run's grant
# name the hand that lacks a verb, once. The kernel at 24,948 on main, 25,010 with it, the cap one above.
# 24,922: ADR 0039, the Operator's skills become Pflichten (owner 2026-12-06, the caps lifted for the whole
# action: „Ja darfst du für die ganze Aktion“): the registry reads a SKILL.md — name and metadata.trigger, the
# body as the prompt, allowed-tools ∩ the hand's verbs as its grant (it narrows, never widens) —, the content review names a
# Pflicht's time on its card and Laib's page shows it. The kernel at 24,756 on main, 24,921 with it, the cap one above.
# 24,757: #1332/#1336 (one prompt → one page, stage 2), owner approved the raises of the whole action 2026-12-04
# and again for the ADR 0038 build 2026-12-06 („Ja darfst du für die ganze Aktion“): laib propose --add --pr
# (the template at a pull request's head, a card only a human approves, waiting for PR_BOT_TOKEN), the
# approve's merge of exactly that head and the no's close through laib-haushalt (the kernel holds no GitHub
# client, #797), the key's form. Rebased on 2.54 and #1407: the kernel at 24,542 on main, 24,756 with it, the cap one above.
# 24,545: #1402, the Auftragsbrett's workers' hand arbeiter (owner 2026-12-06, „Ja, leg los“: „wer ins
# Netz schaut, kann höchstens vorschlagen“; the caps lifted for this build: „Ja darfst du für die ganze
# Aktion“, as relayed to this session): one hand fixed in code beside haushalt and lease, supplied by Load.
# The kernel at 24,538 on main, 24,542 with it.
# 24,539: everything operational on Laib's own page (ADR 0035 „Nothing operational exists only in Homes“;
# owner 2026-12-06 „alle parallel“, the raise under „Ja darfst du für die ganze Aktion“, as relayed to this
# session): the whole load (swap, uptime, the GPU and its holder, the temperatures), the Operator's skills
# with their last run, the morning report from its one source, the journal. Homes' Box → Auslastung and
# Operator card leave after it. The kernel at 24,464 on main, 24,538 with it.
# 24,465: the Inbox's taps (owner 2026-12-05, a tap meant for the next card hit „Zurücknehmen“ on #740;
# „Und zurücknehmen muss funktionieren!“; the raise under „Ja darfst du für die ganze Aktion“, as relayed to
# this session): a decision sent without reloading the page, „Zurücknehmen“ in two steps, and a rollback that
# conflicts with later cards offers to take them back too, in one commit, never git's words on a card.
# The kernel at 24,389 on main, 24,464 with it.
# 24,390: laib#1358, #1359, #1360 (owner 2026-12-04: „Laib muss sicher und stabil sein“; „Ja darfst du für
# die ganze Aktion“): the relays tell, automat and messen left the kernel — their verb rows, MCP schemas,
# card words, the door's stdin and 12-minute wait, and laib-haushalt's Bote and Homes keys in its unit.
# On top of #1331 the kernel at 24,426 on main, 24,389 with it; the cap lowered by the same 37, the headroom kept.
# 24,427: #1331 (one prompt → one page, stage 2), owner approved the raises of the whole action 2026-12-04
# („Ja darfst du für die ganze Aktion“): GHCR_READ_TOKEN as podman's ghcr.io login (auth.json, 0600, only
# Laib's own entry), an owner's key of the box with a registry, the refused pull in German. The kernel at
# 24,303 on main, 24,426 with it, the cap one above.
# 24,307: owner 2026-12-04 („Sollte das wake Word … nicht einfach eine Option … sein?“), ADR 0030's second
# amendment: box.yml wakeword (okay_nabu, hey_jarvis, hey_mycroft) validated with the assistant's name, the
# builtins WAKEWORD and WAKEWORD_PHRASE, the hooks' LAIB_WAKEWORD(_PHRASE). The kernel at 24,293 on main, 24,306
# with it, the cap one above. Owner approved the raise 2026-12-04 („Du kannst … auch die Grenze erhöhen“).
# 24,294: owner decision 2026-12-04, owner approved the raise 2026-12-04 („Ja das hat OK“) (#1330, #1333, one prompt → one page): the small pages under one
# name, box.yml sites.host, a path each with its own Caddy handle and Authelia rule, BASE_PATH for an
# app on a path, kind: site (files Caddy serves, no unit), its lint, its registry folder and laib net's
# paths. The kernel at 23,936 on main, 24,293 with it.
# 23,937: owner 2026-12-03 (Telefon misst für die Werkstatt), owner approved 2026-12-03 „Ja“: the verb
# messen in the table, its MCP schema and card words, the door's longer wait for it, HOMES_MESSEN_* in
# laib-haushalt's unit (homes ADR 0006). The kernel at 23,919 on main, 23,936 with it.
# 23,920: field bug 2026-12-03 (Home-Assistant-Update brach Meross/Garagentor), owner approved 2026-12-03 „Beides OK“:
# ADR 0037 §9, a service measured before and after an apply, a step back red and taken back, the image
# remembered, the patch rule and the release date of the soak. The kernel at 23,437 on main, 23,919 with it.
# 23,438: security 2026-12-02 (laib#1313, #1305), owner approved: an agent's read, look and exec of a
# template's credentials (logins, keys, sessions, tokens) need an Einblick; the redactor takes a JSON member
# named like a credential at any length and keeps JSON valid. The kernel at 23,374 on main, 23,437 with it.
# 23,376: laib#1308 (Vorschläge blockiert, 2026-11-29), owner: „Das muss von innen passieren“: a
# propose cut off after its branch blocked every later one; claim drops the orphan, a failure rolls back,
# a client's timeout cancels no git step. The kernel at 23,335 on main, 23,374 with it.
# 23,336: ADR 0037 §7's compact card on top of main's 23,229 (rebased 2026-11-28), owner approved
# 2026-11-28 („1+2 ja jetzt“): the kernel at 23,228 on main, 23,335 with it, the cap one above.
# 22,997: the owner's ADR 0037 §7 (2026-11-28, „viel Text, Reihenfolge unklar, viel Scrollen, obwohl
# man meist eh nur freigibt. Das ist gefährlich“ … „Der Rest klingt gut!“): the Inbox's card compact
# (headline, one line, weight, rückgängig, the rest under Details), hoch first and the cards that wait
# on one another together as steps, a hoch card's Freigeben only in its details and named for what it
# does (the card's approve), and „Alle freigeben“ leaves it. On #1280's 22,889, 22,996 with it: raised by what came in, no more.
# 23,229: ADR 0037 on top of main's 23,017 (rebased 2026-11-28), owner approved 2026-11-28 („1+2 ja
# jetzt“): the kernel at 23,016 on main, 23,228 with it (6 of them the Inbox's upHere, split out of
# placed so its complexity stays under the ratchet), the cap one above.
# 22,908: the owner's ADR 0037 (2026-11-28, „Warum wollen wir die Routine-Dinge nicht automatisch
# freigeben?“ … „Der Rest klingt gut!“, the feature approved with its cap): a routine new image applies
# itself — the kernel's gate that only new digests of running services pass (laib updates' newest,
# a third party's after its soak, never a right), --routine, box.yml updates.auto and laib updates
# --auto, the soak's first-seen in updates.json, laib updates' ready and its applied/held lines, a
# routine card in its place for a day. The kernel at 22,701 before, 22,907 after: raised by what came
# in, no more.
# 23,017: ADR 0036's choice card on top of main's 22,805 (rebased 2026-11-28), owner approved
# 2026-11-28 („1+2 ja jetzt“): the kernel at 22,804 on main, 23,016 with the card, the cap one above.
# 22,890: the owner's ADR 0036 (2026-11-21, „B hilft mir mehr“: the Operator puts a choice on one card,
# „mir Optionen zu geben und in einer Karte freigegeben zu lassen“): the choice card (proposal.Wahl, its
# ways each a proposal, laib wahl anlegen / nachdenken / ticket), choosing one closes the rest where an
# approval is handled, and the Inbox draws a button per way instead of the fixed two; the owner allowed
# at most 200 lines. The kernel at 22,677 before, 22,889 with it.
# 22,805: field failure 2026-11-28 (Gast-Link im Heimnetz von Chrome blockiert), owner approved
# 2026-11-28 „Ja“: the guest names (render.GuestNames) excepted from AdGuard's LAN rewrite, their line
# in laib net, and diag's gast-dns probe (AdGuard against a public resolver, the NAT loopback); the
# kernel at 22,701 before, 103 lines, the cap one above (the count stays under it).
# 22,702: owner approved 2026-11-26, homes ADR 0004 §5: a bypass of one file, Homes'
# /.well-known/assetlinks.json without a login (Authelia's exact rule, Caddy's bypass split out of
# caddyfile into bypassPaths); 22,689 → 22,701, raised by the lines that came in, no more.
# 22,690: the owner's #1236 (2026-11-15, ADR 0035 „Laib ist etwas, das ohne Homes funktionieren
# sollte“): a box without Homes is maintained from Laib's own Status page — the admins' tasks with
# Erledigt and Zurückstellen and a way of their own (weg laib), the last whole diag's findings, the
# load and the morning report; a waiting card's task links there. The kernel at 22,471 before, about
# 206 lines asked, the request counts as the owner's yes.
# 22,471: lowered by #1234 (ADR 0035, 2026-11-15): laib calendar, person invite and pending and aufgabe
# run in laib-haushalt; the kernel keeps their one write each (KALENDER_ABOS in secrets.age, the LLDAP
# account by the identity tool, aufgaben.yml with who sees and changes which task) as a door verb's
# kernel part, run on the door's signed Auftrag as the caller. 76 kernel lines, the cap
# lowered by them from #1233's 22,547.
# 22,547: lowered by what moved (ADR 0035, #1233): the registries, the changelogs and the
# signature pre-check of laib updates went to laib-updater, the ring-1 program that reads the net;
# the kernel keeps the values it hands over, the rows it prints and the check of what it runs
# (registry.Check, before the proposal and again before the run). The kernel lost 103 lines;
# the cap lowered by the same 103 from #1239's 22,650, the room as before.
# 22,650: the owner's #1239 (2026-11-15, ADR 0035's rethink „eine Karte pro Laib-Version, keine
# Karte ohne Änderung am Dienst“): the box's template updates of one release fold into one card on
# every surface and are decided with one tap, and a template that changes only comments files
# nothing; the card text a human approves stays in ring 0 (ADR 0035). The kernel at 22,462 before,
# about 150 lines asked, the request counts as the owner's yes; the ring-1 moves lower it again.
# 22,500: lowered on the Kern-Diät #1047 (2026-11-14): laib auslastung's measuring (/proc, /sys,
# statfs, nvidia-smi, the lease's holder) moved to laib-disk, the program that already reads the
# host's hardware (ADR 0027); the kernel keeps the verb, its 4 s and the call. The kernel 22,649 →
# 22,419, the cap its size plus about 80 lines, the open PRs' room.
# 22,660: two requests of the owner, 2026-11-14, on top of each other: #1209's 22,560 (below) and
# Durchgang rot with „a failed helper is no ‚läuft nicht‘“: the cause of a red run on its cards
# (laib note --karten, the Inbox shows it) and a helper's failure gelb with its last log line on
# every surface, about 100 lines more; each request counts as the owner's yes.
# 22,560: the owner's #1209 (2026-11-14, „Eine rote Karte nimmt fremde Karten im selben Lauf mit
# zurück“): a red run of several is applied again one proposal at a time, only the red one goes back,
# and a hook's precondition holds its card for the owner's task; the kernel at 22,357 before, about
# 190 lines asked, the request counts as the owner's yes.
# 22,370: the owner's #1194 (2026-11-12, „Wir sollten Freigaben verketten können“): a proposal
# names what it waits for, an approve holds it until then, a newer values card supersedes the older;
# the kernel at 22,100 before, about 260 lines asked, the request counts as the owner's yes.
# 22,110: the owner's homes#362 (2026-11-12, „Deine Aufgaben“ as the one place): the owner's
# keys the box waits for in laib aufgabe list, a task's way to a key; the kernel at 21,999 before,
# about 100 lines asked, the request counts as the owner's yes.
# All caps +10 % (kernel 22,000, Operator 3,300, each program's, the skills' 55 / 220 / 275): set by
# the owner, mdopp, 2026-10-30, on train 2026-10-30b ("Erhöhe alle Grenzen um 10%"): the review
# issues of #851 landed in one train with the kernel at 19,433, the Operator at 2,941, frage at 399.
# 20,000: set by the owner, mdopp, 2026-10-23, on #609 (approve is a merge,
# a red run rolls back its whole batch) asking for 17,000: "Setze die Grenze
# auf 20k". The kernel stood at 16,944.
# 16,900: raised by the owner, mdopp, 2026-10-23, #574-#579: the tools an
# agent was missing on the box ("Setze das alles um"): built-in hands get
# their new verbs after an update, the state repo readable, the LAN's
# devices, an update on demand, a short context and inbox, an honest
# Inbox error; the kernel at 16,232 before, about 500 lines asked.
# 16,400: raised by the owner, mdopp, 2026-10-22, #561: box.yml zuhause,
# the household's address, its proposal verb (laib zuhause) and the
# ZUHAUSE_* builtins, about 230 lines, the kernel at 15,867 before; state,
# review and render work with no honest cut. The owner set 16,400 rather
# than the 16,200 asked, room for the next household setting of that kind.
# 16,000: raised by the owner, mdopp, 2026-10-19, #443: the growth since
# v0.7.0 is trust-kernel work — the relay's verdicts, repairs, the
# credentials handover; no honest cut left, see #443. (Before: 15,000,
# owner, 2026-10-17, #309.) 
# operator 3,303: ADR 0036: a choice card sent back with „nachdenken“ gets three times the steps on the same model (3 lines), the
# card's proposals count as the ones a session filed (2 lines); 3,299 before, 3,302 with it, the cap one
# above; owner approved 2026-11-28 („1+2 ja jetzt“)
# kernel 24,950: „Mit der Box besprechen“ (#1429, the owner's approved feature; caps lifted for it 2026-12-06):
# the Inbox card's link to Homes, 26 lines, no verb, no connection; 24,948 with it, the cap two above
# 25,278: ADR 0039 §5, the same approval („Ja darfst du für die ganze Aktion“): the content review names a
# Werkstatt routine's time on its card (routinen/<name>/SKILL.md, class human) as it does a Pflicht's; +11 lines, 25276 with it, the cap two above.
# kernel 25,519: ADR 0039 §6, „Probe“ (owner 2026-12-06, the caps lifted for the whole action: „Ja darfst du
# für die ganze Aktion“): a trial's proposal is marked at creation (propose --probe, the MCP argument probe, the
# request header X-Laib-Probe) and refused by ApproveChecked for every caller; the Inbox shows it without
# Freigeben, and „Alle freigeben“, the dial and supersede leave it. 25,475 on main, 25,518 with it, the cap one above.
# kernel 25,521: ADR 0039, durchgang becomes a Pflicht (the same yes): the registry names an ereignis other than
# rot by its own name (durchgang-rot); 25,520 with it, the cap one above
# kernel 25,539: laib#1400 (owner 2026-12-07, caps lifted for the web search): a worker's proposal is a person's
# card whatever its class, and never supersedes another hand's (internal/inbox fromWorker, supersede); kernel at 25,521 before, 25,538 with it, the cap one above.
# kernel 25,599: the Werkstatt's restart loop (owner 2026-12-07, „Wenn die Werkstatt nach x Minuten nicht
# zurück ist … dann auch“, the request counts as the owner's yes): a failed check is measured again and red
# with its restart only past CheckGrace (diag.CheckFailed, on diag and the status page), and a repair that
# did not help is not filed again; kernel at 25,538 before, 25,598 with it, the cap one above.
# kernel 25,656: the apps' list at apps.<domain>/ (owner 2026-12-09, „apps.dopp.cloud zeigt eine Übersicht der
# Apps, damit niemand Links merken muss“, the request counts as the owner's yes): render's appsIndex, its Caddy
# handle and Authelia rule, the denial's page look shared, ${APPS_URL} for Homes' tile; kernel at 25,598 before, 25,665
# with it, the cap one above.
# kernel 25,821: ADR 0041, a new model is one card (owner 2026-12-09, „Was für ein bescheidener Architekt verlangt
# ein System-Upgrade, um ein neues Modell hinzuzufügen? Das ist unendlich dumm.“, the request counts as the owner's yes):
# a template's entries: (values.yml keys of one JSON object each, llama's PRESET_) checked at load with a German
# sentence per fault, the review's words and the card's line for a changed one, SplitArgs' \"; kernel at 25,665
# before, 25,820 with it, the cap one above.
# kernel 25,847: #1549, a secret one template shares with a person's instance (owner 2026-12-11, „Ja“, Laib task #23):
# shared: true keeps the household's one value's name in a person's instance, and the loader holds it to an
# external one without owner: (a helper each, so neither instance nor validate grows complex); kernel at 25,820 before,
# 25,846 with it, the cap one above.
# kernel 25,988: #1548, a rotation is a card (owner 2026-12-11, „Ja“ to renewing a secret as a proposal, Laib tasks
# #33 and #34): laib propose --rotate files laib secret rotate as a repair a human approves, the card's words (what
# restarts, which devices need it by hand), the Box-Aufgabe a device-held rotation leaves open and the person's tick
# that ends diag's finding; kernel at 25,846 before, 25,987 with it, the cap one above.
# kernel 26,062: #1593, a port for named LAN devices (owner 2026-12-15, „OK“, recorded on the PR): ports: devices/from, the
# addresses of a value past the nftables drop and their port of the box redirected (an Ecovacs robot's 443 to Bumper,
# Caddy keeps 443 for everyone else), checked at load, said by laib net and the card; kernel at 25,986 before,
# 26,061 with it, the cap one above.
# kernel 26,102: homes ADR 0007, a route's lanBypass (owner 2026-12-18, „Statt QR Code nehmen wir einfach NFC“, Werkstatt
# session, answering „Homes +~1,200 lines incl. ~400 for QR, Laib +40“, for his wish of guests switching the lights with a
# link, „Nur im WLAN“): paths past Authelia from the LAN only, the lanonly page from outside, Authelia's rule with the LAN's
# networks, checked at load, said by laib net and the review; kernel at 26,061 before, 26,101 with it, the cap one above.
# kernel 26,268: #1626, secrets nobody reads (owner 2026-12-18, „die kann ganz weg“ to abstimmung's ABSTIMMUNG_EINLADUNG,
# whose value masked a word in every log; the cap's yes 2026-12-19, „Ja, anheben“, Werkstatt session): a removal takes
# the secrets only it declared (approve and laib remove), a rollback brings their values back from the history, laib
# secret weg and its card laib propose --weg drop one nothing reads; kernel at 26,101 before, 26,267 with it, the cap
# one above.
# kernel 26,324: laib read learns pictures and folders (owner 2026-12-19, „Laib muss Bilder lesen lernen“, Werkstatt
# session, for calibrating the furniture recognition on the Hauskarte's room photos): a file not UTF-8 answered base64,
# a folder as its entries; kernel at 26,267 before, 26,323 with it, the cap one above.
# kernel 26,496: homes ADR 0013, a route's certified (owner 2026-12-28, „Mach es so“ to one address, photos, instead of a third,
# asked with „10 bis 20 Zeilen“): a home-only name answers a device outside whose client certificate Homes knows, once the
# service's value is set; checked at load, said by laib net and the review; kernel at 26,475 before, 26,495 with it, the cap one above.
# kernel 26,529: a resident's access ends from Homes (owner 2026-12-29, „Entfernen sollte dann auch über Homes laufen“, and
# „Ablauf und wachsen passt.“ to about 30 lines): the card --weg person:<user>, and what it runs once approved, the account
# through auth's person.py, the sign-ins through each service's zugang.py; kernel at 26,495 before, 26,528 with it, the cap one above.
budget kernel 26580 cmd internal
# operator 3,406: ADR 0039 (owner 2026-12-06, „Ja darfst du für die ganze Aktion“): a Pflicht's time due by cron,
# takt or ereignis through the leaf trigger, its script's RULES read through laibskill.py --rules and narrowing the
# hand's grant, the word „Pflicht“ in its journal line; 3,302 on main, 3,405 with it, the cap one above
# operator 3,410: ADR 0039 §6, the kernel names a shipped skill's source laib (was builtin): the Operator runs a
# script for either word, so neither the image nor the kernel waits for the other (3,409)
# operator 3,431: ADR 0039, durchgang on durchgang-rot (same yes): the journal event's reason carries the event a
# red Durchgang raises, the trigger lists it, a Pflicht runs only on the events it names; 3,430 with it
# operator 3,690: one case per cause (operator/fall.go; owner 2026-12-22, „denk daran, den Operator klüger und
# effektiver zu machen“, decisions delegated): what was said and tried per cause, so a red that stays or comes and
# goes is worked once, the same restart never twice, a failed timer job gets its next run; it replaces the look's
# Repaired map and the webhook's ten-minute debounce; 3,430 before, 3,689 with it, the cap one above
budget operator 3690 operator
# the skills' scripts (#839): the deterministic steps that left the Operator's Go, Python run by
# its runner, their own line so they are counted and not hidden in the Operator's; laibskill.py,
# their one door, with them. The owner, 2026-10-27, #839: no more than 50 skills, each of a
# sensible size — so the caps are per skill (a run.py of at most 200 lines; the largest at the
# move was 149) and on the count, not one sum that a few big skills could fill.
py=$(find skills -name '*.py' ! -name 'test_*.py' -exec cat {} + 2>/dev/null | wc -l)
pyt=$(find skills -name 'test_*.py' -exec cat {} + 2>/dev/null | wc -l)
n=$(find skills -mindepth 2 -maxdepth 2 \( -name skill.yml -o -name SKILL.md \) | wc -l)   # a Pflicht is a SKILL.md (ADR 0039)
[ -n "$diet" ] || echo "skill scripts production: $py  tests: $pyt  skills: $n (cap 55, each script file 230)"
[ "$n" -le 55 ] || { echo "more than 55 skills (#839)"; bad=1; }
# The rule for a skill's script (owner, 2026-11-01, #978: „was ist sinnvoll,
# verständlich und wartbar?“): one file, one theme, at most 220 lines — its
# run.py. A fact about the box (was a stop planned, what a service depends
# on, is a finding gone) is Laib's, read through a verb (laib planned), never
# decided again in a script; what two skills share lives in skills/lib/
# (logzeilen.py: how a journal line is read). A second file in a skill's
# folder is a warning sign that its theme is two: warned here, not failed.
# Every file, run.py and skills/lib/'s, is held to the 230: 220 until ADR 0039 (owner 2026-12-06, „Ja darfst
# du für die ganze Aktion“), when each Pflicht's fixed rules (RULES, formerly its skill.yml's fields) and a
# note on its SKILL.md moved into its run.py, up to eight lines (versionen 220 → 228).
for f in skills/*/*.py; do
  case "$f" in */test_*) continue ;; esac
  l=$(wc -l < "$f")
  [ "$l" -le 230 ] || { echo "$f has $l lines, a skill script is at most 230 (#839, ADR 0039)"; bad=1; }
  case "$f" in skills/lib/*|*/run.py) ;; *) [ -n "$diet" ] || echo "warning: $f beside run.py: one file, one theme; shared parts in Laib or skills/lib/ (#978)" ;; esac
done
door=$(wc -l < skills/laibskill.py)
[ "$door" -le 275 ] || { echo "skills/laibskill.py has $door lines, the scripts' door is at most 275 (#839)"; bad=1; }
# the programs that moved out of the kernel (#309): their size then, plus a quarter
budget stick 1980 stick         # the laptop's install-stick builder, 1,468
# frage 540: the owner's request of 2026-11-14 („kein langes Blabla, sondern einfach einen Ton“): a wake
# nobody meant is judged, answered with a tone and counted (frage/gate.go); frage at 413 before, about
# 95 lines asked, the request counts as the owner's yes.
# frage 600: owner 2026-11-29 (Sprache: kurz, Räume), owner approved 2026-11-29 „1 ja“: a missed command is
# answered in at most eight words, never as a question HA hands back to Frage alone, else with the tone
# (frage/device.go); frage at 508 before, 572 after.
budget frage 600 frage          # "was ist …", 261
# automat 693: owner approved 2026-11-26, homes ADR 0004 §3 and laib#1284: the tag registry over HA's
# WebSocket, the phone's triggers, the Werkstatt's listener whose codes go to the person; 443 → 692
budget automat 1610 automat      # the Bote's HA automations, 421; 743: laib#1358 (owner 2026-12-04, „Ja darfst du für die ganze Aktion“), the Werkstatt's path sends its own code through bote-notify and drops every draft after three wrong codes, which laib-haushalt did: 692 on main, 742 with it; 980: the tool verlauf (owner 2026-12-08: the blinds' energy, how far back, when it changed), HA's statistics and history, numbers only, places refused: 742 on main, 973 with it; 1,220: HA's settings on the Werkstatt's path (owner 2026-12-10: „Wenn die Werkstatt nicht mit Home Assistant arbeiten kann, notfalls mit Code, dann ist das System kaputt. Ich erwarte, dass so etwas direkt geht.“), freigeben, verbergen, umbenennen, alias, bereich behind the same code: 973 on main, 1,213 with it; 1,330: sprich, the voice's dry run on the Werkstatt's path (owner 2026-12-14, audit Q2, option A: a sentence to HA's Assist debug, which intent and devices it would hit, nothing switched): 1,213 on main, 1,315 with it; 1,510: a light, a switch or a cover switched directly on the Werkstatt's path (the owner on laib#1565, 2026-12-14, „2 ja“: with his code per switch), geraet_schalten behind the same code: 1,315 on main, 1,503 with it; 1,610: the room of the device an entity stands for and deleting an unused voice assistant (owner 2026-12-23, „Ja“, after asking why the Werkstatt could not do it itself): 1,503 on main, 1,599 with it
budget directory 530 directory  # the Bote's directory (ADR 0030; the persona engine's cap was 990), 421
budget mcpserver 220 mcpserver  # the Bote's tools' MCP server, 111
# disk 1,110: the Kern-Diät #1047 (2026-11-14): laib auslastung's values (laib-disk load) moved here
# out of the kernel, 271 lines; 886 with them, plus a quarter
budget disk 1110 disk           # laib-disk: the data RAID, SMART, thermal (#443), 564; the box's load (#1047)
# notify 600: the owner, mdopp, 2026-10-25 (#659): the chat retried before mail, mail sent right,
# failures noted once an hour; 501 lines, no honest cut
budget notify 660 notify        # laib-notify: the watchdog ping and the owner's mail (#443), ~270
# behind the kernel's verb door (ADR 0026, #598): the household verbs, each
# program with its own cap; the kernel's shrank by what moved, 16,889 to 16,695
# haushalt 700: set by the owner, mdopp, 2026-10-25, on #676 ("1 a"): laib tell (one message to
# one person through the Bote, haus#123), the first household verb ADR 0026 puts here instead of
# the kernel; 610 lines, room for the next verb of that size
# haushalt 920: set by the owner, mdopp, 2026-10-26, on #677 ("a+b"): laib zuhause and laib person
# signal move behind the door out of the kernel (ADR 0026 §4); 736 lines, plus about a quarter
# haushalt 1,250: the owner, mdopp, 2026-11-04, approved the raises the Homes modules plan needs
# (homes ADR 0001 §10): Homes' wish for a module and laib wish stand, which joins the Box-Aufgaben
# with the Inbox (#1038), behind the door, not in the kernel; 900 lines before, 1,164 with it
# haushalt 1,320: the same approval: laib module aus, Homes' switch (#1036), a proposal the door files
# so the dial never approves it; 1,197 lines with it, 95 % of 1,250
# haushalt 1,219: lowered by what moved (ADR 0035, #1233): an image's changelog went to laib-updater,
# 1,318 → 1,217, the cap lowered by the same 101
# haushalt 1,725: the owner's ADR 0035 („Mach das“, 2026-11-15, #1234): laib calendar, person invite and
# pending and aufgabe move here from the kernel, their input checks, words and lists; the cap raised
# by the 506 lines that came in
# haushalt 1,869: owner approved 2026-11-26, homes ADR 0004 §3 („Go. Passt alles“) and laib#1284: laib
# automat, the Werkstatt's way to Home Assistant's automations through the Bote's Automat, its code sent
# to the owner through bote-notify; 1,724 → 1,868, the cap raised by the lines that came in, no more
# haushalt 2,087: owner 2026-12-03 (Telefon misst für die Werkstatt), owner approved 2026-12-03 „Ja“: laib
# messen (homes ADR 0006), its arguments and rules, the request to Homes' /intern/messen, the wait for the
# phone and the outcome in one sentence; 1,868 → 2,086, the cap raised by the lines that came in, no more
budget haushalt 1748 haushalt    # laib-haushalt: pr, a new page's pull request merged or closed on the owner's decision (#1332, „Ja darfst du für die ganze Aktion“, owner 2026-12-04 and 2026-12-06; 1,635 → 1,742, the cap raised by the same 107); scan and net geraete, 480; zuhause, person signal (#677); wish (#797); a module's wish and its stand (#1038); module aus (#1036); calendar, person invite and pending, aufgabe (#1234); 1,641: tell, automat and messen moved out (laib#1360, #1358, #1359), 2,081 → 1,635, the cap lowered by the same 446
# lease 1,300: set by the owner, mdopp, 2026-10-26, on #677 ("a+b"): the lease leaves the kernel
# as its own program (the llama template's policy proxy and GPU lease, ADR 0011, 0027), reversing
# 2026-10-17's "lease stays" (ADR 0005); 1,076 lines in the kernel, 1,154 with its own MCP client
# and atomic write
budget lease 1430 lease         # laib-lease: the policy proxy and the GPU lease (#677)
# updater 760: set on the move out of the kernel (ADR 0035, #1233): laib updates' registries, digests
# and labels from the kernel, the changelog from laib-haushalt, cosign's pre-check; 607 lines, plus a quarter
budget updater 760 updater      # laib-updater: the registries, changelogs and signatures of laib updates, ring 1 (ADR 0035)
# the shared leaves: what the kernel and the programs used to keep as copies, because a program
# may not import the kernel. A leaf imports nothing of laib; anyone may import it. Each: its size
# then, plus a quarter; owner, 2026-11-04, the cleanup train: shared by the programs instead of copies
budget atomicfile 115 atomicfile # the durable write (#148): the kernel's boxfs, laib-haushalt's and laib-lease's copies, 91
# trigger 220: ADR 0039 (owner 2026-12-06, the Operator's skills become Pflichten in the Agent Skills form, „Ja darfst
# du für die ganze Aktion“): a Pflicht's time, metadata.trigger — cron, takt, ereignis — and the minimum interval, read by
# the kernel when it lists a skill and by the Operator when it runs one, one parser for both; its size then, plus a quarter
budget trigger 220 trigger       # a Pflicht's time (ADR 0039)
# routinen 280: ADR 0039 §5 (owner 2026-12-06, „Ja darfst du für die ganze Aktion“): the Werkstatt's routines'
# runner, built into the Werkstatt's image — a routine's SKILL.md read and checked, its time by the leaf trigger,
# one card per slot on the Auftragsbrett; not the kernel's (Laib runs no routine and holds no board client).
# 252 lines at the move, plus a quarter
budget routinen 315 werkstatt/routinen
# c4 2,100: the owner, 2026-11-15 („Die sollten Teil der Dokumentation sein. Und die Aktualisierung Teil
# der Pipeline. Sie muss erfolgen!“): the generator of docs/C4.md, docs/SICHERHEIT.md and README.md's c4
# section, their --check and the judgment gate; it reads the kernel's types (internal/state) so the pages
# say what the code says, and nothing in laib imports it. 1,710 lines with its fixture, plus a quarter
budget c4 2100 scripts/c4      # the overview pages' generator and gate (scripts/c4.sh)

# the boundary: the Operator's code is not in the kernel's tree, and
# neither program imports the other
inside=$(grep -rlE '^package operator$' --include='*.go' cmd internal || true)
[ ! -d cmd/laib-operator ] || inside="$inside cmd/laib-operator"
[ -z "$inside" ] || { echo "Operator code inside the kernel's count: $inside"; bad=1; }
up=$(grep -rlE '"github.com/mdopp/laib/(internal|cmd)/' --include='*.go' operator 2>/dev/null || true)
[ -z "$up" ] || { echo "the Operator imports the kernel: $up"; bad=1; }
down=$(grep -rlE '"github.com/mdopp/laib/operator' --include='*.go' cmd internal || true)
[ -z "$down" ] || { echo "the kernel imports the Operator: $down"; bad=1; }
# a program that moved out of the kernel imports none of it, and the kernel
# imports none of them
for prog in stick frage automat directory mcpserver disk notify haushalt lease updater; do
  up=$(grep -rlE '"github.com/mdopp/laib/(internal|cmd)/' --include='*.go' "$prog" 2>/dev/null || true)
  [ -z "$up" ] || { echo "$prog imports the kernel: $up"; bad=1; }
  down=$(grep -rlE "\"github.com/mdopp/laib/$prog[/\"]" --include='*.go' cmd internal || true)
  [ -z "$down" ] || { echo "the kernel imports $prog: $down"; bad=1; }
done
down=$(grep -rlE '"github.com/mdopp/laib/scripts/' --include='*.go' cmd internal || true)
[ -z "$down" ] || { echo "the kernel imports the pages' generator: $down"; bad=1; }
# the Werkstatt's routines' runner imports of laib only the leaf trigger, and nothing imports it
up=$(grep -rhoE '"github.com/mdopp/laib/[^"]*"' --include='*.go' werkstatt/routinen | grep -v '"github.com/mdopp/laib/trigger"' || true)
[ -z "$up" ] || { echo "werkstatt/routinen imports more of laib than the leaf trigger: $up"; bad=1; }
down=$(grep -rlE '"github.com/mdopp/laib/werkstatt/routinen' --include='*.go' cmd internal operator || true)
[ -z "$down" ] || { echo "the kernel or the Operator imports the Werkstatt's routines: $down"; bad=1; }
for leaf in atomicfile trigger; do
  up=$(grep -rlE '"github.com/mdopp/laib/' --include='*.go' "$leaf" || true)
  [ -z "$up" ] || { echo "the leaf $leaf imports laib: $up"; bad=1; }
done
if [ -n "$diet" ]; then
  [ "$((kernel * 100))" -ge "$((kernelcap * 95))" ] || exit 3
fi

# inside the kernel: the box chores (ADR 0005 amendment #309) report and
# maintain; the trust kernel never depends on them. Only cmd/laib and other
# chores import a chore.
chores="diag registry pages"
for c in $chores; do
  users=$(grep -rlE "\"github.com/mdopp/laib/internal/$c\"" --include='*.go' internal | grep -vE "^internal/($(echo $chores | tr ' ' '|'))/" || true)
  [ -z "$users" ] || { echo "the trust kernel imports the chore $c: $users"; bad=1; }
done

if [ -n "$diet" ]; then
  echo "The kernel is at **$kernel of $kernelcap** production lines (\`scripts/loc.sh\`), 95 % or more."
  echo
  echo "What sits in the kernel but is not the trust kernel (ADR 0019 §2, ADR 0023 §2): candidates to move out, as the Operator (#268) and the programs (#309) did. Measured by the owner's maxim (#246): easier to maintain, nothing worse for the family. Squeezing lines is not a fix."
  echo
  echo "| Package | Lines | What it is |"
  echo "|---|---:|---|"
  for c in $chores; do echo "| \`internal/$c\` | $(lines internal/$c) | box chore |"; done
  echo "| \`cmd/laib\` | $(lines cmd/laib) | the small verbs; \`internal/hands\` (secret, token, operator) would structure them, not shrink the count (ADR 0005, #1047) |"
  echo
  echo "Crossing the cap means raising it in the same PR, with its reason in \`scripts/loc.sh\` and the owner's approval (#309)."
  echo
  echo "This issue is opened and updated by CI on main (\`scripts/kern-diaet.sh\`)."
  exit 0
fi
exit $bad
