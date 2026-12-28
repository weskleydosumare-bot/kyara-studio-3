package main

import (
	"bytes"
	"context"
	"encoding/binary"
	"encoding/json"
	"errors"
	"image"
	"io"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"time"
	"unicode"
	"unicode/utf16"
	"unicode/utf8"

	_ "golang.org/x/image/webp"
)

const guessUploadLimit = 12 << 20

func guessTextFile(data []byte) (string, bool) {
	var endian binary.ByteOrder
	switch {
	case bytes.HasPrefix(data, []byte{0xff, 0xfe}):
		endian = binary.LittleEndian
	case bytes.HasPrefix(data, []byte{0xfe, 0xff}):
		endian = binary.BigEndian
	}
	if endian != nil {
		data = data[2:]
		if len(data)%2 != 0 {
			return "", false
		}
		units := make([]uint16, len(data)/2)
		for i := range units {
			units[i] = endian.Uint16(data[i*2:])
		}
		data = []byte(string(utf16.Decode(units)))
	}
	if !utf8.Valid(data) {
		return "", false
	}
	text := strings.TrimPrefix(string(data), "\ufeff")
	for _, value := range text {
		if value == unicode.ReplacementChar || unicode.IsControl(value) && !unicode.IsSpace(value) {
			return "", false
		}
	}
	return text, true
}

func (s *Studio) readGuessUpload(w http.ResponseWriter, r *http.Request) {
	if !s.guardianOrigin(w, r) {
		return
	}
	if !s.guessImport.TryLock() {
		http.Error(w, "Já existe um arquivo de palpites em leitura.", http.StatusTooManyRequests)
		return
	}
	defer s.guessImport.Unlock()
	data, err := io.ReadAll(http.MaxBytesReader(w, r.Body, guessUploadLimit))
	if err != nil {
		http.Error(w, "O arquivo deve ter até 12 MB.", http.StatusRequestEntityTooLarge)
		return
	}
	if len(data) == 0 {
		http.Error(w, "O arquivo está vazio.", http.StatusBadRequest)
		return
	}
	var text string
	mime := http.DetectContentType(data)
	switch mime {
	case "image/jpeg", "image/png", "image/webp", "application/pdf":
		if mime != "application/pdf" {
			cfg, _, err := image.DecodeConfig(bytes.NewReader(data))
			if err != nil || int64(cfg.Width)*int64(cfg.Height) > 24_000_000 {
				http.Error(w, "Use uma foto JPG, PNG ou WebP válida de até 24 megapixels.", http.StatusUnprocessableEntity)
				return
			}
		}
		var status int
		text, status, err = s.guessDocumentText(r.Context(), mime, data)
		if err != nil {
			http.Error(w, err.Error(), status)
			return
		}
	default:
		var ok bool
		text, ok = guessTextFile(data)
		if !ok {
			http.Error(w, "Use uma foto JPG, PNG ou WebP, PDF ou TXT em UTF-8 ou UTF-16.", http.StatusUnsupportedMediaType)
			return
		}
	}
	now := time.Now().In(zone)
	s.Lock()
	agenda := s.agenda(now)
	s.Unlock()
	parsed, err := interpretGuessText(text, agenda, day(now))
	guesses, ignored := parsed.Items, len(parsed.Ignored)
	if err != nil || len(guesses) == 0 {
		message := "Nenhuma linha de palpite foi reconhecida no arquivo."
		if err != nil {
			message = err.Error()
		}
		http.Error(w, message, http.StatusUnprocessableEntity)
		return
	}
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	json.NewEncoder(w).Encode(struct {
		Day, Text      string
		Count, Ignored int
	}{day(now), formatGuessLines(guesses), len(guesses), ignored})
}

func (s *Studio) guessDocumentText(contextParent context.Context, mime string, data []byte) (string, int, error) {
	motor := filepath.Join(s.dir, "motor")
	runtime := filepath.Join(motor, "venv", "Scripts", "python.exe")
	if _, err := os.Stat(runtime); err != nil {
		return "", http.StatusServiceUnavailable, errors.New("O motor de leitura ainda está sendo preparado neste perfil.")
	}
	dir, err := os.MkdirTemp("", "kyara-palpites-")
	if err != nil {
		return "", http.StatusInternalServerError, errors.New("Não foi possível preparar a leitura local.")
	}
	defer os.RemoveAll(dir)
	script := filepath.Join(dir, "ler_palpites.py")
	input := filepath.Join(dir, "arquivo")
	source, err := resources.ReadFile("motor/palpites_ocr.py")
	if err != nil || os.WriteFile(script, source, 0600) != nil || os.WriteFile(input, data, 0600) != nil {
		return "", http.StatusInternalServerError, errors.New("Não foi possível preparar a leitura local.")
	}
	ctx, cancel := context.WithTimeout(contextParent, 105*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, runtime, "-I", script, motor, input, mime)
	cmd.Dir = dir
	cmd.Env = append(motorEnvironment(), "OMP_NUM_THREADS=1", "OPENBLAS_NUM_THREADS=1")
	hide(cmd)
	out, err := cmd.Output()
	if ctx.Err() != nil {
		return "", http.StatusGatewayTimeout, errors.New("A leitura local excedeu o tempo esperado. Use uma foto mais nítida ou divida o PDF.")
	}
	for line := range strings.SplitSeq(string(out), "\n") {
		payload, ok := strings.CutPrefix(strings.TrimSpace(line), "KYARA_PALPITES ")
		if !ok {
			continue
		}
		var result struct{ Text, Error string }
		if json.Unmarshal([]byte(payload), &result) == nil {
			if result.Error != "" {
				return "", http.StatusUnprocessableEntity, errors.New(result.Error)
			}
			if err == nil {
				return result.Text, http.StatusOK, nil
			}
		}
	}
	return "", http.StatusUnprocessableEntity, errors.New("O leitor local não conseguiu extrair texto desse arquivo.")
}
