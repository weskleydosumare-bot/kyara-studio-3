package main

import (
	"encoding/json"
	"net/http/httptest"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestTrocaDeCanalPreservaAgendaEOBS(t *testing.T) {
	now := time.Now().In(zone)
	preferred, next := channels[0], channels[5]
	a := Slot{"PT", "14:20", day(now), "Canal · " + preferred, "video1"}
	b := Slot{"LOOK 14", "14:20", day(now), "Manual", ""}
	crop := [4]float64{.10, .10, .80, .80}
	s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863", token: "worker",
		mode: "auto", status: map[string]string{"obs": "Conectado · GDI+ verificado", "agenda": "6/6 canais consultados"}, reader: preferred}
	s.Schedule = []Slot{a, b}
	s.Results = []Result{{Slot: a, Prize: 1, Number: "0194"}}
	s.Settings.Port = 4457
	s.Settings.Remember = true
	s.Settings.Crop = crop
	s.password = "senha-local"
	post := func(path, body string, want int) *httptest.ResponseRecorder {
		w := httptest.NewRecorder()
		r := httptest.NewRequest("POST", "http://"+s.address+path, strings.NewReader(body))
		r.Header.Set("Content-Type", "application/json")
		r.Header.Set("Origin", "http://"+s.address)
		r.Header.Set("X-Kyara", s.token)
		s.routes().ServeHTTP(w, r)
		if w.Code != want {
			t.Fatalf("%s: %d, %s", body, w.Code, w.Body.String())
		}
		return w
	}
	w := post("/api/action", `{"Op":"channel","Channel":"`+next+`"}`, 200)
	var state State
	if err := json.Unmarshal(w.Body.Bytes(), &state); err != nil {
		t.Fatal(err)
	}
	if state.Settings.Channel != next || state.Settings.Crop != [4]float64{} || state.Reader != "" || state.Selection != 1 ||
		state.Settings.Port != 4457 || !state.Settings.Remember || s.password != "senha-local" ||
		state.Status["obs"] != "Conectado · GDI+ verificado" || len(state.Results) != 1 || len(s.Schedule) != 2 {
		t.Fatal(state)
	}
	post("/api/worker", `{"Channel":"`+preferred+`","Selection":0,"Key":"youtube","Value":"velho","Reader":"`+preferred+`"}`, 409)
	post("/api/worker", `{"Channel":"`+next+`","Selection":1,"Key":"youtube","Value":"Ao vivo","Reader":"`+preferred+`"}`, 200)
	post("/api/action", `{"Op":"crop","Channel":"`+next+`","Selection":1,"Settings":{"Crop":[0.1,0.1,0.8,0.8]}}`, 409)
	post("/api/action", `{"Op":"channel","Channel":"`+preferred+`"}`, 200)
	post("/api/worker", `{"Channel":"`+preferred+`","Selection":0,"Key":"youtube","Value":"velho","Reader":"`+preferred+`"}`, 409)
	post("/api/action", `{"Op":"crop","Channel":"`+next+`","Selection":1}`, 409)
	if s.Settings.Crop != crop {
		t.Fatal("recorte do canal original não restaurado")
	}
	loaded := &Studio{dir: s.dir}
	if err := loaded.load(); err != nil || loaded.Settings.Channel != preferred || loaded.Settings.Crop != crop || len(loaded.Schedule) != 2 {
		t.Fatal("perfil persistido", err)
	}
}

func TestTrocaDeCanalComFalhaDeGravacao(t *testing.T) {
	s := &Studio{Data: defaults(), dir: filepath.Join(t.TempDir(), "pasta-ausente")}
	if err := s.preferChannel(channels[1]); err == nil || s.selection != 0 || s.Settings.Channel != channels[0] {
		t.Fatal("troca parcial")
	}
}
