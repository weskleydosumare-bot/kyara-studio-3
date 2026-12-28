package main

import (
	"bytes"
	"encoding/json"
	"net/http/httptest"
	"testing"
	"time"
)

func postPrize(t *testing.T, s *Studio, r Result, want int) {
	t.Helper()
	b, err := json.Marshal(Action{Result: r})
	if err != nil {
		t.Fatal(err)
	}
	req := httptest.NewRequest("POST", "http://"+s.address+"/api/worker", bytes.NewReader(b))
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("X-Kyara", s.token)
	res := httptest.NewRecorder()
	s.routes().ServeHTTP(res, req)
	if res.Code != want {
		t.Fatalf("prêmio %d (%s) HTTP %d, esperado %d", r.Prize, r.Number, res.Code, want)
	}
}

func TestSeventhWaitsForBothNumbersInTheSameRound(t *testing.T) {
	for _, test := range []struct{ name, first, second, seventh string }{
		{"PTM", "3210", "3736", "992"}, {"LOOK 11", "7255", "1560", "317"},
		{"LOOK 09", "0194", "0100", "019"}, {"COR", "0000", "0001", "000"},
	} {
		t.Run(test.name, func(t *testing.T) {
			s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863", token: "test", status: map[string]string{}}
			now := time.Now().In(zone)
			slot := Slot{test.name, "00:00", day(now), "Canal", "live"}
			other := slot
			other.Name = "PTV"
			yesterday := slot
			yesterday.Day = day(now.AddDate(0, 0, -1))
			s.Results = []Result{{Slot: other, Prize: 2, Number: test.second}, {Slot: yesterday, Prize: 2, Number: test.second}}
			bad := Result{Slot: slot, Prize: 7, Number: "115", Origin: "OCR + voz"}
			good := Result{Slot: slot, Prize: 7, Number: test.seventh, Origin: "OCR em 3 quadros"}
			postPrize(t, s, Result{Slot: slot, Prize: 1, Number: test.first, Origin: "OCR"}, 200)
			postPrize(t, s, bad, 409)
			postPrize(t, s, good, 409)
			postPrize(t, s, Result{Slot: slot, Prize: 2, Number: test.second, Origin: "OCR"}, 200)
			postPrize(t, s, bad, 409)
			bad.Origin = "Arquivo do canal"
			postPrize(t, s, bad, 409)
			if len(s.Results) != 4 || len(s.Pending) != 0 {
				t.Fatal("centena ausente ou provisória publicada", s.Results, s.Pending)
			}
			postPrize(t, s, good, 200)
			postPrize(t, s, good, 200)
			postPrize(t, s, bad, 409)
			if len(s.Results) != 5 || s.Results[4].Number != test.seventh || len(s.Pending) != 0 {
				t.Fatal("centena final incorreta ou repetida", s.Results, s.Pending)
			}
		})
	}
}

func TestSeventhRepairRequiresObservedFinalAndProtectsOtherOrigins(t *testing.T) {
	for _, origin := range []string{"OCR", "OCR + voz", "Conferência manual", "Operador", "Rio · Certo"} {
		t.Run(origin, func(t *testing.T) {
			s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863", token: "test", status: map[string]string{}}
			slot := Slot{"PTM", "00:00", day(time.Now()), "Canal", "live"}
			s.Results = []Result{{Slot: slot, Prize: 1, Number: "3210"}, {Slot: slot, Prize: 2, Number: "3736"}, {Slot: slot, Prize: 7, Number: "115", Origin: origin, At: 123}}
			s.Pending = []Review{{Result: Result{Slot: slot, Prize: 6, Number: "6059"}}}
			got := Result{Slot: slot, Prize: 7, Number: "992", Origin: "OCR"}
			postPrize(t, s, got, 200)
			postPrize(t, s, got, 200)
			saved := s.Results[2]
			if len(s.Results) != 3 || len(s.Pending) == 0 || s.Pending[0].Result.Prize != 6 {
				t.Fatal("outra posição alterada")
			}
			if origin == "OCR" || origin == "OCR + voz" {
				if saved.Number != "992" || saved.FirstAt != 123 || len(s.Pending) != 1 {
					t.Fatal("centena provisória não corrigida", saved, s.Pending)
				}
			} else if saved.Number != "115" || saved.Origin != origin || len(s.Pending) != 2 {
				t.Fatal("origem protegida alterada", saved, s.Pending)
			}
		})
	}
}
