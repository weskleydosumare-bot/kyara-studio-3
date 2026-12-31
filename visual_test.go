package main

import (
	"archive/zip"
	"bytes"
	"encoding/binary"
	"image"
	"image/png"
	"net/http/httptest"
	"os"
	"path/filepath"
	"slices"
	"testing"
)

const testMP4Header = "\x00\x00\x00\x10ftypisom\x00\x00\x00\x00\x00\x00\x00\x10moov\x00\x00\x00\x08free"

func visualTestMP4(payload string) []byte {
	data := binary.BigEndian.AppendUint32([]byte(testMP4Header), uint32(8+len(payload)))
	return append(data, "mdat"+payload...)
}

func visualTestAPK(t *testing.T, extra string, content []byte) []byte {
	t.Helper()
	var data bytes.Buffer
	archive := zip.NewWriter(&data)
	add := func(name string, body []byte) {
		t.Helper()
		file, err := archive.Create("assets/kiara/" + name)
		if err != nil {
			t.Fatal(err)
		}
		if _, err := file.Write(body); err != nil {
			t.Fatal(err)
		}
	}
	for _, name := range []string{"espera", "resultados", "vinhetas/abertura"} {
		add(name+".mp4", visualTestMP4(name))
	}
	if extra != "" {
		add(extra, content)
	}
	if err := archive.Close(); err != nil {
		t.Fatal(err)
	}
	return data.Bytes()
}

func TestVisualReimportRestoresOriginalMedia(t *testing.T) {
	s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863", status: map[string]string{}}
	routes := s.routes()
	origin := "http://" + s.address
	apk := visualTestAPK(t, "", nil)
	upload := func() {
		t.Helper()
		r := httptest.NewRequest("POST", origin+"/api/visual/importar", bytes.NewReader(apk))
		r.Header.Set("Origin", origin)
		w := httptest.NewRecorder()
		routes.ServeHTTP(w, r)
		if w.Code != 200 {
			t.Fatal(w.Code, w.Body)
		}
	}
	upload()
	bundle := s.Visual.Bundle
	dir := filepath.Join(s.dir, "media", "android", bundle)
	intact := filepath.Join(dir, "abertura.mp4")
	before, err := os.Stat(intact)
	if err != nil {
		t.Fatal(err)
	}
	if err := os.Remove(filepath.Join(dir, "espera.mp4")); err != nil {
		t.Fatal(err)
	}
	// Mantenha o cabeçalho e o tamanho para detectar corrupção no conteúdo.
	if err := os.WriteFile(filepath.Join(dir, "resultados.mp4"), visualTestMP4("RESULTADOS"), 0600); err != nil {
		t.Fatal(err)
	}
	note := filepath.Join(dir, "nota.txt")
	if err := os.WriteFile(note, []byte("local"), 0600); err != nil {
		t.Fatal(err)
	}
	upload()
	upload()
	after, err := os.Stat(intact)
	if err != nil || !os.SameFile(before, after) {
		t.Fatal("Uma mídia íntegra foi substituída", err)
	}
	if s.Visual.Bundle != bundle || !slices.Equal(s.Visual.Present, []string{"abertura.mp4", "espera.mp4", "resultados.mp4"}) {
		t.Fatal("identidade do pacote alterada", s.Visual)
	}
	for _, name := range []string{"espera", "resultados"} {
		r := httptest.NewRequest("GET", origin+"/media/original/"+name+".mp4", nil)
		w := httptest.NewRecorder()
		routes.ServeHTTP(w, r)
		if w.Code != 200 || !bytes.Equal(w.Body.Bytes(), visualTestMP4(name)) {
			t.Errorf("%s não foi restaurado, HTTP %d", name, w.Code)
		}
	}
	if data, err := os.ReadFile(note); err != nil || string(data) != "local" {
		t.Fatal("arquivo alheio ao APK alterado", err)
	}
}

func TestVisualReimportRejectsDirectoryCollision(t *testing.T) {
	dir := t.TempDir()
	apk := visualTestAPK(t, "", nil)
	bundle, _, err := importOriginalAPK(dir, apk)
	if err != nil {
		t.Fatal(err)
	}
	folder := filepath.Join(dir, "media", "android", bundle)
	missing := filepath.Join(folder, "espera.mp4")
	if err := os.Remove(missing); err != nil {
		t.Fatal(err)
	}
	path := filepath.Join(folder, "resultados.mp4")
	if err := os.Remove(path); err != nil {
		t.Fatal(err)
	}
	if err := os.Mkdir(path, 0700); err != nil {
		t.Fatal(err)
	}
	if _, _, err := importOriginalAPK(dir, apk); err == nil {
		t.Fatal("a importação informou sucesso mesmo com uma pasta no lugar do vídeo")
	}
	if info, err := os.Stat(path); err != nil || !info.IsDir() {
		t.Fatal("a pasta em conflito foi removida", err)
	}
	if _, err := os.Stat(missing); !os.IsNotExist(err) {
		t.Fatal("um arquivo foi publicado antes da validação do pacote", err)
	}
	if err := os.Remove(path); err != nil {
		t.Fatal(err)
	}
	if _, _, err := importOriginalAPK(dir, apk); err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(missing); err != nil {
		t.Fatal("o reparo falhou após resolver o conflito", err)
	}
}

func TestVisualImportRejectsTruncatedMedia(t *testing.T) {
	s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863", status: map[string]string{}}
	origin := "http://" + s.address
	upload := func(apk []byte) int {
		r := httptest.NewRequest("POST", origin+"/api/visual/importar", bytes.NewReader(apk))
		r.Header.Set("Origin", origin)
		w := httptest.NewRecorder()
		s.visualAPI(w, r)
		return w.Code
	}
	var icon bytes.Buffer
	if err := png.Encode(&icon, image.NewRGBA(image.Rect(0, 0, 2, 2))); err != nil {
		t.Fatal(err)
	}
	if code := upload(visualTestAPK(t, "animals/leao.png", icon.Bytes())); code != 200 {
		t.Fatal(code)
	}
	active := s.Visual.Bundle
	wav := []byte(silentWAV(""))
	mp4 := visualTestMP4("encerramento")
	for name, data := range map[string][]byte{
		"animals/leao.png": icon.Bytes(), "audio/bingo.wav": wav, "vinhetas/encerramento.mp4": mp4,
	} {
		apk := visualTestAPK(t, name, data[:len(data)-1])
		if code := upload(apk); code != 400 || s.Visual.Bundle != active {
			t.Errorf("%s truncado, HTTP %d, pacote anterior preservado: %v", name, code, s.Visual.Bundle == active)
		}
	}
	reloaded := &Studio{dir: s.dir}
	if err := reloaded.load(); err != nil || reloaded.Visual.Bundle != active {
		t.Fatal("o perfil salvo perdeu as mídias anteriores", err)
	}
}

func TestVisualMP4Boxes(t *testing.T) {
	toEnd := testMP4Header + "\x00\x00\x00\x00mdatx"
	extended := testMP4Header + "\x00\x00\x00\x01mdat\x00\x00\x00\x00\x00\x00\x00\x11x"
	for _, data := range []string{toEnd, extended} {
		if !originalType("espera.mp4", []byte(data)) {
			t.Fatal("MP4 com tamanho especial recusado")
		}
	}
	for _, data := range []string{
		testMP4Header, toEnd[:len(toEnd)-1], extended[:len(extended)-1],
		testMP4Header[:16] + "\x00\x00\x00\x00mdatx",
		testMP4Header + "\x00\x00\x00\x01mdat",
		testMP4Header + "\x00\x00\x00\x07mdat",
		extended + "\x00",
	} {
		if originalType("espera.mp4", []byte(data)) {
			t.Errorf("MP4 incompleto aceito: %q", data)
		}
	}
}
