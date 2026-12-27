package main

import (
	"encoding/json"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

func TestAutomaticSixthRepairUsesObservedFinalSumAndPreservesFirstPublication(t *testing.T) {
	for _, origin := range []string{"OCR", "Operador"} {
		t.Run(origin, func(t *testing.T) {
			s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863", token: "test", status: map[string]string{}}
			slot := Slot{"PPT", "00:00", day(time.Now()), "Canal", "video"}
			for i, number := range []string{"8230", "7369", "8941", "0570", "6896", "8230", "646"} {
				s.Results = append(s.Results, Result{Slot: slot, Prize: i + 1, Number: number, Origin: origin, At: 123, FirstAt: 123})
			}
			post := func(number string) {
				payload, _ := json.Marshal(Action{Result: Result{Slot: slot, Prize: 6, Number: number, Origin: "Rio · Fácil"}})
				r := httptest.NewRequest("POST", "http://"+s.address+"/api/worker", strings.NewReader(string(payload)))
				r.Header.Set("Content-Type", "application/json")
				r.Header.Set("X-Kyara", "test")
				w := httptest.NewRecorder()
				s.routes().ServeHTTP(w, r)
				if w.Code != 200 {
					t.Fatal(w.Code, w.Body)
				}
			}
			post("8239")
			if s.Results[5].Number != "8230" || len(s.Pending) != 1 {
				t.Fatal("uma leitura incompatível alterou o salvo")
			}
			post("2006")
			if origin == "OCR" {
				if s.Results[5].Number != "2006" || len(s.Pending) != 0 || s.Results[5].FirstAt != 123 {
					t.Fatal("a soma final observada não reparou a soma parcial", s.Results[5], s.Pending)
				}
				post("2006")
				if len(s.Results) != 7 || len(s.Pending) != 0 {
					t.Fatal("a correção duplicou o prêmio")
				}
			} else if s.Results[5].Number != "8230" || len(s.Pending) != 1 {
				t.Fatal("um dado do operador foi sobrescrito automaticamente")
			}
		})
	}
}
