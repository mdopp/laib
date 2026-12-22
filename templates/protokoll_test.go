package templates

import (
	"os"
	"regexp"
	"strings"
	"testing"
)

// What people write and say never reaches the box's journal (2026-12-22):
// signal-cli's daemon prints each message it receives unless it is told not
// to, Whisper logs each sentence it heard at its default level.
func TestMessagesAndSpeechStayOutOfTheJournal(t *testing.T) {
	read := func(p string) string {
		b, err := os.ReadFile(p)
		if err != nil {
			t.Fatal(err)
		}
		return string(b)
	}
	exec := regexp.MustCompile(`(?m)^Exec=(.*)$`).FindStringSubmatch(read("bote/bote-signal.container"))
	global, daemon, ok := strings.Cut(exec[1], " daemon ")
	if !ok || !strings.Contains(global+" ", " --scrub-log ") || !strings.Contains(daemon+" ", "--no-receive-stdout ") || strings.Contains(exec[1], " -v") {
		t.Errorf("signal-cli logs what it receives: %s", exec[1])
	}
	format := regexp.MustCompile(`(?m)^Environment="WYO_WHISPER_LOG_FORMAT=(.*)"$`).FindStringSubmatch(read("stimme/stimme-whisper.container"))
	if format == nil || strings.Contains(format[1], "message") || regexp.MustCompile(`(^|[^%])%([^%]|$)`).MatchString(strings.ReplaceAll(format[1], "%%", "")) {
		t.Errorf("Whisper logs what it hears: %q", format)
	}
	for _, name := range []string{"bote", "scan", "frage", "stimme"} {
		if !strings.Contains(read(name+"/laib.yml"), "\nprivate: approval") {
			t.Errorf("%s: its logs hold messages, letters, searches or speech: private: approval", name)
		}
	}
}
