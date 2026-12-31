package main

import (
	"bytes"
	"encoding/json"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"
)

func postCrop(t *testing.T, s *Studio, previous *[4]float64, next [4]float64, want int) {
	t.Helper()
	prior := s.Settings
	a := Action{Op: "crop", CaptureID: s.captureID, PreviewID: s.previewID,
		ExpectedCrop: previous, Settings: Preferences{Crop: next}}
	payload, err := json.Marshal(a)
	if err != nil {
		t.Fatal(err)
	}
	origin := "http://" + s.address
	r := httptest.NewRequest("POST", origin+"/api/action", bytes.NewReader(payload))
	r.Header.Set("Origin", origin)
	r.Header.Set("Content-Type", "application/json")
	w := httptest.NewRecorder()
	s.routes().ServeHTTP(w, r)
	if want == 200 {
		prior.Crop = next
	}
	if w.Code != want || s.Settings != prior {
		t.Fatalf("HTTP %d, esperado %d, recorte %v, esperado %v", w.Code, want, s.Settings.Crop, prior.Crop)
	}
	reopened := &Studio{dir: s.dir}
	if err := reopened.load(); err != nil || reopened.Settings != prior {
		t.Fatal("o perfil local não preservou o recorte e os demais ajustes", err, reopened.Settings)
	}
}

func TestRecortePreservaEdicaoDeOutraJanela(t *testing.T) {
	full := [4]float64{}
	first := [4]float64{.12345678901234567, .1, .7, .8}
	second := [4]float64{.2, .2, .6, .6}
	for name, stale := range map[string][4]float64{"alterar": {.3, .2, .5, .6}, "limpar": full} {
		t.Run(name, func(t *testing.T) {
			s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863",
				status: map[string]string{"reader": handle}, captureID: "canal", previewID: "quadro"}
			postCrop(t, s, &full, first, 200)
			postCrop(t, s, &first, second, 200)
			postCrop(t, s, &first, stale, 409)
			postCrop(t, s, &second, full, 200)
			postCrop(t, s, &second, first, 409)
			postCrop(t, s, nil, first, 200)
			postCrop(t, s, nil, full, 200)
		})
	}
}

func TestRecortePreservaAjustesEmFalha(t *testing.T) {
	s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863",
		status: map[string]string{"reader": handle}, captureID: "canal", previewID: "quadro"}
	current := [4]float64{.1, .1, .8, .8}
	postCrop(t, s, &[4]float64{}, current, 200)
	postCrop(t, s, &current, [4]float64{0, 0, .02, .5}, 409)
	postCrop(t, s, &current, [4]float64{.1, .1, .8, 1}, 409)
	// Impeça a gravação do próximo perfil sem tocar no arquivo salvo.
	if err := os.Mkdir(filepath.Join(s.dir, "estudio.json.tmp"), 0700); err != nil {
		t.Fatal(err)
	}
	postCrop(t, s, &current, [4]float64{.2, .2, .5, .5}, 409)
	postCrop(t, s, &current, [4]float64{}, 409)
}
