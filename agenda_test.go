package main

import (
	"bytes"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"slices"
	"testing"
	"time"
)

func postAgenda(t *testing.T, s *Studio, now time.Time, a Action, want int) {
	t.Helper()
	before := slices.Clone(s.Schedule)
	payload, err := json.Marshal(a)
	if err != nil {
		t.Fatal(err)
	}
	r := httptest.NewRequest("POST", "http://"+s.address+"/api/action", bytes.NewReader(payload))
	r.Header.Set("Origin", "http://"+s.address)
	r.Header.Set("Content-Type", "application/json")
	w := httptest.NewRecorder()
	s.handleWithClock(w, r, func() time.Time { return now })
	if w.Code != want {
		t.Errorf("%s: HTTP %d, esperado %d", a.Op, w.Code, want)
	}
	if want == http.StatusConflict && !slices.Equal(s.Schedule, before) {
		t.Errorf("%s alterou a agenda mesmo após conflito: antes %v, depois %v", a.Op, before, s.Schedule)
	}
}

func TestAgendaPreservaEdicaoDeOutraJanela(t *testing.T) {
	now := time.Date(2026, 12, 28, 8, 0, 0, 0, zone)
	s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863"}
	post := func(a Action, want int) {
		t.Helper()
		postAgenda(t, s, now, a, want)
	}
	// A estimativa existe na agenda exibida mesmo sem registro em s.Schedule.
	estimate := Slot{Day: day(now), Name: "PT", Time: "14:20", Source: "Estimativa · histórico"}
	first := Slot{Day: day(now), Name: "PT", Time: "14:20", Source: "Manual"}
	second := Slot{Day: day(now), Name: "PT", Time: "14:35", Source: "Manual"}
	post(Action{Op: "slot", Slot: first, ExpectedSlot: &estimate}, 200)
	post(Action{Op: "slot", Slot: second, ExpectedSlot: &estimate}, 409)
	post(Action{Op: "slot", Slot: second, ExpectedSlot: &first}, 200)
	post(Action{Op: "slot", Slot: first, ExpectedSlot: &first}, 409)
	post(Action{Op: "unslot", Focus: first.key(), ExpectedSlot: &first}, 409)
	saved := &Studio{dir: s.dir}
	if err := saved.load(); err != nil || !slices.Equal(saved.Schedule, []Slot{second}) {
		t.Fatal("a última edição deve persistir", saved.Schedule, err)
	}
	post(Action{Op: "unslot", Focus: second.key(), ExpectedSlot: &second}, 200)
	post(Action{Op: "slot", Slot: first, ExpectedSlot: &second}, 409)

	// Uma rodada nova não pode substituir outra criada após a abertura da tela.
	extra := Slot{Day: day(now.AddDate(0, 0, 1)), Name: "EXTRA", Time: "10:00"}
	post(Action{Op: "slot", Slot: extra, ExpectedSlot: &Slot{}}, 200)
	extra.Time = "11:00"
	post(Action{Op: "slot", Slot: extra, ExpectedSlot: &Slot{}}, 409)
	post(Action{Op: "slot", Slot: extra}, 200)
	if len(s.Schedule) != 1 || s.Schedule[0].Time != extra.Time {
		t.Fatal("edição pelo painel antigo", s.Schedule)
	}
	post(Action{Op: "unslot", Focus: extra.key()}, 200)
	if len(s.Schedule) != 0 {
		t.Fatal("remoção pelo painel antigo", s.Schedule)
	}
}

func TestAgendaNormalizaHoraManual(t *testing.T) {
	now := time.Date(2026, 12, 28, 8, 0, 0, 0, zone)
	s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863"}
	slot := Slot{Day: day(now), Name: "EXTRA", Time: "9:20"}
	postAgenda(t, s, now, Action{Op: "slot", Slot: slot}, 200)
	if len(s.Schedule) != 1 || s.Schedule[0].Time != "09:20" {
		t.Fatal("horário fora do formato da agenda", s.Schedule)
	}
}

func TestAgendaRemocaoPreservaCanal(t *testing.T) {
	now := time.Date(2026, 12, 28, 8, 0, 0, 0, zone)
	s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863"}
	channel := Slot{Day: day(now), Name: "PPT", Time: "09:24", Source: "Canal", Video: "video"}
	s.Schedule = []Slot{channel}
	displayed := channel
	displayed.Video = ""
	manual := Slot{Day: day(now), Name: "PPT", Time: "09:35", Source: "Manual"}
	postAgenda(t, s, now, Action{Op: "slot", Slot: manual, ExpectedSlot: &displayed}, 200)
	postAgenda(t, s, now, Action{Op: "unslot", Focus: manual.key(), ExpectedSlot: &manual}, 200)
	if !slices.Equal(s.Schedule, []Slot{channel}) {
		t.Fatal("a remoção alterou o horário do canal", s.Schedule)
	}
}

func TestAgendaReverteAlteracaoNaoSalva(t *testing.T) {
	now := time.Date(2026, 12, 28, 8, 0, 0, 0, zone)
	current := Slot{Day: day(now), Name: "EXTRA", Time: "09:20", Source: "Manual"}
	other := Slot{Day: day(now), Name: "OUTRA", Time: "11:30", Source: "Manual"}
	for _, action := range []Action{
		{Op: "slot", Slot: Slot{Day: day(now), Name: "NOVA", Time: "10:00"}, ExpectedSlot: &Slot{}},
		{Op: "slot", Slot: Slot{Day: day(now), Name: current.Name, Time: "10:00"}, ExpectedSlot: &current},
		{Op: "unslot", Focus: current.key(), ExpectedSlot: &current},
	} {
		s := &Studio{Data: defaults(), dir: filepath.Join(t.TempDir(), "inexistente"), address: "127.0.0.1:18863"}
		s.Schedule = []Slot{current, other}
		postAgenda(t, s, now, action, 409)
	}
}
