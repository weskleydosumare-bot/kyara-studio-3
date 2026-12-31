package main

import (
	"encoding/json"
	"net/http/httptest"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"time"
)

func TestYesterdayIsReadOnlyAndSeparateFromToday(t *testing.T) {
	now := time.Now().In(zone)
	s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863", password: "privado", status: map[string]string{}}
	s.Results = lookArchiveFixture(now)
	s.Results[0].Video = "privado"
	s.Results = append(s.Results, Result{Slot: Slot{"PT", "00:00", day(now), "Manual", ""}, Prize: 1, Number: "0044", Group: 11})
	req := httptest.NewRequest("GET", "http://"+s.address+"/api/resultados/ontem", nil)
	w := httptest.NewRecorder()
	s.routes().ServeHTTP(w, req)
	var archive archivedDay
	if w.Code != 200 || json.Unmarshal(w.Body.Bytes(), &archive) != nil || len(archive.Results) != 7 ||
		archive.Day != day(now.AddDate(0, 0, -1)) || strings.Contains(w.Body.String(), "privado") {
		t.Fatal("consulta misturou datas ou incluiu dados internos")
	}
	if today := s.state(now); len(today.Results) != 1 || today.Results[0].Number != "0044" || len(s.Results) != 8 {
		t.Fatal("a consulta alterou o placar ou o arquivo")
	}
	// Ainda é 31 de dezembro em Brasília.
	boundary := time.Date(2027, 1, 1, 2, 59, 0, 0, time.UTC)
	if s.previousDay(boundary).Day != "2026-12-30" || s.previousDay(boundary.Add(time.Minute)).Day != "2026-12-31" {
		t.Fatal("virada de ano fora do horário de Brasília")
	}
}

func TestPanelResultChecksReviewedNumber(t *testing.T) {
	s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863", status: map[string]string{}}
	slot := Slot{"PT", "00:00", day(time.Now()), "Manual", ""}
	s.Schedule = []Slot{slot}
	s.Results = []Result{{Slot: slot, Prize: 1, Number: "0044", Group: 11}}
	s.Pending = []Review{{Result: Result{Slot: slot, Prize: 1, Number: "0100"}}}
	old := "0053"
	change := Action{Op: "result", Replace: true, Focus: slot.key(), ExpectedNumber: &old, Result: Result{Prize: 1, Number: "0093"}}
	postPanelAction(t, s, change, 409)
	postPanelAction(t, s, Action{Op: "accept", Focus: slot.key(), Result: Result{Prize: 1, Number: "0123"}}, 409)
	if s.Results[0].Number != "0044" || len(s.Pending) != 1 {
		t.Fatal("uma revisão desatualizada substituiu o número")
	}
	old = "0044"
	postPanelAction(t, s, change, 200)
	reopened := &Studio{dir: s.dir}
	if reopened.load() != nil || len(reopened.Pending) != 0 || len(reopened.Results) != 1 || reopened.Results[0].Number != "0093" {
		t.Fatal("correção não persistida")
	}
}

func TestPanelResultRejectsFailedWrite(t *testing.T) {
	for _, op := range []string{"result", "accept", "discard"} {
		t.Run(op, func(t *testing.T) {
			s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863", status: map[string]string{}}
			slot := Slot{"PT", "00:00", day(time.Now()), "Manual", ""}
			s.Schedule = []Slot{slot}
			saved := Result{Slot: slot, Prize: 1, Number: "0044", Group: 11, Origin: "OCR"}
			s.Results = []Result{saved}
			pending := Review{Result: Result{Slot: slot, Prize: 1, Number: "0053"}, Note: "Conferir"}
			s.Pending = []Review{pending, {Result: Result{Slot: slot, Prize: 2, Number: "0191"}}}
			before := slices.Clone(s.Pending)
			s.conflict = "Conferência pendente"
			if err := os.Mkdir(filepath.Join(s.dir, "estudio.json.tmp"), 0700); err != nil {
				t.Fatal(err)
			}
			postPanelAction(t, s, Action{Op: op, Replace: true, Focus: slot.key(), Result: pending.Result}, 409)
			if !slices.Equal(s.Results, []Result{saved}) || !slices.Equal(s.Pending, before) || s.conflict != "Conferência pendente" {
				t.Fatal("gravação recusada alterou o placar ou as pendências")
			}
		})
	}
}
