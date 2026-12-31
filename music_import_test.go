package main

import (
	"bytes"
	"encoding/binary"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"
)

func TestMusicReplacement(t *testing.T) {
	s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18937", status: map[string]string{}}
	routes := s.routes()
	origin := "http://" + s.address
	post := func(path string, body []byte, want int) {
		t.Helper()
		r := httptest.NewRequest("POST", origin+path, bytes.NewReader(body))
		r.Header.Set("Origin", origin)
		r.Header.Set("Content-Type", "application/octet-stream")
		if path == "/api/action" {
			r.Header.Set("Content-Type", "application/json")
		}
		w := httptest.NewRecorder()
		routes.ServeHTTP(w, r)
		if w.Code != want {
			t.Errorf("%s: HTTP %d, esperado %d", path, w.Code, want)
		}
	}
	audio, err := resources.ReadFile("web/bingo.wav")
	if err != nil {
		t.Fatal(err)
	}
	const upload = "/api/musica?nome=teste.wav"
	post(upload+"&faixa=", audio, http.StatusOK)
	first := s.Music.ID
	post(upload+"&faixa="+first, audio, http.StatusOK)
	current := s.Music
	if current.ID == "" || current.ID == first {
		t.Fatal("falha ao trocar a faixa")
	}

	// Uma aba que viu a faixa anterior não pode alterar, apagar ou trocar a nova.
	for _, op := range []string{"music", "remove-music"} {
		body := fmt.Sprintf(`{"Op":%q,"Music":{"ID":%q,"Enabled":true,"Volume":78}}`, op, first)
		post("/api/action", []byte(body), http.StatusConflict)
	}
	post(upload+"&faixa="+first, audio, http.StatusConflict)
	post(upload+"&faixa=", audio, http.StatusConflict)
	post(upload, audio[:44], http.StatusUnsupportedMediaType)
	empty := bytes.Clone(audio[:44])
	binary.LittleEndian.PutUint32(empty[4:], 36)
	binary.LittleEndian.PutUint32(empty[40:], 0)
	post(upload, empty, http.StatusUnsupportedMediaType)
	// A etiqueta ID3 declara 128 bytes de metadados e não há nenhum quadro de áudio.
	tag := append([]byte("ID3\x04\x00\x00\x00\x00\x01\x00"), make([]byte, 128)...)
	post("/api/musica?nome=sem-audio.mp3", tag, http.StatusUnsupportedMediaType)
	reload := &Studio{dir: s.dir}
	if err := reload.load(); err != nil || s.Music != current || reload.Music != current {
		t.Fatalf("faixa atual alterada: %v %+v %+v", err, s.Music, reload.Music)
	}
	files, err := os.ReadDir(filepath.Dir(s.musicPath(current.ID)))
	if err != nil || len(files) != 1 || files[0].Name() != current.ID {
		t.Fatalf("a troca deve manter somente a faixa atual: %v %v", err, files)
	}
}
