package main

import (
	"archive/zip"
	"bytes"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"
)

func TestReimportarAPKRecuperaMidiasDoPerfil(t *testing.T) {
	const video = "\x00\x00\x00\x14ftypisom\x00\x00\x00\x01isom"
	const audio = "RIFF\x04\x00\x00\x00WAVE"
	const image = "\x89PNG\r\n\x1a\n"
	apk, err := os.ReadFile(writeUpdateZIP(t, map[string]string{
		"assets/kiara/espera.mp4":           video,
		"assets/kiara/audio/bingo.wav":      audio,
		"assets/kiara/animals/avestruz.png": image,
	}))
	if err != nil {
		t.Fatal(err)
	}
	s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863"}
	routes := s.routes()
	origin := "http://" + s.address
	upload := func() {
		t.Helper()
		request := httptest.NewRequest(http.MethodPost, origin+"/api/visual/importar", bytes.NewReader(apk))
		request.Header.Set("Origin", origin)
		response := httptest.NewRecorder()
		routes.ServeHTTP(response, request)
		if response.Code != http.StatusOK {
			t.Fatal(response.Code, response.Body)
		}
	}
	upload()
	dir := filepath.Join(s.dir, "media", "android", s.Visual.Bundle)
	intact := filepath.Join(dir, "animal-01.png")
	before, err := os.Stat(intact)
	if err != nil {
		t.Fatal(err)
	}
	if err := os.Remove(filepath.Join(dir, "espera.mp4")); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dir, "bingo.wav"), make([]byte, len(audio)), 0600); err != nil {
		t.Fatal(err)
	}
	upload()
	after, err := os.Stat(intact)
	if err != nil || !os.SameFile(before, after) {
		t.Fatal("A ilustração íntegra foi substituída", err)
	}
	for file, want := range map[string]string{"espera.mp4": video, "bingo.wav": audio, "animal-01.png": image} {
		response := httptest.NewRecorder()
		routes.ServeHTTP(response, httptest.NewRequest(http.MethodGet, origin+"/media/original/"+file, nil))
		if response.Code != http.StatusOK || response.Body.String() != want {
			t.Errorf("Mídia %s indisponível ou alterada após a reimportação (HTTP %d)", file, response.Code)
		}
	}
}

func TestOriginalMediaImport(t *testing.T) {
	s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863", status: map[string]string{}}
	routes := s.routes()
	origin := "http://" + s.address
	// Apenas o cabeçalho do contêiner é necessário para testar a cópia e as requisições parciais.
	const video = "\x00\x00\x00\x14ftypisom\x00\x00\x00\x00isom"
	importAPK := func(clip string) string {
		t.Helper()
		var data bytes.Buffer
		archive := zip.NewWriter(&data)
		for _, name := range []string{"espera.mp4", "resultados.mp4", "vinhetas/abertura.mp4"} {
			entry, err := archive.Create("assets/kiara/" + name)
			if err != nil {
				t.Fatal(err)
			}
			if _, err := entry.Write([]byte(clip)); err != nil {
				t.Fatal(err)
			}
		}
		if err := archive.Close(); err != nil {
			t.Fatal(err)
		}
		r := httptest.NewRequest("POST", origin+"/api/visual/importar", &data)
		r.Header.Set("Origin", origin)
		w := httptest.NewRecorder()
		routes.ServeHTTP(w, r)
		if w.Code != http.StatusOK || !s.Visual.OriginalMedia || len(s.Visual.Present) != 3 {
			t.Fatal(w.Code, w.Body)
		}
		return s.Visual.Bundle
	}
	first := importAPK(video)
	dir := filepath.Join(s.dir, "media", "android", first)
	if err := os.Remove(filepath.Join(dir, "espera.mp4")); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dir, "resultados.mp4"), make([]byte, len(video)), 0600); err != nil {
		t.Fatal(err)
	}
	if importAPK(video) != first {
		t.Fatal("o mesmo APK gerou identificadores diferentes")
	}
	for _, name := range s.Visual.Present {
		if b, err := os.ReadFile(filepath.Join(dir, name)); err != nil || string(b) != video {
			t.Errorf("a reimportação não recuperou %s: %v", name, err)
		}
	}

	next := importAPK(video + "novo")
	for query, code := range map[string]int{"?v=" + first: 404, "?v=" + next: 206, "": 206} {
		r := httptest.NewRequest("GET", origin+"/media/original/espera.mp4"+query, nil)
		r.Header.Set("Range", "bytes=20-23")
		w := httptest.NewRecorder()
		routes.ServeHTTP(w, r)
		if w.Code != code || code == 206 && w.Body.String() != "novo" {
			t.Errorf("pedido %q recebeu HTTP %d, conteúdo %q", query, w.Code, w.Body.String())
		}
	}
}
