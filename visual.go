package main

import (
	"archive/zip"
	"bytes"
	"crypto/sha256"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"image/png"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"slices"
	"time"
)

type visualOptions struct {
	Paused, HidePrizes, Animate, OriginalMedia, Ambient bool
	Bundle                                              string   `json:",omitempty"`
	Present                                             []string `json:",omitempty"`
}

const maxOriginalFileBytes = 4 << 20

var originalAnimals = []string{"avestruz", "aguia", "burro", "borboleta", "cachorro", "cabra", "carneiro", "camelo", "cobra", "coelho", "cavalo", "elefante", "galo", "gato", "jacare", "leao", "macaco", "porco", "pavao", "peru", "touro", "tigre", "urso", "veado", "vaca"}

func originalFiles() map[string]string {
	files := map[string]string{
		"assets/kiara/espera.mp4": "espera.mp4", "assets/kiara/resultados.mp4": "resultados.mp4",
		"assets/kiara/vinhetas/abertura.mp4": "abertura.mp4", "assets/kiara/vinhetas/encerramento.mp4": "encerramento.mp4",
		"assets/kiara/audio/ambiente.wav": "ambiente.wav", "assets/kiara/audio/bingo.wav": "bingo.wav",
	}
	for i, name := range originalAnimals {
		files["assets/kiara/animals/"+name+".png"] = fmt.Sprintf("animal-%02d.png", i+1)
	}
	return files
}

func originalType(name string, data []byte) bool {
	switch filepath.Ext(name) {
	case ".png":
		cfg, err := png.DecodeConfig(bytes.NewReader(data))
		if err != nil || int64(cfg.Width)*int64(cfg.Height) > 16_000_000 {
			return false
		}
		_, err = png.Decode(bytes.NewReader(data))
		return err == nil
	case ".wav":
		return musicType(data) == "audio/wav" && validWAV(bytes.NewReader(data), int64(len(data)))
	case ".mp4":
		return validMP4Boxes(data)
	}
	return false
}

// Confere os limites das caixas principais. O navegador decodifica o vídeo.
func validMP4Boxes(data []byte) bool {
	if len(data) < 8 || string(data[4:8]) != "ftyp" {
		return false
	}
	var hasMovie, hasMedia bool
	for len(data) >= 8 {
		header := uint64(8)
		size := uint64(binary.BigEndian.Uint32(data))
		switch size {
		case 0:
			size = uint64(len(data)) // A última caixa pode ocupar o restante do arquivo.
		case 1:
			if len(data) < 16 {
				return false
			}
			header = 16
			size = binary.BigEndian.Uint64(data[8:16])
		}
		if size < header || size > uint64(len(data)) {
			return false
		}
		switch string(data[4:8]) {
		case "ftyp":
			if size-header < 8 {
				return false
			}
		case "moov":
			hasMovie = hasMovie || size > header
		case "mdat":
			hasMedia = hasMedia || size > header
		}
		data = data[size:]
	}
	return len(data) == 0 && hasMovie && hasMedia
}

func originalFileMatches(path string, expected []byte) (bool, error) {
	info, err := os.Lstat(path)
	if errors.Is(err, os.ErrNotExist) {
		return false, nil
	}
	if err != nil {
		return false, err
	}
	if !info.Mode().IsRegular() {
		return false, errors.New("Há uma pasta ou um link no lugar da mídia " + filepath.Base(path))
	}
	if info.Size() != int64(len(expected)) {
		return false, nil
	}
	current, err := os.ReadFile(path)
	return bytes.Equal(current, expected), err
}

func importOriginalAPK(dir string, data []byte) (string, []string, error) {
	if len(data) > 12<<20 {
		return "", nil, errors.New("O APK excede 12 MB")
	}
	archive, err := zip.NewReader(bytes.NewReader(data), int64(len(data)))
	if err != nil {
		return "", nil, errors.New("APK inválido")
	}
	allowed := originalFiles()
	if len(archive.File) > 5000 {
		return "", nil, errors.New("APK com entradas excessivas")
	}
	media := filepath.Join(dir, "media", "android")
	if err = os.MkdirAll(media, 0700); err != nil {
		return "", nil, err
	}
	digest := sha256.Sum256(data)
	bundle := hex.EncodeToString(digest[:])
	target := filepath.Join(media, bundle)
	targetInfo, err := os.Lstat(target)
	if err != nil && !errors.Is(err, os.ErrNotExist) {
		return "", nil, err
	}
	if targetInfo != nil && !targetInfo.IsDir() {
		return "", nil, errors.New("A pasta de mídias do APK está indisponível")
	}
	staged, err := os.MkdirTemp(media, ".import-")
	if err != nil {
		return "", nil, err
	}
	defer os.RemoveAll(staged)
	present := []string{}
	var repairs []string
	var total int64
	for _, file := range archive.File {
		name, known := allowed[file.Name]
		if !known {
			continue
		}
		if slices.Contains(present, name) || file.UncompressedSize64 > maxOriginalFileBytes || !file.Mode().IsRegular() {
			return "", nil, errors.New("Mídia inválida ou duplicada no APK")
		}
		stream, e := file.Open()
		if e != nil {
			return "", nil, e
		}
		b, e := io.ReadAll(io.LimitReader(stream, maxOriginalFileBytes+1))
		stream.Close()
		if e != nil || len(b) > maxOriginalFileBytes || !originalType(name, b) {
			return "", nil, fmt.Errorf("Confira o arquivo %s no APK. A mídia está incompleta ou em formato incompatível.", file.Name)
		}
		total += int64(len(b))
		if total > 16<<20 {
			return "", nil, errors.New("Mídias excedem o limite de importação")
		}
		present = append(present, name)
		if targetInfo != nil {
			matches, err := originalFileMatches(filepath.Join(target, name), b)
			if err != nil {
				return "", nil, err
			}
			if matches {
				continue
			}
			repairs = append(repairs, name)
		}
		if e = os.WriteFile(filepath.Join(staged, name), b, 0600); e != nil {
			return "", nil, e
		}
	}
	if !slices.Contains(present, "espera.mp4") || len(present) < 3 {
		return "", nil, errors.New("Este APK não contém as mídias originais da Kiara")
	}
	slices.Sort(present)
	if targetInfo == nil {
		if err := os.Rename(staged, target); err != nil {
			return "", nil, err
		}
	}
	// Só publique reparos depois de validar todo o APK. Cada troca instala um
	// arquivo completo e uma nova tentativa retoma os reparos pendentes.
	for _, name := range repairs {
		if err := os.Rename(filepath.Join(staged, name), filepath.Join(target, name)); err != nil {
			return "", nil, err
		}
	}
	return bundle, present, nil
}

func (s *Studio) visualAPI(w http.ResponseWriter, r *http.Request) {
	if r.Method != "POST" || r.Header.Get("Origin") != "http://"+s.address {
		http.Error(w, "Origem inválida", 403)
		return
	}
	if r.URL.Path == "/api/visual/importar" {
		s.visualImport.Lock()
		defer s.visualImport.Unlock()
		data, err := io.ReadAll(http.MaxBytesReader(w, r.Body, 12<<20))
		if err != nil {
			http.Error(w, "O APK excede 12 MB", 413)
			return
		}
		bundle, present, err := importOriginalAPK(s.dir, data)
		if err != nil {
			http.Error(w, err.Error(), 400)
			return
		}
		s.Lock()
		before := s.Visual
		s.Visual.Bundle, s.Visual.Present, s.Visual.OriginalMedia, s.Visual.Animate = bundle, present, true, true
		err = s.save()
		if err != nil {
			s.Visual = before
		}
		s.Unlock()
		if err != nil {
			http.Error(w, "Não foi possível salvar as mídias", 500)
			return
		}
	} else {
		var input struct{ Paused, HidePrizes, Animate, OriginalMedia, Ambient bool }
		if !mobileRead(w, r, &input, 4096) {
			return
		}
		s.Lock()
		before := s.Visual
		s.Visual.Paused, s.Visual.HidePrizes = input.Paused, input.HidePrizes
		s.Visual.Animate, s.Visual.OriginalMedia, s.Visual.Ambient = input.Animate, input.OriginalMedia, input.Ambient
		err := s.save()
		if err != nil {
			s.Visual = before
		}
		s.Unlock()
		if err != nil {
			http.Error(w, "Não foi possível salvar o visual", 500)
			return
		}
	}
	s.Lock()
	body, err := json.Marshal(s.state(time.Now()))
	s.Unlock()
	if err != nil {
		http.Error(w, "Estado indisponível", 500)
		return
	}
	w.Header().Set("Content-Type", "application/json")
	_, _ = w.Write(body)
}

func (s *Studio) serveOriginal(w http.ResponseWriter, r *http.Request) {
	name := r.PathValue("file")
	known := false
	for _, allowed := range originalFiles() {
		known = known || allowed == name
	}
	s.Lock()
	bundle := s.Visual.Bundle
	present := slices.Contains(s.Visual.Present, name)
	s.Unlock()
	if !known || !present || !validDigest(bundle, 32) {
		http.NotFound(w, r)
		return
	}
	w.Header().Set("Cross-Origin-Resource-Policy", "same-origin")
	http.ServeFile(w, r, filepath.Join(s.dir, "media", "android", bundle, name))
}
