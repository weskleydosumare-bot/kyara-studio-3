package main

import (
	"os"
	"path/filepath"
	"slices"
	"testing"
	"time"
)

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

func TestArchiveLookChecksAllSavedPositions(t *testing.T) {
	now := time.Date(2027, 1, 1, 0, 5, 0, 0, zone)
	batch := lookArchiveFixture(now)
	first := batch[0]
	conflict := first
	conflict.Number, conflict.Group = "9999", group("9999")
	invalid := first
	invalid.Prize = 8
	for name, saved := range map[string][]Result{
		"conflito no fim":    {first, conflict},
		"conflito no início": {conflict, first},
		"posição repetida":   {first, first},
		"posição inválida":   {invalid},
	} {
		t.Run(name, func(t *testing.T) {
			s := &Studio{dir: t.TempDir(), Data: defaults()}
			s.Results = slices.Clone(saved)
			if err := s.save(); err != nil {
				t.Fatal(err)
			}
			changed, err := s.archiveLook(batch, now)
			if err == nil || changed || !slices.Equal(s.Results, saved) {
				t.Fatal("recuperação aceitou uma rodada inconsistente no perfil", changed, err)
			}
			reopened := &Studio{dir: s.dir}
			if err := reopened.load(); err != nil || !slices.Equal(reopened.Results, saved) {
				t.Fatal("a recuperação recusada alterou o perfil em disco", err)
			}
		})
	}
}

func TestArchiveLookKeepsTodaySeparate(t *testing.T) {
	now := time.Date(2027, 1, 1, 23, 25, 0, 0, zone)
	s := &Studio{dir: t.TempDir(), Data: defaults(), mode: "auto"}
	batch := lookArchiveFixture(now)
	today := batch[0]
	today.Day, today.Number, today.Group = day(now), "9999", group("9999")
	today.Origin, today.At = "OCR", now.UnixMilli()
	s.Results = []Result{today}
	if changed, err := s.archiveLook(batch, now); err != nil || !changed || len(s.Results) != 8 {
		t.Fatal("mesma posição de hoje impediu a recuperação de ontem", changed, err)
	}
	state := s.state(now)
	if state.Focus == nil || state.Focus.key() != today.key() || state.Scene != "resultados" ||
		!slices.Equal(state.Results, []Result{today}) {
		t.Fatal("o arquivo de ontem interferiu no placar de hoje", state.Focus, state.Results)
	}
}
