package main

import (
	"testing"
	"time"
)

func TestPalpiteMantemCadastroQuandoHorarioPassaAConstarDaAgenda(t *testing.T) {
	now := time.Date(2026, 12, 28, 8, 0, 0, 0, zone)
	s := &Studio{Data: defaults(), dir: t.TempDir()}
	date := day(now)
	rev := func() string { return guessRevision(date, guessesForDay(s.Guesses, date)) }
	if e := s.saveGuessSheet(date, "LOOK 09:23 0784", rev(), now); e != nil {
		t.Fatal(e)
	}
	before := s.Guesses[0]
	s.Schedule = append(s.Schedule, Slot{"LOOK 09", "09:23", date, "Manual", ""})
	if e := s.saveGuessSheet(date, "LOOK 09:23 0784\n22", rev(), now.Add(time.Minute)); e != nil {
		t.Fatal(e)
	}
	if s.Guesses[0] != before {
		t.Fatal("Mudança automática da agenda alterou o cadastro de um palpite que não foi editado", before, s.Guesses[0])
	}
	// Um destino efetivamente alterado deve continuar recebendo novo cadastro.
	s.Schedule[0].Time = "09:25"
	if e := s.saveGuessSheet(date, "LOOK 09 0784", rev(), now.Add(2*time.Minute)); e != nil {
		t.Fatal(e)
	}
	if s.Guesses[0].PlacedAt == before.PlacedAt {
		t.Fatal("A troca real de destino não renovou o cadastro")
	}
}

func TestAgendaNovaNaoRessuscitaPalpiteRemovidoEmOutraJanela(t *testing.T) {
	now := time.Date(2026, 12, 28, 8, 0, 0, 0, zone)
	s := &Studio{Data: defaults(), dir: t.TempDir()}
	date := day(now)
	rev := func() string { return guessRevision(date, guessesForDay(s.Guesses, date)) }
	if e := s.saveGuessSheet(date, "LOOK 09:23 0784", rev(), now); e != nil {
		t.Fatal(e)
	}
	base := append([]Guess{}, s.Guesses...)
	oldRevision := rev()
	s.Schedule = append(s.Schedule, Slot{"LOOK 09", "09:23", date, "Manual", ""})
	if e := s.saveGuessSheet(date, "22", rev(), now.Add(time.Minute)); e != nil {
		t.Fatal(e)
	}
	if e := s.saveGuessSheetMerged(date, "LOOK 09:23 0784\n33", oldRevision, base, now.Add(2*time.Minute)); e != nil {
		t.Fatal(e)
	}
	if len(s.Guesses) != 2 || s.Guesses[0].Value != "22" || s.Guesses[1].Value != "33" {
		t.Fatal("A atualização da agenda anulou a exclusão da outra janela", s.Guesses)
	}
}
