package envelope

import (
	"bytes"
	"encoding/base64"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

// The owner, 2026-12-19: „Laib muss Bilder lesen lernen“. answer gives a
// file that is not UTF-8 as base64 of its raw bytes, cut at MaxRead raw
// bytes; text as text (redacted by Read), also when the cut splits its last
// rune; a folder as its entries, one level, at most MaxEntries.
func TestAnswerPictureTextAndFolder(t *testing.T) {
	dir := t.TempDir()
	root, err := os.OpenRoot(dir)
	if err != nil {
		t.Fatal(err)
	}
	defer root.Close()
	put := func(name string, b []byte) { os.WriteFile(filepath.Join(dir, name), b, 0o644) }
	jpeg := append([]byte{0xff, 0xd8, 0xff, 0xe0}, bytes.Repeat([]byte{0x80, 0x00}, 50)...)
	put("a.jpg", jpeg)
	put("a.txt", []byte("Küche\n"))
	put("cut.txt", []byte("a"+strings.Repeat("ü", MaxRead))) // the cut falls inside an ü
	edge := bytes.Repeat([]byte("a"), MaxRead+1)
	edge[MaxRead-4] = 0xff // the one bad byte just before the three a split rune may leave
	put("edge.bin", edge)
	big := bytes.Repeat(jpeg, MaxRead/len(jpeg)+2)
	put("big.jpg", big)

	ans, text, err := answer(root, "a.jpg", "/x/a.jpg")
	got, _ := base64.StdEncoding.DecodeString(fmt.Sprint(ans["content"]))
	if err != nil || text || ans["encoding"] != "base64" || !bytes.Equal(got, jpeg) || ans["size"] != len(jpeg) || ans["truncated"] != false || ans["path"] != "/x/a.jpg" {
		t.Fatalf("a picture: text %v, %v, %v", text, err, ans)
	}
	ans, text, _ = answer(root, "big.jpg", "big")
	got, _ = base64.StdEncoding.DecodeString(fmt.Sprint(ans["content"]))
	if text || ans["truncated"] != true || ans["size"] != len(big) || !bytes.Equal(got, big[:MaxRead]) {
		t.Fatalf("a big picture: %d raw bytes, truncated %v, size %v", len(got), ans["truncated"], ans["size"])
	}
	if ans, text, _ = answer(root, "a.txt", "t"); !text || ans["content"] != "Küche\n" || ans["encoding"] != nil {
		t.Fatalf("text: %v %v", text, ans)
	}
	if ans, text, _ = answer(root, "cut.txt", "c"); !text || ans["truncated"] != true {
		t.Fatalf("cut text became binary: %v", ans["encoding"])
	}
	if _, text, _ = answer(root, "edge.bin", "e"); text {
		t.Fatal("a bad byte four before the cut was taken for a split rune")
	}
	if _, _, err := answer(root, "fehlt.jpg", "f"); err == nil {
		t.Fatal("a missing file answered")
	}

	os.MkdirAll(filepath.Join(dir, "raum", "tief"), 0o755)
	os.WriteFile(filepath.Join(dir, "raum", "1.jpg"), []byte("abc"), 0o644)
	ans, text, err = answer(root, "raum", "/x/raum")
	ents, _ := ans["entries"].([]map[string]any)
	if err != nil || text || len(ents) != 2 || ans["truncated"] != false || ans["path"] != "/x/raum" {
		t.Fatalf("a folder: %v %v", err, ans)
	}
	for _, e := range ents {
		want := map[string]any{"1.jpg": []any{int64(3), false}, "tief": []any{nil, true}}[e["name"].(string)].([]any)
		if e["dir"] != want[1] || (want[0] != nil && e["size"] != want[0]) || e["mtime"] == "" {
			t.Errorf("entry %v", e)
		}
	}
	for n, trunc := range map[int]bool{MaxEntries: false, MaxEntries + 1: true} {
		d := fmt.Sprint("viele", n)
		os.MkdirAll(filepath.Join(dir, d), 0o755)
		for i := range n {
			os.WriteFile(filepath.Join(dir, d, fmt.Sprint(i)), nil, 0o644)
		}
		ans, _, _ := answer(root, d, d)
		if l := len(ans["entries"].([]map[string]any)); l != min(n, MaxEntries) || ans["truncated"] != trunc {
			t.Errorf("%d entries: %d listed, truncated %v", n, l, ans["truncated"])
		}
	}
}
