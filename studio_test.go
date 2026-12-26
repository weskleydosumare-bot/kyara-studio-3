package main

import (
	"encoding/json"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

func TestGrade(t *testing.T) {
	s := &Studio{Data: defaults(), mode: "auto"}
	a := Slot{"PPT", "09:20", "2026-12-23", "Canal", "abc"}
	s.slot(a)
	for _, tt := range []struct {
		d     time.Duration
		phase string
	}{{-10*time.Minute - time.Second, "Espera"}, {-10 * time.Minute, "Preparação"}, {0, "Apuração"}, {29 * time.Minute, "Apuração"}, {30 * time.Minute, "Espera"}} {
		if x := s.state(a.start().Add(tt.d)); x.Stage != tt.phase {
			t.Fatal(x.Stage, tt)
		}
	}
	s.slot(Slot{"PPT", "09:32", a.Day, "Manual", ""})
	if s.slot(a) {
		t.Fatal("precedência do ajuste")
	}
	found := false
	for _, slot := range s.agenda(a.start()) {
		if slot.Name == "PPT" && slot.Day == a.Day {
			found = slot.Time == "09:32" && slot.Source == "Manual"
		}
	}
	if !found {
		t.Fatal("PPT manual")
	}
	if x := s.state(a.start()); x.Focus == nil || x.Focus.Name != "LOOK 09" || x.Pair != nil {
		t.Fatal("LOOK independente", x.Focus, x.Pair)
	}
}
func TestBingo(t *testing.T) {
	s := &Studio{Data: defaults(), mode: "auto", dir: t.TempDir()}
	a := Slot{"PPT", "09:20", "2026-12-23", "Canal", "abc"}
	for _, g := range []Guess{{Kind: "Grupo", Value: "16"}, {Kind: "Grupo", Value: "25"}, {Kind: "Centena", Value: "100"}, {Kind: "Milhar", Value: "0100"}, {Kind: "Dezena", Value: "00"}} {
		if err := s.guess(g, a.start().Add(-time.Hour)); err != nil {
			t.Fatal(err)
		}
	}
	for i, n := range []string{"1764", "0100"} {
		r := Result{Slot: a, Prize: i + 1, Number: n}
		if ok, e := s.record(r, a.start(), false); e != nil || !ok {
			t.Fatal(e)
		}
		if ok, _ := s.record(r, a.start(), false); ok {
			t.Fatal("duplicado")
		}
	}
	s.guess(Guess{Kind: "Dezena", Value: "64"}, a.start().Add(time.Second))
	if err := s.save(); err != nil {
		t.Fatal(err)
	}
	z := &Studio{dir: s.dir}
	if err := z.load(); err != nil {
		t.Fatal(err)
	}
	st := z.state(a.start())
	if len(st.Results) != 2 || len(st.Hits) != 1 {
		t.Fatal(st.Hits)
	}
	for _, h := range st.Hits {
		if !h.Bingo || h.Result.Prize != 1 {
			t.Fatal(h)
		}
	}
	if st.Results[1].Group != 25 || len(z.state(a.start().AddDate(0, 0, 1)).Hits) > 0 {
		t.Fatal("virada")
	}
}
func TestReview(t *testing.T) {
	s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863", token: "t", password: "private", status: map[string]string{}}
	a := Slot{"PT", "00:00", day(time.Now()), "Canal", "vid"}
	req := Action{Note: "Divergência", Result: Result{Slot: a, Prize: 1, Number: "0100"}}
	post := func(path string, v Action) {
		b, _ := json.Marshal(v)
		r := httptest.NewRequest("POST", "http://"+s.address+"/api/"+path, strings.NewReader(string(b)))
		r.Header.Set("Origin", "http://"+s.address)
		r.Header.Set("Content-Type", "application/json")
		r.Header.Set("X-Kyara", "t")
		w := httptest.NewRecorder()
		s.routes().ServeHTTP(w, r)
		if w.Code != 200 || path == "action" && strings.Contains(w.Body.String(), "private") {
			t.Fatal("erro na API", w.Code)
		}
	}
	post("worker", req)
	post("worker", req)
	if len(s.Results) != 0 || len(s.Pending) != 1 {
		t.Fatal("revisão")
	}
	post("action", Action{Op: "accept", Focus: a.key(), Result: Result{Prize: 1}})
	if len(s.Results) != 1 || len(s.Pending) != 0 {
		t.Fatal("aprovação")
	}
	post("worker", Action{Result: Result{Slot: a, Prize: 1, Number: "0194", Origin: "LOOK"}})
	if len(s.Pending) != 1 || s.Results[0].Number != "0100" {
		t.Fatal("conflito", s.Pending)
	}
	post("action", Action{Op: "accept", Focus: a.key(), Result: Result{Prize: 1}})
	if len(s.Pending) != 0 || s.Results[0].Number != "0194" {
		t.Fatal("correção", s.Results)
	}
}

func TestOCRWorkerPublishesSevenPrizesAndReturnsOBSReceipt(t *testing.T) {
	s := &Studio{
		Data: defaults(), mode: "espera", dir: t.TempDir(),
		address: "127.0.0.1:18863", token: "ensaio",
	}
	a := Slot{"FEDERAL", "00:00", day(time.Now()), "Canal", ""}
	numbers := []string{"05412", "81234", "00001", "15934", "55492", "8013", "982"}
	for i, number := range numbers {
		payload, err := json.Marshal(Action{
			Channel: handle,
			Result:  Result{Slot: a, Prize: i + 1, Number: number, Origin: "OCR"},
		})
		if err != nil {
			t.Fatal(err)
		}
		r := httptest.NewRequest("POST", "http://"+s.address+"/api/worker", strings.NewReader(string(payload)))
		r.Header.Set("Content-Type", "application/json")
		r.Header.Set("X-Kyara", s.token)
		w := httptest.NewRecorder()
		s.routes().ServeHTTP(w, r)
		var receipt struct {
			Text string `json:"text"`
		}
		if w.Code != 200 || json.Unmarshal(w.Body.Bytes(), &receipt) != nil ||
			!strings.HasSuffix(receipt.Text, number) {
			t.Fatalf("posição %d ausente da saída do OBS: HTTP %d, texto %q", i+1, w.Code, receipt.Text)
		}
	}
	saved := &Studio{dir: s.dir}
	if err := saved.load(); err != nil {
		t.Fatal(err)
	}
	if len(saved.Results) != 7 || len(saved.Pending) != 0 {
		t.Fatal(saved.Results, saved.Pending)
	}
	for i, result := range saved.Results {
		if result.Prize != i+1 || result.Number != numbers[i] || result.Origin != "OCR" {
			t.Fatalf("resultado OCR diferente do original: %#v", result)
		}
	}
}
func TestLookPairAndBingo(t *testing.T) {
	s := &Studio{Data: defaults(), mode: "auto"}
	rio := Slot{"PTM", "11:20", "2026-12-23", "Canal", ""}
	look := Slot{"LOOK 11", "11:20", rio.Day, "Estimativa · grade LOOK", ""}
	s.slot(rio)
	s.slot(look)
	if before := s.state(look.start().Add(-10*time.Minute - time.Second)); before.Focus != nil || before.Scene != "espera" {
		t.Fatal("LOOK cedo", before.Focus)
	}
	if start := s.state(look.start().Add(-10 * time.Minute)); start.Focus == nil || start.Pair == nil || start.Stage != "Preparação" {
		t.Fatal("LOOK T-10", start.Focus, start.Pair, start.Stage)
	}
	now := rio.start().Add(-time.Minute)
	if err := s.guess(Guess{Kind: "Grupo", Value: "14", Slot: "LOOK 11"}, now); err != nil {
		t.Fatal(err)
	}
	s.record(Result{Slot: look, Prize: 1, Number: "7953"}, rio.start(), false)
	s.record(Result{Slot: rio, Prize: 1, Number: "0119"}, rio.start(), false)
	z := s.state(rio.start())
	if z.Focus == nil || z.Pair == nil || z.Focus.Name != "PTM" || z.Pair.Name != "LOOK 11" || len(z.Hits) != 1 || !z.Hits[0].Bingo {
		t.Fatal(z.Focus, z.Pair, z.Hits)
	}
	if z.Results[0].Name == z.Results[1].Name {
		t.Fatal("misturou resultados")
	}
}

func TestTransferencia(t *testing.T) {
	s := &Studio{Data: defaults(), dir: t.TempDir(), mode: "auto"}
	s.Settings.Channel = "@anterior"
	s.Settings.Crop = [4]float64{.1, .2, .3, .4}
	s.Settings.Remember = true
	s.Settings.Port = 4456
	a := Slot{"PT", "14:20", "2026-12-23", "Canal", "v"}
	s.slot(a)
	s.slot(Slot{"EXTRA", "16:21", a.Day, "Manual", ""})
	s.guess(Guess{Kind: "Dezena", Value: "93"}, a.start().Add(-time.Hour))
	if err := s.save(); err != nil {
		t.Fatal(err)
	}
	if err := s.load(); err != nil {
		t.Fatal(err)
	}
	if s.Settings.Channel != handle || s.Settings.Port != 4456 || !s.Settings.Remember || len(s.Guesses) != 1 || s.Settings.Crop != [4]float64{} || len(s.Schedule) != 1 || s.Schedule[0].Source != "Manual" {
		t.Fatal("perfil")
	}
	for _, name := range []string{"PT", "LOOK 14"} {
		nums := "8826 0649 2892 0166 0856 3389 728"
		if name == "LOOK 14" {
			nums = "1711 5928 8995 7867 5792 0293 142"
		}
		for i, n := range strings.Fields(nums) {
			a.Name = name
			if ok, e := s.record(Result{Slot: a, Prize: i + 1, Number: n}, a.start(), false); e != nil || !ok {
				t.Fatal(e)
			}
		}
	}
	z := s.state(a.start().Add(2 * time.Minute))
	if len(z.Results) != 14 || len(z.Hits) != 0 || z.Stage != "Concluída" || len(z.Channels) != 6 || z.Channels[5] != "@palpitesdoxerifaojb" {
		t.Fatal("placar")
	}
	if len(s.state(a.start().Add(45*time.Minute)).Results) != 14 {
		t.Fatal("espera")
	}
}
