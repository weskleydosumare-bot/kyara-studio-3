package main

import (
	"encoding/binary"
	"encoding/json"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func silentWAV(extra string) string {
	// Um quadro PCM mono de 16 bits, precedido de metadados opcionais.
	wave := []byte("RIFF\x00\x00\x00\x00WAVE" + extra +
		"fmt \x10\x00\x00\x00\x01\x00\x01\x00\x40\x1f\x00\x00\x80\x3e\x00\x00\x02\x00\x10\x00" +
		"data\x02\x00\x00\x00\x00\x00")
	binary.LittleEndian.PutUint32(wave[4:], uint32(len(wave)-8))
	return string(wave)
}

func TestMusicLifecycle(t *testing.T) {
	s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863", status: map[string]string{}}
	routes := s.routes()
	origin := "http://" + s.address
	wav := silentWAV("JUNK\x03\x00\x00\x00abc\x00")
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
	for _, invalid := range []string{
		"faixa corrompida", wav[:12], wav[:len(wav)-1],
		"RIFF\x04\x00\x00\x00WAVE",
		strings.Replace(wav, "data\x02", "data\x00", 1),
		strings.Replace(wav, "data\x02", "data\xff", 1),
		strings.Replace(wav, "fmt ", "JUNK", 1),
		"ID3\x04\x00\x00\x00\x00\x00\x02ab",
		"\xff\xfb\x90\x00" + strings.Repeat("\x00", 12),
	} {
		w := post(upload, origin, "application/octet-stream", invalid)
		served := get(first)
		if w.Code != 415 || s.Music != previous || served.Code != 206 || served.Body.String() != wav[:12] {
			t.Fatalf("faixa inválida de %d bytes: resposta %d, música %+v, leitura anterior %d", len(invalid), w.Code, s.Music, served.Code)
		}
	}
	files, err := os.ReadDir(filepath.Dir(s.musicPath(first)))
	if err != nil || len(files) != 1 || files[0].Name() != first || get(first).Code != 206 {
		t.Fatal("falha preservando o arquivo anterior", err, files)
	}
	reload := &Studio{dir: s.dir}
	if err := reload.load(); err != nil || !reload.Music.Enabled || reload.Music.Volume != 38 || reload.Music.ID != first {
		t.Fatal(err, reload.Music)
	}
	// O RIFF aceita metadados com um byte de alinhamento e tamanhos indefinidos.
	streamed := []byte(silentWAV("JUNK\x01\x00\x00\x00x\x00"))
	binary.LittleEndian.PutUint32(streamed[4:], 0xffffffff)
	binary.LittleEndian.PutUint32(streamed[len(streamed)-6:], 0xffffffff)
	if w := post(upload, origin, "application/octet-stream", string(streamed)); w.Code != 200 || s.Music.ID == first || s.Music.Enabled || s.Music.Volume != 38 || get(first).Code != 404 {
		t.Fatal(w.Code, s.Music)
	}
	second := s.Music.ID
	current := s.Music
	for _, op := range []string{"music", "remove-music"} {
		body, err := json.Marshal(Action{Op: op, Music: Music{ID: first, Enabled: true, Volume: 92}})
		if err != nil {
			t.Fatal(err)
		}
		w := post("/api/action", origin, "application/json", string(body))
		if w.Code != 409 || !strings.Contains(w.Body.String(), "faixa mudou") {
			t.Errorf("%s com a faixa anterior: HTTP %d, esperado conflito de faixa", op, w.Code)
		}
		if err := reload.load(); err != nil {
			t.Fatal(err)
		}
		if reload.Music != current || s.Music != current || get(second).Code != 206 {
			t.Errorf("%s da janela antiga afetou a nova faixa", op)
		}
	}
	postPanelAction(t, s, Action{Op: "music", Music: Music{ID: second, Enabled: true, Volume: 42}}, 200)
	if !s.Music.Enabled || s.Music.Volume != 42 || s.Music.ID != second {
		t.Fatal("o ajuste da faixa atual não foi aplicado", s.Music)
	}
	if w := post("/api/action", origin, "application/json", `{"Op":"remove-music"}`); w.Code != 200 || get(second).Code != 404 {
		t.Fatal(w.Code)
	}
	if w := post(upload, origin, "application/octet-stream", wav); w.Code != 200 {
		t.Fatal(w.Code)
	}
	third := s.Music.ID
	postPanelAction(t, s, Action{Op: "remove-music", Music: Music{ID: third}}, 200)
	postPanelAction(t, s, Action{Op: "music", Music: Music{ID: third, Volume: 15}}, 409)
	if s.Music.ID != "" || get(third).Code != 404 || s.Music.Volume != 42 {
		t.Fatal("a remoção da faixa atual não preservou o volume", s.Music)
	}
}

func TestMusicMP3FramesAndTags(t *testing.T) {
	// Quadros MPEG-1 Layer III silenciosos a 44,1 kHz, um deles com padding.
	frame := "\xff\xfb\x90\xc0" + strings.Repeat("\x00", 417-4)
	padded := "\xff\xfb\x92\xc0" + strings.Repeat("\x00", 418-4)
	tag := "ID3\x04\x00\x00\x00\x00\x01\x00" + strings.Repeat("\x00", 128)
	trailer := "TAG" + strings.Repeat("\x00", 125)
	for _, audio := range []string{frame + padded, tag + frame + padded + trailer} {
		if !validMP3(strings.NewReader(audio), int64(len(audio))) {
			t.Fatal("quadros completos rejeitados")
		}
	}
	for _, bad := range []string{tag, tag + frame + padded[:417], frame[:416], tag[:12], tag + trailer} {
		if validMP3(strings.NewReader(bad), int64(len(bad))) {
			t.Fatal("arquivo sem áudio ou com quadro incompleto aceito", len(bad))
		}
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
