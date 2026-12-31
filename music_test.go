package main

import (
	"encoding/json"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

func TestMusicLifecycle(t *testing.T) {
	s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863", status: map[string]string{}}
	routes := s.routes()
	origin := "http://" + s.address
	// Silêncio PCM mono, 8 kHz, 16 bits, 100 ms.
	wav := "RIFF\x64\x06\x00\x00WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00\x40\x1f\x00\x00\x80\x3e\x00\x00\x02\x00\x10\x00data\x40\x06\x00\x00" + strings.Repeat("\x00", 1600)
	post := func(route, source, contentType, body string) *httptest.ResponseRecorder {
		t.Helper()
		r := httptest.NewRequest("POST", origin+route, strings.NewReader(body))
		r.Header.Set("Origin", source)
		r.Header.Set("Content-Type", contentType)
		w := httptest.NewRecorder()
		routes.ServeHTTP(w, r)
		return w
	}
	get := func(id string) *httptest.ResponseRecorder {
		r := httptest.NewRequest("GET", origin+"/media/musica?faixa="+id, nil)
		r.Header.Set("Range", "bytes=0-11")
		w := httptest.NewRecorder()
		routes.ServeHTTP(w, r)
		return w
	}
	const upload = "/api/musica?nome=ensaio.wav"
	if w := post(upload, "http://example.test", "application/octet-stream", wav); w.Code != 403 {
		t.Fatal(w.Code)
	}
	if w := post(upload, origin, "application/octet-stream", "arquivo sem cabeçalho"); w.Code != 415 {
		t.Fatal(w.Code)
	}
	w := post(upload, origin, "application/octet-stream", wav)
	var state State
	if w.Code != 200 || json.Unmarshal(w.Body.Bytes(), &state) != nil || state.Music.ID == "" || state.Music.Enabled || state.Music.Volume != 25 {
		t.Fatal(w.Code, state.Music)
	}
	first := state.Music.ID
	if w := get(first); w.Code != 206 || w.Header().Get("Content-Type") != "audio/wav" || w.Body.String() != wav[:12] {
		t.Fatal(w.Code, w.Header())
	}
	if w := post("/api/action", origin, "application/json", `{"Op":"music","Music":{"Enabled":true,"Volume":38}}`); w.Code != 200 {
		t.Fatal(w.Code, w.Body)
	}
	previous := s.Music
	empty := "RIFF\x24\x00\x00\x00" + wav[8:40] + "\x00\x00\x00\x00"
	for _, invalid := range []string{
		"faixa corrompida", wav[:12], wav[:len(wav)-1], "RIFF\x04\x00\x00\x00WAVE", empty,
		wav[:40] + "\x10\x00\x00\x00\x00\x00", strings.Replace(wav, "fmt ", "JUNK", 1),
	} {
		w := post(upload, origin, "application/octet-stream", invalid)
		served := get(first)
		if w.Code != 415 || s.Music != previous || served.Code != 206 || served.Body.String() != wav[:12] {
			t.Fatalf("faixa inválida de %d bytes: resposta %d, música %+v, leitura anterior %d", len(invalid), w.Code, s.Music, served.Code)
		}
	}
	reload := &Studio{dir: s.dir}
	if err := reload.load(); err != nil || !reload.Music.Enabled || reload.Music.Volume != 38 || reload.Music.ID != first {
		t.Fatal(err, reload.Music)
	}
	// O RIFF aceita metadados com um byte de alinhamento e tamanhos indefinidos.
	streamed := "RIFF\xff\xff\xff\xffWAVEJUNK\x01\x00\x00\x00x\x00" + wav[12:40] + "\xff\xff\xff\xff" + wav[44:]
	if w := post(upload, origin, "application/octet-stream", streamed); w.Code != 200 || s.Music.ID == first || s.Music.Enabled || s.Music.Volume != 38 || get(first).Code != 404 {
		t.Fatal(w.Code, s.Music)
	}
	second := s.Music.ID
	if w := post("/api/action", origin, "application/json", `{"Op":"remove-music"}`); w.Code != 200 || get(second).Code != 404 {
		t.Fatal(w.Code)
	}
}

func TestGuessBatch(t *testing.T) {
	s := &Studio{Data: defaults(), dir: t.TempDir()}
	slot := Slot{Name: "PT", Day: "2026-12-23", Time: "14:20", Source: "Manual"}
	s.Schedule = []Slot{slot}
	now := slot.start().Add(-time.Millisecond)
	input := []Guess{{Kind: "Grupo", Value: "05", Slot: "PT"}, {Kind: "Grupo", Value: "06", Slot: "PT"}}
	if err := s.addGuesses(input, now); err != nil {
		t.Fatal(err)
	}
	if s.Guesses[0].ID == s.Guesses[1].ID || s.Guesses[0].PlacedAt != s.Guesses[1].PlacedAt {
		t.Fatal(s.Guesses)
	}
	r := Result{Slot: slot, Prize: 1, Group: 6, Number: "0023", At: slot.start().UnixMilli()}
	if matched, bingo := match(s.Guesses[1], r); !matched || !bingo {
		t.Fatal("o segundo palpite foi registrado na mesma hora que o primeiro")
	}
	bad := []Guess{{Kind: "Grupo", Value: "07", Slot: "PT"}, input[0]}
	if err := s.addGuesses(bad, now); err == nil || len(s.Guesses) != 2 {
		t.Fatal("lote inválido gravado em parte", err, s.Guesses)
	}
	if err := s.addGuesses(bad[:1], slot.start()); err == nil {
		t.Fatal("palpite gravado depois do fechamento")
	}
	reload := &Studio{dir: s.dir}
	if err := reload.load(); err != nil || len(reload.Guesses) != 2 {
		t.Fatal("lote não persistiu", err)
	}
}
