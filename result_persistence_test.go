package main

import (
	"bytes"
	"encoding/json"
	"net/http/httptest"
	"os"
	"path/filepath"
	"slices"
	"testing"
	"time"
)

func TestResultadoReverteFalhaDeGravacao(t *testing.T) {
	now := time.Date(2026, 12, 28, 16, 0, 0, 0, zone)
	slot := Slot{"PT", "14:20", day(now), "Canal", ""}
	prize := func(position int, number string) Result {
		return Result{Slot: slot, Prize: position, Number: number, Group: group(number), Origin: "OCR"}
	}
	proposal := prize(6, "7280")
	savedNumber := "0100"
	for _, tc := range []struct {
		name    string
		action  Action
		number  string
		pending int
	}{
		{"publicar", Action{Op: "result", Focus: slot.key(), Result: prize(7, "893")}, "893", 2},
		{"corrigir", Action{Op: "result", Focus: slot.key(), Result: proposal, Replace: true, ExpectedNumber: &savedNumber}, "7280", 1},
		{"aceitar", Action{Op: "accept", Focus: slot.key(), Result: proposal}, "7280", 1},
		{"descartar", Action{Op: "discard", Focus: slot.key(), Result: proposal}, "0100", 1},
		{"leitura", Action{Result: prize(7, "893")}, "893", 2},
		{"divergência", Action{Result: prize(1, "4321")}, "1234", 3},
		{"reparo do OCR", Action{Result: proposal}, "7280", 1},
	} {
		t.Run(tc.name, func(t *testing.T) {
			s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863", token: "ensaio", status: map[string]string{}}
			s.Results = verificationFixture(slot)[:6]
			s.Results[5] = prize(6, "0100")
			s.Pending = []Review{{proposal, "Conferir soma"}, {prize(2, "5678"), "Outra leitura"}}
			s.conflict, s.last = "Conflito anterior", "Leitura anterior"
			if err := s.save(); err != nil {
				t.Fatal(err)
			}

			post := func(want int) {
				t.Helper()
				path := "/api/action"
				if tc.action.Op == "" {
					path = "/api/worker"
				}
				payload, err := json.Marshal(tc.action)
				if err != nil {
					t.Fatal(err)
				}
				r := httptest.NewRequest("POST", path, bytes.NewReader(payload))
				r.Header.Set("Content-Type", "application/json")
				r.Header.Set("Origin", "http://"+s.address)
				r.Header.Set("X-Kyara", s.token)
				w := httptest.NewRecorder()
				s.handleWithClock(w, r, func() time.Time { return now })
				if w.Code != want {
					t.Fatalf("HTTP %d, esperado %d", w.Code, want)
				}
				saved := &Studio{dir: s.dir}
				if err := saved.load(); err != nil {
					t.Fatal(err)
				}
				if !slices.Equal(s.Results, saved.Results) || !slices.Equal(s.Pending, saved.Pending) {
					t.Fatalf("painel e perfil divergiram após HTTP %d", w.Code)
				}
			}
			// Impede a escrita temporária, inclusive com permissões administrativas.
			blocker := filepath.Join(s.dir, "estudio.json.tmp")
			if err := os.Mkdir(blocker, 0700); err != nil {
				t.Fatal(err)
			}
			post(409)
			if s.conflict != "Conflito anterior" || s.last != "Leitura anterior" {
				t.Fatal("avisos alterados após a falha")
			}
			if err := os.Remove(blocker); err != nil {
				t.Fatal(err)
			}
			post(200)
			i := tc.action.Result.Prize - 1
			if len(s.Results) <= i || s.Results[i].Number != tc.number || len(s.Pending) != tc.pending {
				t.Fatal("a nova tentativa não foi gravada")
			}
		})
	}
}
