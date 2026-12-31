package main

import (
	"archive/zip"
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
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
		return bytes.HasPrefix(data, []byte("\x89PNG\r\n\x1a\n"))
	case ".wav":
		return len(data) >= 12 && string(data[:4]) == "RIFF" && string(data[8:12]) == "WAVE"
	case ".mp4":
		return len(data) >= 12 && string(data[4:8]) == "ftyp"
	}
	return false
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
	staged, err := os.MkdirTemp(media, ".import-")
	if err != nil {
		return "", nil, err
	}
	defer os.RemoveAll(staged)
	present := []string{}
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
			return "", nil, errors.New("Mídia do APK não reconhecida")
		}
		total += int64(len(b))
		if total > 16<<20 {
			return "", nil, errors.New("Mídias excedem o limite de importação")
		}
		if e = os.WriteFile(filepath.Join(staged, name), b, 0600); e != nil {
			return "", nil, e
		}
		present = append(present, name)
	}
	if !slices.Contains(present, "espera.mp4") || len(present) < 3 {
		return "", nil, errors.New("Este APK não contém as mídias originais da Kiara")
	}
	slices.Sort(present)
	digest := sha256.Sum256(data)
	bundle := hex.EncodeToString(digest[:])
	if err := installOriginalMedia(staged, filepath.Join(media, bundle), present); err != nil {
		return "", nil, err
	}
	return bundle, present, nil
}

func installOriginalMedia(staged, target string, present []string) error {
	dir, err := os.Lstat(target)
	if errors.Is(err, os.ErrNotExist) {
		return os.Rename(staged, target)
	}
	if err != nil {
		return err
	}
	if !dir.IsDir() {
		return errors.New("A pasta de mídias do APK está indisponível")
	}
	// O mesmo APK pode ser reimportado para reparar o perfil. Preserve os
	// arquivos íntegros, que podem estar em reprodução pelo OBS no Windows.
	for _, name := range present {
		source := filepath.Join(staged, name)
		destination := filepath.Join(target, name)
		info, err := os.Lstat(destination)
		if err == nil && info.Mode().IsRegular() && info.Size() <= maxOriginalFileBytes {
			saved, err := os.ReadFile(destination)
			if err != nil {
				return err
			}
			expected, err := os.ReadFile(source)
			if err != nil {
				return err
			}
			if bytes.Equal(saved, expected) {
				continue
			}
		}
		if err := os.Rename(source, destination); err != nil {
			return err
		}
	}
	return nil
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
	version := r.URL.Query().Get("v")
	if !known || !present || !validDigest(bundle, 32) || (version != "" && version != bundle) {
		http.NotFound(w, r)
		return
	}
	w.Header().Set("Cross-Origin-Resource-Policy", "same-origin")
	http.ServeFile(w, r, filepath.Join(s.dir, "media", "android", bundle, name))
}
