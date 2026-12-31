package main

import (
	"bytes"
	"encoding/json"
	"io"
	"net/http/httptest"
	"os"
	"path/filepath"
	"runtime"
	"testing"
)

func postTrack(s *Studio, expected string, body io.Reader) int {
	origin := "http://" + s.address
	r := httptest.NewRequest("POST", origin+"/api/musica?nome=ensaio.wav&esperado="+expected, body)
	r.Header.Set("Origin", origin)
	r.Header.Set("Content-Type", "application/octet-stream")
	w := httptest.NewRecorder()
	s.routes().ServeHTTP(w, r)
	return w.Code
}

type musicStreamRecorder struct {
	*httptest.ResponseRecorder
	onHeader func()
}

func (w musicStreamRecorder) WriteHeader(code int) {
	w.ResponseRecorder.WriteHeader(code)
	w.onHeader()
}

func TestMusicaRemovidaDuranteLeitura(t *testing.T) {
	s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863"}
	wav, err := resources.ReadFile("web/bingo.wav")
	if err != nil || postTrack(s, "", bytes.NewReader(wav)) != 200 {
		t.Fatal("falha ao preparar a faixa", err)
	}
	origin := "http://" + s.address
	file := s.musicPath(s.Music.ID)
	stream := musicStreamRecorder{httptest.NewRecorder(), func() {
		// O Windows bloqueia a exclusão durante a leitura. No Unix, restrinja
		// temporariamente a pasta para exercitar a mesma falha de remoção.
		if runtime.GOOS != "windows" {
			dir := filepath.Dir(file)
			if err := os.Chmod(dir, 0500); err != nil {
				t.Fatal(err)
			}
			defer os.Chmod(dir, 0700)
		}
		rm := httptest.NewRequest("POST", origin+"/api/action", bytes.NewBufferString(`{"Op":"remove-music"}`))
		rm.Header.Set("Origin", origin)
		rm.Header.Set("Content-Type", "application/json")
		w := httptest.NewRecorder()
		s.routes().ServeHTTP(w, rm)
		if w.Code != 200 || s.Music.ID != "" {
			t.Fatal("a faixa continuou ativa", w.Code, s.Music)
		}
	}}
	get := httptest.NewRequest("GET", origin+"/media/musica?faixa="+s.Music.ID, nil)
	get.Header.Set("Range", "bytes=0-11")
	s.routes().ServeHTTP(stream, get)
	if stream.Code != 206 || !bytes.Equal(stream.Body.Bytes(), wav[:12]) {
		t.Fatal("a transferência foi interrompida", stream.Code)
	}
	if _, err := os.Stat(file); !os.IsNotExist(err) {
		t.Fatal("arquivo órfão após a leitura", err)
	}
}

func checkCurrentTrack(t *testing.T, s *Studio, want Music) {
	t.Helper()
	saved := &Studio{dir: s.dir}
	if err := saved.load(); err != nil || saved.Music != want || s.Music != want {
		t.Fatalf("esperada %v, atual %v, salva %v, erro %v", want, s.Music, saved.Music, err)
	}
	files, err := os.ReadDir(filepath.Dir(s.musicPath(want.ID)))
	if err != nil || len(files) != 1 || files[0].Name() != want.ID {
		t.Fatal("apenas a faixa atual deve permanecer na pasta", files, err)
	}
}

func TestMusicaProtegeAlteracoesDeOutraJanela(t *testing.T) {
	wav, err := resources.ReadFile("web/bingo.wav")
	if err != nil {
		t.Fatal(err)
	}
	s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863"}
	update := func(op string, expected Music, want int) {
		t.Helper()
		origin := "http://" + s.address
		payload, err := json.Marshal(Action{Op: op, ExpectedMusic: &expected, Music: Music{Enabled: true, Volume: 48}})
		if err != nil {
			t.Fatal(err)
		}
		r := httptest.NewRequest("POST", origin+"/api/action", bytes.NewReader(payload))
		r.Header.Set("Origin", origin)
		r.Header.Set("Content-Type", "application/json")
		w := httptest.NewRecorder()
		s.routes().ServeHTTP(w, r)
		if w.Code != want {
			t.Errorf("%s com %v: HTTP %d, esperado %d", op, expected, w.Code, want)
		}
	}
	if postTrack(s, "", bytes.NewReader(wav)) != 200 {
		t.Fatal("primeira faixa")
	}
	first := Music{ID: s.Music.ID, Volume: s.Music.Volume}
	if postTrack(s, first.ID, bytes.NewReader(wav)) != 200 {
		t.Fatal("segunda faixa")
	}
	second := s.Music
	for _, op := range []string{"music", "remove-music"} {
		update(op, first, 409)
		update(op, Music{ID: second.ID, Volume: second.Volume + 1}, 409)
		update(op, Music{ID: second.ID, Volume: second.Volume, Enabled: true}, 409)
	}
	checkCurrentTrack(t, s, second)
	update("music", Music{ID: second.ID, Volume: second.Volume}, 200)
	second.Enabled, second.Volume = true, 48
	checkCurrentTrack(t, s, second)
	update("remove-music", second, 200)
	if s.Music.ID != "" || s.Music.Enabled || s.Music.Volume != 48 {
		t.Fatal("remoção da faixa atual", s.Music)
	}
}

func TestMusicaUploadLentoNaoSubstituiFaixaNova(t *testing.T) {
	wav, err := resources.ReadFile("web/bingo.wav")
	if err != nil {
		t.Fatal(err)
	}
	for _, initial := range []bool{false, true} {
		s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863"}
		if initial && postTrack(s, "", bytes.NewReader(wav)) != 200 {
			t.Fatal("faixa inicial")
		}
		expected := s.Music.ID
		reader, writer := io.Pipe()
		done := make(chan int, 1)
		go func() {
			defer reader.Close()
			done <- postTrack(s, expected, reader)
		}()
		// Entregue o cabeçalho e termine a segunda importação antes da primeira.
		if _, err := writer.Write(wav[:44]); err != nil {
			t.Fatal(err)
		}
		code := postTrack(s, expected, bytes.NewReader(wav))
		winner := s.Music
		_, err := writer.Write(wav[44:])
		writer.Close()
		if slow := <-done; slow != 409 || code != 200 || err != nil {
			t.Errorf("esperado %q: upload lento HTTP %d, rápido HTTP %d, erro %v", expected, slow, code, err)
		}
		checkCurrentTrack(t, s, winner)
	}
}
