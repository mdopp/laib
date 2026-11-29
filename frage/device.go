package frage

import (
	"slices"
	"strings"
)

// A device command reaches Frage only when HA's intents missed it (#760:
// „Schalte Sofa-Licht aus“, the light is „Sofalicht“). Frage never switches
// (ADR 0015) and a search would shrug: it names the nearest of the devices in
// the prompt's line „Geräte: a; b“ (post-deploy), at most three, and nothing
// else (owner 2026-11-29: „Das Ding redet ohne Ende“). It never repeats what
// it heard, and it asks without a question mark: Home Assistant would keep
// the satellite listening and hand the answer to Frage alone
// (assist_pipeline: continue_conversation_agent), never to its own intents, so
// „Sofalicht aus“ said then could not switch.
const (
	verbs     = " schalte schalt mach mache stell stelle dreh drehe dimm dimme öffne schließe fahr fahre aktiviere deaktiviere "
	particles = " an aus ein ab auf zu hoch runter "
	questions = " was wer wie wo wann warum wieso welche welcher welches ist sind gibt hast kannst "
	fillers   = " bitte mal doch den die das der dem des einen eine mein meine in im am "
)

// notUnderstood is the whole answer to a miss without a near name: a satellite plays the tone instead (frage.go)
const notUnderstood = "Nicht verstanden."

func in(list, w string) bool { return strings.Contains(list, " "+strings.ToLower(w)+" ") }

// key: „Sofa-Licht“, „Sofa Licht“ and „Sofalicht“ are one
func key(s string) string { return strings.NewReplacer(" ", "", "-", "").Replace(strings.ToLower(s)) }

func words(s string) []string {
	return strings.FieldsFunc(s, func(r rune) bool { return strings.ContainsRune(" .,!?;:„“\"", r) })
}

// device is the answer to a missed device command; ok is false for anything else.
func device(q, system string) (answer string, ok bool) {
	// the command is the first sentence: „Schalte Esszimmerlicht aus. Ach, das ist auch nur …“ (2026-11-29)
	if first, _, cut := strings.Cut(q, ". "); cut && command(words(first)) {
		q = first
	}
	ws := words(q)
	list, found := promptLine(system, "Geräte")
	names := []string{}
	for _, n := range strings.Split(list, ";") {
		if n = strings.TrimSpace(n); found && n != "" {
			names = append(names, n)
		}
	}
	if !command(ws) {
		return "", false
	}
	obj := slices.DeleteFunc(slices.Clone(ws), func(w string) bool { return in(fillers, w) || in(verbs, w) || in(particles, w) })
	heard, near := key(strings.Join(obj, " ")), []string{}
	for _, n := range names {
		// every word of the name in what was heard, one letter apart (Whisper's „Sofa-Dicht“), or its start
		// and its end („Esszimmerlicht“: „Esszimmertischlicht“, „Esszimmerwandlicht“)
		if heard != "" && len(near) < 3 && (contains(heard, n) || oneOff(heard, key(n)) || ends(heard, key(n))) {
			near = append(near, "„"+n+"“")
		}
	}
	switch len(near) {
	case 0:
		return notUnderstood, true
	case 1:
		return "Meinst du " + near[0] + ".", true
	}
	return "Meinst du " + strings.Join(near[:len(near)-1], ", ") + " oder " + near[len(near)-1] + ".", true
}

// command: shaped like a device command, „Schalte …“, „… aus“, or a bare „aus“
func command(ws []string) bool {
	if len(ws) == 1 {
		return in(particles, ws[0])
	}
	return len(ws) >= 2 && (in(verbs, ws[0]) || in(particles, ws[len(ws)-1]) && !in(questions, ws[0]))
}

// question: „Was ist …“, „Ist das Licht an?“
func question(q string) bool {
	ws := words(q)
	return strings.HasSuffix(strings.TrimSpace(q), "?") || len(ws) > 0 && in(questions, ws[0])
}

// promptLine is the line „name: …“ of HA's prompt (post-deploy's FRAGE_PROMPT), and whether it is there.
func promptLine(system, name string) (string, bool) {
	_, v, ok := strings.Cut(system, "\n"+name+":")
	v, _, _ = strings.Cut(v, "\n")
	return strings.TrimSpace(v), ok
}

func contains(heard, name string) bool {
	return !slices.ContainsFunc(strings.Fields(name), func(w string) bool { return !strings.Contains(heard, key(w)) })
}

// oneOff: the same length, one letter apart
func oneOff(a, b string) bool {
	x, y, diff := []rune(a), []rune(b), 0
	for i := 0; len(x) == len(y) && i < len(x); i++ {
		if x[i] != y[i] {
			diff++
		}
	}
	return len(x) == len(y) && len(x) > 3 && diff == 1
}

// ends: the name is longer and begins and ends with what was heard, split somewhere, both parts four letters or more
func ends(heard, name string) bool {
	h, n := []rune(heard), []rune(name)
	for i := 4; i <= len(h)-4 && len(n) > len(h); i++ {
		if strings.HasPrefix(name, string(h[:i])) && strings.HasSuffix(name, string(h[i:])) {
			return true
		}
	}
	return false
}
