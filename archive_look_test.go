package main

import (
	"bytes"
	"encoding/json"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"
	"time"
)

func TestArchiveLookWaitsForLiveToEnd(t *testing.T) {
	s, now := recoveryFixture(t)
	s.captureID = "captura"
	post := func(a Action, want int) []byte {
		t.Helper()
		b, err := json.Marshal(a)
		if err != nil {
			t.Fatal(err)
		}
		r := httptest.NewRequest("POST", "/api/worker", bytes.NewReader(b))
		r.Header.Set("Content-Type", "application/json")
		r.Header.Set("X-Kyara", s.token)
		w := httptest.NewRecorder()
		s.handleWithClock(w, r, func() time.Time { return now })
		if w.Code != want {
			t.Errorf("ação %q: HTTP %d, esperado %d", a.Key, w.Code, want)
		}
		return w.Body.Bytes()
	}
	checkPreview := func(want string) {
		t.Helper()
		var state map[string]any
		if err := json.Unmarshal(post(Action{}, 200), &state); err != nil {
			t.Fatal(err)
		}
		if state["previewID"] != want {
			t.Errorf("prévia informada ao motor: %v, esperado %q", state["previewID"], want)
		}
	}

	// A captura pode começar depois que o motor iniciou a consulta ao portal.
	checkPreview("")
	batch := Action{Key: "archiveLook", Archive: lookArchiveFixture(now), Ack: true}
	const preview = "0123456789abcdef0123456789abcdef"
	post(Action{Key: "youtube", CaptureID: s.captureID, Reader: handle, PreviewID: preview, LiveVideo: "AB_cd-12345", Ack: true}, 204)
	checkPreview(preview)
	post(batch, 409)
	if _, touched := s.status["archiveLook"]; touched || len(s.Results) != 0 {
		t.Error("arquivo alterou a central durante a captura")
	}
	post(Action{Key: "youtube", CaptureID: s.captureID, ReleaseLive: true, Ack: true}, 204)
	checkPreview("")
	post(batch, 204)
	if len(s.Results) != 7 {
		t.Fatal("arquivo não foi retomado ao fim da live")
	}
}

func lookArchiveFixture(now time.Time) []Result {
	slot := Slot{"LOOK 23", "23:20", day(now.AddDate(0, 0, -1)), "Portal · Loterias", ""}
	numbers := []string{"1234", "2345", "3456", "4567", "5678", "7280", "893"}
	batch := make([]Result, 0, 7)
	for i, number := range numbers {
		batch = append(batch, Result{Slot: slot, Prize: i + 1, Number: number,
			Group: group(number), Origin: "LOOK · Loterias · arquivo"})
	}
	return batch
}

func TestArchiveLookYesterdayCompleteIdempotent(t *testing.T) {
	now := time.Date(2026, 12, 31, 4, 0, 0, 0, zone)
	s := &Studio{dir: t.TempDir(), Data: defaults()}
	batch := lookArchiveFixture(now)
	s.Results = []Result{{Slot: batch[0].Slot, Prize: 1, Number: batch[0].Number,
		Group: batch[0].Group, Origin: "OCR", At: now.Add(-24 * time.Hour).UnixMilli()}}
	if changed, err := s.archiveLook(batch, now); err != nil || !changed || len(s.Results) != 7 ||
		s.Results[0].Origin != "OCR" || s.Results[1].FirstAt != batch[0].start().UnixMilli() {
		t.Fatal("arquivo não completou as lacunas", changed, err, s.Results)
	}
	if changed, err := s.archiveLook(batch, now); err != nil || changed || len(s.Results) != 7 {
		t.Fatal("arquivo não foi idempotente", changed, err)
	}
	if _, err := os.Stat(filepath.Join(s.dir, "estudio.json")); err != nil {
		t.Fatal("arquivo não persistido", err)
	}
	d := verifyResultDay(now, batch[0].Day, []Slot{batch[0].Slot}, s.Results)
	if d.Complete != 1 || d.Missing != 0 || len(d.Issues) != 0 {
		t.Fatal("fechamento inconsistente", d)
	}
}

func TestArchiveLookRejectsBadOrConflictingTableAtomically(t *testing.T) {
	now := time.Date(2026, 12, 31, 4, 0, 0, 0, zone)
	for name, alter := range map[string]func([]Result){
		"dia atual": func(b []Result) {
			for i := range b {
				b[i].Day = day(now)
			}
		},
		"fonte": func(b []Result) {
			for i := range b {
				b[i].Origin = "OCR"
			}
		},
		"sexto":     func(b []Result) { b[5].Number = "7281"; b[5].Group = group("7281") },
		"setimo":    func(b []Result) { b[6].Number = "892"; b[6].Group = group("892") },
		"duplicado": func(b []Result) { b[6].Prize = 6 },
	} {
		t.Run(name, func(t *testing.T) {
			s := &Studio{dir: t.TempDir(), Data: defaults()}
			batch := lookArchiveFixture(now)
			alter(batch)
			if changed, err := s.archiveLook(batch, now); err == nil || changed || len(s.Results) != 0 {
				t.Fatal("tabela inválida aceita", changed, err)
			}
		})
	}
	s := &Studio{dir: t.TempDir(), Data: defaults()}
	batch := lookArchiveFixture(now)
	s.Results = []Result{{Slot: batch[0].Slot, Prize: 1, Number: "9999", Group: group("9999")}}
	if changed, err := s.archiveLook(batch, now); err == nil || changed || len(s.Results) != 1 {
		t.Fatal("conflito sobrescrito", changed, err)
	}
	s.dir = filepath.Join(t.TempDir(), "inexistente")
	s.Results = nil
	if changed, err := s.archiveLook(batch, now); err == nil || changed || len(s.Results) != 0 {
		t.Fatal("falha de gravação não revertida", changed, err)
	}
}
