package main

import (
	"testing"
	"time"
)

func TestDuplaDezMinutosDoInicioAoFim(t *testing.T) {
	rio := Slot{"COR", "21:30", "2026-12-28", "Canal", ""}
	look := Slot{"LOOK 21", "21:20", rio.Day, "Estimativa", ""}
	s := &Studio{Data: defaults(), mode: "auto"}
	s.slot(rio)
	s.slot(look)
	before := look.start().Add(-10 * time.Minute)
	if z := s.state(before.Add(-time.Millisecond)); z.Scene != "espera" || z.Next == nil || z.Next.Name != look.Name {
		t.Fatal("espera", z.Next)
	}
	for _, test := range []struct {
		at    time.Time
		stage string
	}{
		{before, "Preparação"}, {look.start().Add(-time.Millisecond), "Preparação"},
		{look.start(), "Apuração"}, {rio.start(), "Apuração"},
		{rio.start().Add(30*time.Minute - time.Millisecond), "Apuração"},
	} {
		z := s.state(test.at)
		if z.Focus == nil || z.Pair == nil || z.Stage != test.stage || !(z.Focus.Name == rio.Name && z.Pair.Name == look.Name || z.Focus.Name == look.Name && z.Pair.Name == rio.Name) {
			t.Errorf("%s: %v %v %s", test.at, z.Focus, z.Pair, z.Stage)
		}
	}
	if z := s.state(rio.start().Add(30 * time.Minute)); z.Scene != "espera" {
		t.Fatal("fim da dupla", z.Focus)
	}
}

func TestAtalhoRespeitaDuplaEmAndamento(t *testing.T) {
	s := &Studio{Data: defaults(), mode: "auto"}
	look := Slot{"LOOK 21", "21:20", "2026-12-28", "Canal", ""}
	s.setScene("espera", look.start().Add(-3*time.Minute))
	if z := s.state(look.start()); z.Mode != "espera" {
		t.Fatal("a segunda metade da dupla desfez o atalho", z.Mode)
	}
	if z := s.state(look.start().Add(110 * time.Minute)); z.Mode != "auto" || z.Focus == nil || z.Focus.Name != "LOOK 23" {
		t.Fatal("próxima preparação", z.Mode, z.Focus)
	}
}

func TestDuplaNaoIncluiRodadaManualSemRelacao(t *testing.T) {
	s := &Studio{Data: defaults(), mode: "auto"}
	extra := Slot{"EXTRA", "21:21", "2026-12-28", "Manual", ""}
	s.slot(extra)
	if z := s.state(extra.start().Add(-10 * time.Minute)); z.Focus == nil || z.Focus.Name != "EXTRA" || z.Pair != nil {
		t.Fatal(z.Focus, z.Pair)
	}
}
