package main

import (
	"bytes"
	"encoding/json"
	"net/http/httptest"
	"testing"
)

func TestAjustesDeEnsaioPreservamInicioDoWindows(t *testing.T) {
	for _, initial := range []bool{false, true} {
		s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863", manual: true, status: map[string]string{"engine": "Modo manual", "startup": "Ensaio local"}}
		s.Settings.Startup = initial
		settings := s.Settings
		settings.Startup = !initial
		settings.Source = "Fonte do ensaio"
		payload, err := json.Marshal(Action{Op: "settings", Settings: settings})
		if err != nil {
			t.Fatal(err)
		}
		origin := "http://" + s.address
		r := httptest.NewRequest("POST", origin+"/api/action", bytes.NewReader(payload))
		r.Header.Set("Origin", origin)
		r.Header.Set("Content-Type", "application/json")
		w := httptest.NewRecorder()
		s.routes().ServeHTTP(w, r)
		if w.Code != 200 || s.status["startup"] != "Ensaio local" || s.Settings.Startup != initial {
			t.Fatalf("ensaio alterou a inicialização. HTTP %d, estado %q, opção %v", w.Code, s.status["startup"], s.Settings.Startup)
		}
		saved := &Studio{dir: s.dir}
		if err := saved.load(); err != nil || saved.Settings.Startup != initial || saved.Settings.Source != settings.Source {
			t.Fatalf("ajustes do perfil de ensaio: %v, %v", saved.Settings, err)
		}
	}
}

func TestReinicioExigeMotorAtivo(t *testing.T) {
	for _, tc := range []struct {
		manual         bool
		code, requests int
	}{{true, 409, 0}, {false, 200, 1}} {
		s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863", manual: tc.manual, status: map[string]string{}, retry: make(chan struct{}, 1)}
		origin := "http://" + s.address
		r := httptest.NewRequest("POST", origin+"/api/action", bytes.NewBufferString(`{"Op":"retry"}`))
		r.Header.Set("Origin", origin)
		r.Header.Set("Content-Type", "application/json")
		w := httptest.NewRecorder()
		s.routes().ServeHTTP(w, r)
		if w.Code != tc.code || len(s.retry) != tc.requests {
			t.Fatalf("manual=%t HTTP %d, pedidos de reinício %d", tc.manual, w.Code, len(s.retry))
		}
	}
}
