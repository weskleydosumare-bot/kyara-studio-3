package main

import (
	"net/http/httptest"
	"path/filepath"
	"strings"
	"testing"
)

func TestPausaExplicitaDoLeitor(t *testing.T) {
	s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863"}
	send := func(body string, want int, running bool) {
		t.Helper()
		origin := "http://" + s.address
		req := httptest.NewRequest("POST", origin+"/api/action", strings.NewReader(body))
		req.Header.Set("Content-Type", "application/json")
		req.Header.Set("Origin", origin)
		w := httptest.NewRecorder()
		s.routes().ServeHTTP(w, req)
		if w.Code != want || s.Settings.Running != running {
			t.Fatalf("%s HTTP %d leitor ativo=%v", body, w.Code, s.Settings.Running)
		}
		if want == 200 {
			saved := &Studio{dir: s.dir}
			if err := saved.load(); err != nil || saved.Settings.Running != running {
				t.Fatal("estado do leitor não persistiu", err)
			}
		}
	}
	const pause = `{"Op":"power","Running":false}`
	const resume = `{"Op":"power","Running":true}`
	s.liveCapture = liveCapture{Video: "AB_cd-12345"}
	s.liveRounds = []Slot{{Name: "PT"}}
	dir := s.dir
	s.dir = filepath.Join(dir, "inexistente")
	send(pause, 409, true)
	if s.liveCapture.Video == "" || len(s.liveRounds) != 1 {
		t.Fatal("falha de gravação apagou a captura")
	}
	s.dir = dir
	send(pause, 200, false)
	if s.liveCapture.Video != "" || len(s.liveRounds) != 0 {
		t.Fatal("pausa manteve a captura")
	}
	send(pause, 200, false)
	send(resume, 200, true)
	s.liveCapture = liveCapture{Video: "AB_cd-12345"}
	send(resume, 200, true)
	if s.liveCapture.Video == "" {
		t.Fatal("pedido repetido interrompeu a captura")
	}
	send(`{"Op":"power"}`, 200, false)
}
