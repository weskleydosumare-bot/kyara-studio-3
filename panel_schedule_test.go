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

func scheduleRequest(s *Studio, now time.Time, a Action) *httptest.ResponseRecorder {
	body, err := json.Marshal(a)
	if err != nil {
		panic(err)
	}
	origin := "http://" + s.address
	req := httptest.NewRequest("POST", origin+"/api/action", bytes.NewReader(body))
	req.Header.Set("Origin", origin)
	req.Header.Set("Content-Type", "application/json")
	w := httptest.NewRecorder()
	s.handleWithClock(w, req, func() time.Time { return now })
	return w
}

func TestPanelScheduleRemovedAdjustmentKeepsPublishedRound(t *testing.T) {
	now := time.Date(2027, 1, 2, 10, 0, 0, 0, zone)
	extra := Slot{"EXTRA", "09:40", day(now), "Manual", ""}
	s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863"}
	s.Schedule = []Slot{extra}
	s.Results = []Result{{Slot: extra, Prize: 1, Number: "0044", Group: 11}}
	remove := Action{Op: "unslot", Focus: extra.key(), ExpectedSlot: &extra}
	if w := scheduleRequest(s, now, remove); w.Code != 200 || len(s.Schedule) != 0 {
		t.Fatal("ajuste não removido", w.Code)
	}
	current := s.state(now)
	if !slices.ContainsFunc(current.Schedule, func(slot Slot) bool {
		return slot.key() == extra.key() && slot.Source == "Resultado publicado"
	}) || len(current.Results) != 1 || current.Results[0].Slot != extra {
		t.Fatal("a agenda deve distinguir uma publicação existente de um ajuste removível")
	}
	if w := scheduleRequest(s, now, remove); w.Code != 409 {
		t.Fatal("a mesma revisão removida foi aceita duas vezes", w.Code)
	}
}

func TestPanelScheduleReplansTemporaryScene(t *testing.T) {
	// Às 23:50 em Brasília, o primeiro horário da grade de amanhã é 07:20.
	now := time.Date(2027, 1, 1, 2, 50, 0, 0, time.UTC)
	extra := Slot{"EXTRA", "00:20", "2027-01-01", "Manual", ""}
	for _, mode := range []string{"espera", "resultados"} {
		t.Run(mode, func(t *testing.T) {
			s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863"}
			s.setScene(mode, now.In(zone))
			original := s.autoAt
			save := Action{Op: "slot", Slot: extra}
			if w := scheduleRequest(s, now, save); w.Code != 200 || !s.autoAt.Equal(extra.start().Add(-roundPreparation)) {
				t.Fatal("a próxima preparação não acompanhou a inclusão", w.Code, s.autoAt)
			}
			if w := scheduleRequest(s, now, Action{Op: "unslot", Focus: extra.key()}); w.Code != 200 || !s.autoAt.Equal(original) {
				t.Fatal("a remoção não restaurou a próxima preparação", w.Code, s.autoAt)
			}
			if w := scheduleRequest(s, now, save); w.Code != 200 {
				t.Fatal("nova inclusão recusada", w.Code)
			}
			prepare := extra.start().Add(-roundPreparation)
			if got := s.state(prepare.Add(-time.Second)).Mode; got != mode {
				t.Fatal("atalho encerrado antes da preparação", got)
			}
			if got := s.state(prepare); got.Mode != "auto" || got.Focus == nil || got.Focus.key() != extra.key() {
				t.Fatal("o atalho bloqueou a preparação da nova rodada", got.Mode, got.Focus)
			}
		})
	}
}

func TestPanelScheduleConcurrentChanges(t *testing.T) {
	now := time.Date(2027, 1, 1, 2, 50, 0, 0, time.UTC)
	s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863"}
	s.Schedule = []Slot{{"PT", "14:20", "2026-12-31", "Canal", "novo"}}
	expected := s.Schedule[0]
	expected.Video = "anterior"
	responses := make(chan int, 2)
	for _, hour := range []string{"14:22", "14:25"} {
		change := Action{Op: "slot", ExpectedSlot: &expected, Slot: Slot{Name: " pt ", Day: expected.Day, Time: hour}}
		go func() {
			responses <- scheduleRequest(s, now, change).Code
		}()
	}
	codes := []int{<-responses, <-responses}
	slices.Sort(codes)
	if !slices.Equal(codes, []int{200, 409}) || len(s.Schedule) != 1 || s.Schedule[0].Source != "Manual" || s.Schedule[0].Video != "" {
		t.Fatal("duas alterações simultâneas da mesma rodada", codes, s.Schedule)
	}
	winner := s.Schedule[0]
	remove := Action{Op: "unslot", Focus: expected.key(), ExpectedSlot: &expected}
	if w := scheduleRequest(s, now, remove); w.Code != 409 || !slices.Equal(s.Schedule, []Slot{winner}) {
		t.Fatal("remoção obsoleta afetou o horário salvo", w.Code, s.Schedule)
	}
	reopened := &Studio{dir: s.dir}
	if err := reopened.load(); err != nil || !slices.Equal(reopened.Schedule, []Slot{winner}) {
		t.Fatal("a alteração aceita diverge do arquivo", err, reopened.Schedule)
	}
}

func TestPanelScheduleChecksEffectiveSlot(t *testing.T) {
	now := time.Date(2027, 1, 1, 2, 50, 0, 0, time.UTC)
	s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863"}
	manual := Slot{"PT", "14:25", "2026-12-31", "Manual", ""}
	expected := Slot{"PT", "14:20", manual.Day, "Estimativa · histórico", ""}
	change := Action{Op: "slot", Slot: manual, ExpectedSlot: &expected}
	for _, stale := range []Slot{
		{Name: "PT", Day: manual.Day},
		{"PT", "14:20", manual.Day, "Manual", ""},
		{"PT", "14:25", manual.Day, expected.Source, ""},
		{"PT", "14:20", "2027-01-01", expected.Source, ""},
		{"PTV", "14:20", manual.Day, expected.Source, ""},
	} {
		request := change
		request.ExpectedSlot = &stale
		if w := scheduleRequest(s, now, request); w.Code != 409 || len(s.Schedule) != 0 {
			t.Fatal("a grade estimada foi substituída com dados desatualizados", stale, w.Code)
		}
	}
	if w := scheduleRequest(s, now, change); w.Code != 200 || !slices.Equal(s.Schedule, []Slot{manual}) {
		t.Fatal("alteração da estimativa recusada", w.Code, s.Schedule)
	}
	remove := Action{Op: "unslot", Focus: manual.key(), ExpectedSlot: &manual}
	if w := scheduleRequest(s, now, remove); w.Code != 200 || len(s.Schedule) != 0 {
		t.Fatal("remoção do ajuste recusada", w.Code, s.Schedule)
	}
	if w := scheduleRequest(s, now, remove); w.Code != 409 {
		t.Fatal("a estimativa restaurada passou por ajuste manual", w.Code)
	}
}

func TestPanelScheduleValidatesLocalDayAndHour(t *testing.T) {
	now := time.Date(2027, 1, 1, 2, 59, 0, 0, time.UTC)
	s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863"}
	for _, slot := range []Slot{
		{Name: "NOVA", Day: "2026-12-31", Time: "9:15"},
		{Name: "NOVA", Day: "2026-12-31", Time: "24:00"},
		{Name: "NOVA", Day: "2026-12-31", Time: "13:60"},
		{Name: "NOVA", Day: "2026-12-30", Time: "13:30"},
		{Name: "NOVA", Day: "2027-01-02", Time: "13:30"},
	} {
		if w := scheduleRequest(s, now, Action{Op: "slot", Slot: slot}); w.Code != 409 {
			t.Fatal("data ou horário inválido aceito", slot, w.Code)
		}
	}
	slot := Slot{"NOVA", "23:59", "2026-12-31", "Manual", ""}
	create := Action{Op: "slot", Slot: slot, ExpectedSlot: &Slot{Name: slot.Name, Day: slot.Day}}
	if w := scheduleRequest(s, now, create); w.Code != 200 {
		t.Fatal("nova rodada recusada", w.Code)
	}
	if w := scheduleRequest(s, now, create); w.Code != 409 {
		t.Fatal("inclusão concorrente aceita", w.Code)
	}
	remove := Action{Op: "unslot", Focus: slot.key()}
	if w := scheduleRequest(s, now.Add(time.Minute), remove); w.Code != 409 || !slices.Equal(s.Schedule, []Slot{slot}) {
		t.Fatal("a virada do dia permitiu remover a rodada de ontem", w.Code)
	}
}

func TestPanelScheduleRollsBackFailedSave(t *testing.T) {
	today := day(time.Now())
	initial := []Slot{{"PT", "14:25", today, "Manual", ""}, {"PTV", "16:22", today, "Canal", "video"}}
	for name, action := range map[string]Action{
		"incluir": {Op: "slot", Slot: Slot{Name: "NOVA", Day: today, Time: "16:28"}},
		"alterar": {Op: "slot", Slot: Slot{Name: "PT", Day: today, Time: "14:42"}},
		"remover": {Op: "unslot", Focus: initial[0].key()},
	} {
		t.Run(name, func(t *testing.T) {
			s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863"}
			s.Schedule = slices.Clone(initial)
			if err := s.save(); err != nil {
				t.Fatal(err)
			}
			blocked := filepath.Join(s.dir, "estudio.json.tmp")
			if err := os.Mkdir(blocked, 0700); err != nil {
				t.Fatal(err)
			}
			postPanelAction(t, s, action, 409)
			if !slices.Equal(s.Schedule, initial) {
				t.Fatal("gravação recusada alterou a agenda em memória", s.Schedule)
			}
			if err := os.Remove(blocked); err != nil {
				t.Fatal(err)
			}
			postPanelAction(t, s, action, 200)
			reopened := &Studio{dir: s.dir}
			if err := reopened.load(); err != nil || !slices.Equal(reopened.Schedule, s.Schedule) || slices.Equal(s.Schedule, initial) {
				t.Fatal("a nova tentativa não persistiu a alteração", err, reopened.Schedule)
			}
		})
	}
}
