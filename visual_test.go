package main

import (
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
