package main

import (
	"fmt"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"
	"time"
)

func TestAcertosEBingoPorPosicao(t *testing.T) {
	slot := Slot{Name: "LOOK 11", Time: "11:20", Day: "2026-12-23"}
	at := slot.start().UnixMilli()
	for kind, value := range map[string]string{"Grupo": "25", "Dezena": "00", "Centena": "100", "Milhar": "0100"} {
		g := Guess{Kind: kind, Value: value, ID: at - 1, Day: slot.Day}
		for i := 1; i <= 7; i++ {
			r := Result{Slot: slot, Number: "0100", Group: 25, Prize: i, At: at}
			if ok, b := match(g, r); ok != (i == 1 || kind != "Grupo") || b != (i == 1) {
				t.Fatal(kind, i)
			}
		}
	}
}

func TestRodadaAutomatica(t *testing.T) {
	s := &Studio{Data: defaults(), mode: "auto"}
	a := Slot{Name: "LOOK 21", Time: "21:20", Day: "2026-12-23"}
	fed := Slot{Name: "FEDERAL", Time: "20:00", Day: a.Day}
	s.record(Result{Slot: fed, Prize: 1, Number: "8844"}, fed.start(), false)
	before := a.start().Add(-11 * time.Minute)
	s.setScene("resultados", before)
	if z := s.state(before); z.Focus == nil || z.Focus.Name != "FEDERAL" {
		t.Fatal(z.Focus)
	}
	s.setScene("espera", before)
	for _, c := range []struct {
		offset      int
		focus, pair string
	}{
		{-11, "", ""}, {-10, "LOOK 21", "COR"}, {-1, "LOOK 21", "COR"}, {0, "COR", "LOOK 21"}, {39, "COR", "LOOK 21"}, {40, "", ""},
	} {
		z := s.state(a.start().Add(time.Duration(c.offset) * time.Minute))
		name := func(a *Slot) string {
			if a == nil {
				return ""
			}
			return a.Name
		}
		if name(z.Focus) != c.focus || name(z.Pair) != c.pair || c.offset >= -10 && z.Mode != "auto" {
			t.Fatal(c, z.Mode, z.Focus, z.Pair)
		}
	}
}

func TestAtrasados(t *testing.T) {
	s := &Studio{Data: defaults(), mode: "auto"}
	a := Slot{Name: "PT", Time: "14:20", Day: "2026-12-23"}
	now := a.start().Add(10 * time.Minute)
	for i := 1; i <= 7; i++ {
		date := day(now.AddDate(0, 0, -i))
		s.archive = append(s.archive, PriorWinner{date, "PT", fmt.Sprintf("%04d", i*4)}, PriorWinner{date, "LOOK 14", fmt.Sprintf("%04d", (i+10)*4)})
	}
	s.archive = append(s.archive, s.archive[0], PriorWinner{a.Day, "PTM", "0004"}, PriorWinner{"2026-09-01", "PT", "0003"}, PriorWinner{"2026-12-22", "FEDERAL", "0001"}, PriorWinner{"2026-12-22", "PPT", "x008"})
	s.record(Result{Slot: a, Prize: 1, Number: "0028"}, now, false)
	s.record(Result{Slot: a, Prize: 2, Number: "0024"}, now, false)
	r := s.state(now)
	rio, look := r.Delays["Rio"], r.Delays["LOOK"]
	if len(r.Results) != 2 || len(r.Hits) != 0 || rio.Total != 8 || look.Total != 7 || len(rio.Top) != 5 || len(look.Top) != 5 {
		t.Fatal(r.Delays)
	}
	for i := 0; i < 5; i++ {
		if rio.Top[i] != (Delay{6 - i, 6 - i, false}) || look.Top[i] != (Delay{17 - i, 6 - i, false}) {
			t.Fatal(r.Delays)
		}
	}
	s.record(Result{Slot: a, Prize: 1, Number: "0024"}, now, true)
	if s.state(now).Delays["Rio"].Top[0].Group != 7 {
		t.Fatal("correção")
	}
	s.Pending = []Review{{Result: Result{Slot: a, Prize: 1}}}
	if s.state(now).Delays["Rio"].Total != 7 {
		t.Fatal("pendente")
	}
	for i := 1; i <= 27; i++ {
		s.archive = append(s.archive, PriorWinner{day(now.AddDate(0, 0, -i)), "LOOK 09", "0004"})
	}
	if x := s.state(now).Delays["LOOK"].Top[0]; !x.AtLeast || x.Draws != 34 {
		t.Fatal(x)
	}
}

func TestMidiaLocal(t *testing.T) {
	s := &Studio{dir: t.TempDir(), address: "127.0.0.1:18863"}
	dir := filepath.Join(s.dir, "media")
	if err := os.Mkdir(dir, 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dir, "kiara.webm"), []byte("video"), 0600); err != nil {
		t.Fatal(err)
	}
	for path, status := range map[string]int{"/media/kiara.webm": 206, "/media/outro.webm": 404, "/estudio.json": 404} {
		req := httptest.NewRequest("GET", "http://"+s.address+path, nil)
		req.Header.Set("Range", "bytes=0-1")
		w := httptest.NewRecorder()
		s.routes().ServeHTTP(w, req)
		if status != w.Code || status == 206 && (w.Body.String() != "vi" || w.Header().Get("Content-Type") != "video/webm") {
			t.Fatal(path, w.Code)
		}
	}
}

func TestListaPublica(t *testing.T) {
	s := &Studio{Data: defaults(), mode: "auto"}
	now := time.Date(2026, 12, 26, 23, 58, 0, 0, zone)
	top := []PublicDelay{{12, 8}, {16, 5}, {22, 5}, {24, 5}, {17, 4}}
	rank := PublicRanking{Region: "LOOK", Day: day(now), Top: top}
	if !s.acceptRanking(rank, now) {
		t.Fatal("recusou empate")
	}
	for _, wrong := range []PublicRanking{
		{Day: day(now), Region: "Federal", Top: top},
		{Day: "2026-12-25", Region: "LOOK", Top: top},
		{Day: day(now), Region: "LOOK", Top: top[:4]},
		{Day: day(now), Region: "LOOK", Top: append([]PublicDelay{{12, 1}}, top[1:]...)},
		{Day: day(now), Region: "LOOK", Top: append([]PublicDelay{{22, 8}}, top[1:]...)},
		{Day: day(now), Region: "LOOK", Top: append([]PublicDelay{{26, 8}}, top[1:]...)},
	} {
		if s.acceptRanking(wrong, now) {
			t.Fatal(wrong)
		}
	}
	z := s.state(now)
	if len(z.Delays["Rio"].Public) != 0 || len(z.Results)+len(z.Hits) != 0 ||
		len(z.Delays["LOOK"].Public) != 5 || z.Delays["LOOK"].Public[1] != top[1] {
		t.Fatal(z.Delays)
	}
	if len(s.rankings(now.Add(2 * time.Minute))["LOOK"].Public) != 0 {
		t.Fatal("dia anterior")
	}
	now = now.Add(-time.Hour)
	if !s.acceptRanking(rank, now) || len(s.rankings(now.Add(10 * time.Minute))["LOOK"].Public) != 0 {
		t.Fatal("lista expirada")
	}
}
