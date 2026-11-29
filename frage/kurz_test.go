package frage

import (
	"bufio"
	"encoding/json"
	"net"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

// Ablauf L-81. Owner 2026-11-29: „Das Ding redet ohne Ende … Ein Ton, der sagt ‚ne, nicht verstanden‘,
// hätte gereicht.“ A command Frage cannot place, or a word or two that is no question, is not searched:
// from a satellite it is the tone alone (not counted as a wake nobody meant), typed it is „Nicht
// verstanden.“; a near name is said in at most eight words, never as a question HA would hand back to
// Frage alone; a real question is still searched, in one or two short sentences.
func TestAMissIsATonOrAFewWords(t *testing.T) {
	var searched, gated atomic.Int32
	searx := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		searched.Add(1)
		json.NewEncoder(w).Encode(map[string]any{"results": []Hit{{Title: "Igel", URL: "https://igel.example/", Content: "Ein Säugetier."}}})
	}))
	defer searx.Close()
	var summary string
	model := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var req struct{ Messages []map[string]string }
		json.NewDecoder(r.Body).Decode(&req)
		answer := "Ein Igel ist ein Säugetier."
		if req.Messages[0]["content"] == gatePrompt {
			gated.Add(1)
			answer = "Ja."
		} else {
			summary = req.Messages[0]["content"]
		}
		json.NewEncoder(w).Encode(map[string]any{"choices": []map[string]any{{"message": map[string]string{"content": answer}}}})
	}))
	defer model.Close()
	ha, announced := fakeHA(t)
	wakes, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer wakes.Close()
	signal := make(chan string, 4)
	go func() {
		for {
			conn, err := wakes.Accept()
			if err != nil {
				return
			}
			line, _ := bufio.NewReader(conn).ReadString('\n')
			signal <- line
			conn.Close()
		}
	}()
	c := Config{SearxURL: searx.URL, ModelURL: model.URL + "/v1", HAURL: ha, HAToken: "ha-tok", Tone: "/local/laib/falsch.wav", WakesAddr: wakes.Addr().String()}
	srv := httptest.NewServer(Handler(c))
	defer srv.Close()
	ask := func(q, system string) string {
		t.Helper()
		body, _ := json.Marshal(map[string]any{"model": "frage", "stream": false, "messages": []map[string]string{{"role": "system", "content": system}, {"role": "user", "content": q}}})
		resp, err := http.Post(srv.URL+"/api/chat", "application/json", strings.NewReader(string(body)))
		if err != nil {
			t.Fatal(err)
		}
		defer resp.Body.Close()
		var one struct {
			Message struct{ Content string } `json:"message"`
		}
		json.NewDecoder(resp.Body).Decode(&one)
		return one.Message.Content
	}
	geraete := "Antworte kurz, auf Deutsch, zum Vorlesen.\nGeräte: Sofalicht; Esszimmertischlicht; Esszimmerwandlicht\n"
	fromSatellite, typed := geraete+"Satellit: 0907c9dev", geraete+"Satellit: "

	for _, q := range []string{"Schalte Wohnzimmer nicht aus.", "Stopp!", "an"} {
		if said := ask(q, fromSatellite); said != "" {
			t.Errorf("%q from the satellite: %q, want the tone alone", q, said)
		}
		select {
		case b := <-announced:
			if b["device_id"] != "0907c9dev" || b["media_id"] != "/local/laib/falsch.wav" {
				t.Errorf("%q: the tone's announce: %v", q, b)
			}
		case <-time.After(5 * time.Second):
			t.Fatalf("%q: no tone on the satellite", q)
		}
		if said := ask(q, typed); said != notUnderstood {
			t.Errorf("%q typed: %q, want %q", q, said, notUnderstood)
		}
	}
	select {
	case l := <-signal:
		t.Errorf("a miss was counted as a wake nobody meant (%q)", l)
	case <-time.After(200 * time.Millisecond):
	}
	if searched.Load() != 0 || gated.Load() != 0 {
		t.Errorf("a miss reached the search (%d×) or the model (%d×)", searched.Load(), gated.Load())
	}
	if said := ask("Schalte Esszimmerlicht aus", fromSatellite); said != "Meinst du „Esszimmertischlicht“ oder „Esszimmerwandlicht“." {
		t.Errorf("a near name: %q", said)
	}
	if said := ask("Was ist ein Igel?", fromSatellite); said != "Ein Igel ist ein Säugetier." || searched.Load() != 1 {
		t.Errorf("a real question: %q, %d searches", said, searched.Load())
	}
	if !strings.Contains(summary, "in einem oder zwei kurzen Sätzen") {
		t.Errorf("the summary is not asked to be short: %q", summary)
	}
}
