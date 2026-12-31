package main

import (
	"testing"
	"time"
)

func conferirHorarioUnico(t *testing.T, s *Studio, now time.Time, want Slot) {
	t.Helper()
	var found []Slot
	for _, a := range s.agenda(now) {
		if a.key() == want.key() {
			found = append(found, a)
		}
	}
	if len(found) != 1 || found[0] != want {
		t.Fatalf("esperava só %v, encontrei %v", want, found)
	}
}

func TestAgendaMantemAnuncioSobAjusteManual(t *testing.T) {
	manual := Slot{"PPT", "09:27", "2026-12-28", "Manual", ""}
	canal := Slot{"PPT", "09:23", manual.Day, "Canal · " + handle, "AB_cd-12345"}
	atualizado := Slot{"PPT", "09:25", manual.Day, canal.Source, "ZX_cd-12345"}
	for _, tc := range []struct {
		nome  string
		ordem []Slot
	}{
		{"canal antes do ajuste", []Slot{canal, manual}},
		{"canal depois do ajuste", []Slot{manual, canal}},
	} {
		t.Run(tc.nome, func(t *testing.T) {
			s := &Studio{Data: defaults(), dir: t.TempDir()}
			for _, a := range tc.ordem {
				s.slot(a)
			}
			if !s.slot(atualizado) || s.slot(atualizado) ||
				s.slot(Slot{"PPT", "09:17", manual.Day, "Estimativa · histórico", ""}) {
				t.Fatal("a agenda deve guardar o último anúncio sem trocá-lo por uma estimativa")
			}
			conferirHorarioUnico(t, s, manual.start().AddDate(0, 0, -1), manual)
			if err := s.save(); err != nil {
				t.Fatal(err)
			}
			reaberto := &Studio{dir: s.dir, address: "127.0.0.1:18863"}
			if err := reaberto.load(); err != nil {
				t.Fatal(err)
			}
			conferirHorarioUnico(t, reaberto, manual.start(), manual)
			postAgenda(t, reaberto, manual.start(), Action{Op: "unslot", Focus: manual.key(), ExpectedSlot: &manual}, 200)
			conferirHorarioUnico(t, reaberto, manual.start(), atualizado)
			salvo := &Studio{dir: s.dir}
			if err := salvo.load(); err != nil {
				t.Fatal(err)
			}
			salvo.Results = []Result{{Slot: manual, Prize: 1, Number: "0123"}}
			conferirHorarioUnico(t, salvo, manual.start(), atualizado)
		})
	}
}

func TestAgendaResultadoNaoRecriaAjusteRemovido(t *testing.T) {
	manual := Slot{"EXTRA", "08:00", "2026-12-28", "Manual", ""}
	s := &Studio{Data: defaults()}
	s.Results = []Result{{Slot: manual, Prize: 1, Number: "0123"}}
	want := manual
	want.Source = "Resultado publicado"
	conferirHorarioUnico(t, s, manual.start(), want)
	if s.Results[0].Slot != manual {
		t.Fatal("a agenda alterou a origem do resultado")
	}
}
