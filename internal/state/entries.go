package state

import (
	"encoding/json"
	"errors"
	"fmt"
	"maps"
	"math"
	"regexp"
	"slices"
	"strings"
	"unicode"
)

var (
	entryNameRe = regexp.MustCompile(`^[a-z0-9][a-z0-9._-]{0,62}$`)
	notKeyRe    = regexp.MustCompile(`[^A-Z0-9]`)
	entryPathRe = regexp.MustCompile(`^[A-Za-z0-9_][A-Za-z0-9._+-]*(/[A-Za-z0-9_][A-Za-z0-9._+-]*)*$`) // no .., no leading /
)

// Plain is a value that stays one word or list wherever a unit puts it: no
// quote, =, %, $ or backslash, and no word that reads as an option.
var Plain = regexp.MustCompile(`^(?:[\p{L}\p{N}_.,:;+/()][\p{L}\p{N}_.,:;+/()-]*(?: |$))*$`)

// EntryKey is the values.yml key of the entry named name under prefix.
func EntryKey(prefix, name string) string {
	return prefix + notKeyRe.ReplaceAllString(strings.ToUpper(name), "_")
}

// Entry: the prefix and rules key falls under in the contract (ADR 0041),
// and the value as a JSON object (nil when it is none); "" when key is no
// entry's.
func (c Contract) Entry(key, value string) (string, Entries, map[string]any) {
	for prefix, e := range c.Entries {
		if strings.HasPrefix(key, prefix) {
			var obj map[string]any
			json.Unmarshal([]byte(value), &obj)
			return prefix, e, obj
		}
	}
	return "", Entries{}, nil
}

// checkEntries: every entry set is a JSON object of the fields its
// template knows, each of its kind, the required ones there, a number not
// below its least, under the key its name makes (ADR 0041). The words are
// the reason `laib propose` gives when it refuses one.
func (svc *Service) checkEntries() error {
	var errs []error
	for _, key := range slices.Sorted(maps.Keys(svc.Values)) {
		v := svc.Values[key].Literal
		prefix, e, obj := svc.Contract.Entry(key, v)
		if prefix == "" || strings.TrimSpace(v) == "" {
			continue
		}
		bad := func(format string, a ...any) {
			errs = append(errs, fmt.Errorf("services/%s/values.yml %s: "+format, append([]any{svc.Name, key}, a...)...))
		}
		if obj == nil {
			bad(`ist kein JSON-Objekt {"feld": wert, …} auf einer Zeile`)
			continue
		}
		for _, f := range slices.Sorted(maps.Keys(obj)) {
			kind, ok := e.Fields[f]
			n, num := obj[f].(float64)
			switch {
			case !ok:
				bad("das Feld %s kennt die Vorlage nicht (sie kennt %s)", f, strings.Join(slices.Sorted(maps.Keys(e.Fields)), ", "))
			case !slices.ContainsFunc(strings.Split(kind, "|"), func(k string) bool { return fits(k, obj[f]) }):
				bad("%s muss %s sein, nicht %v", f, kind, obj[f])
			case num && n < e.Min[f]:
				bad("%s ist %v, mindestens %v", f, n, e.Min[f])
			}
		}
		for _, f := range e.Required {
			if _, ok := obj[f]; !ok {
				bad("es fehlt %s", f)
			}
		}
		if name, _ := obj[e.Name].(string); name != "" && key != EntryKey(prefix, name) {
			bad("%s %s gehört unter den Schlüssel %s", e.Name, name, EntryKey(prefix, name))
		}
	}
	return errors.Join(errs...)
}

// fits: v is of the kind an entry's field names, or the word it names (auto).
func fits(kind string, v any) bool {
	s, text := v.(string)
	n, num := v.(float64)
	_, yes := v.(bool)
	ok, known := map[string]bool{
		"text": text && s != "" && !strings.ContainsFunc(s, unicode.IsControl), "pfad": text && entryPathRe.MatchString(s),
		"name": text && entryNameRe.MatchString(s), "zahl": num && n == math.Trunc(n), "ja/nein": yes,
	}[kind]
	return ok || !known && text && s == kind
}
