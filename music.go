package main

import (
	"bufio"
	"crypto/rand"
	"encoding/binary"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"os"
	"path"
	"path/filepath"
	"regexp"
	"strings"
	"time"
	"unicode"
)

const maxMusicBytes = 48 << 20
const musicChanged = "A faixa mudou em outra janela. Confira a música atual antes de continuar."

type Music struct {
	ID, Name, ContentType string
	Enabled               bool
	Volume                int
}

var musicID = regexp.MustCompile(`^[A-Z2-7]{26}$`)

func (s *Studio) musicPath(id string) string {
	if !musicID.MatchString(id) {
		return ""
	}
	return filepath.Join(s.dir, "media", "musica", id)
}

func (s *Studio) saveMusic(next Music) error {
	previous := s.Music
	s.Music = next
	if err := s.save(); err != nil {
		s.Music = previous
		return errors.New("Não foi possível salvar a música no perfil local.")
	}
	return nil
}

func musicType(header []byte) string {
	if len(header) < 12 {
		return ""
	}
	if string(header[:4]) == "RIFF" && string(header[8:12]) == "WAVE" {
		return "audio/wav"
	}
	if string(header[:3]) == "ID3" || header[0] == 0xff && header[1]&0xe6 == 0xe2 {
		return "audio/mpeg"
	}
	return ""
}

// O tamanho ID3v2 usa sete bits por byte e exclui o cabeçalho e o rodapé.
func id3Size(header []byte) int64 {
	if string(header[:3]) != "ID3" {
		return 0
	}
	var length int64
	for _, b := range header[6:10] {
		length = length<<7 | int64(b&0x7f)
	}
	if header[3] == 4 && header[5]&0x10 != 0 {
		length += 10
	}
	return 10 + length
}

// Leia os blocos RIFF antes de substituir a faixa existente. O tamanho total
// correto não garante que o WAV tenha amostras ou que o bloco data esteja inteiro.
func completeWAV(file io.ReaderAt, written int64, declared uint32) bool {
	const unknown = 0xffffffff
	limit := written
	if declared != unknown {
		limit = int64(declared) + 8
	}
	if limit > written || limit < 44 {
		return false
	}
	blocks := bufio.NewReader(io.NewSectionReader(file, 12, limit-12))
	var block [8]byte
	var alignment int64
	for left := limit - 12; left >= 8; {
		if _, err := io.ReadFull(blocks, block[:]); err != nil {
			return false
		}
		left -= 8
		size := int64(binary.LittleEndian.Uint32(block[4:]))
		switch string(block[:4]) {
		case "fmt ":
			format, err := blocks.Peek(16)
			if size < 16 || err != nil || binary.LittleEndian.Uint16(format[2:]) == 0 || binary.LittleEndian.Uint32(format[4:]) == 0 {
				return false
			}
			alignment = int64(binary.LittleEndian.Uint16(format[12:]))
		case "data":
			if size == unknown {
				size = left
			}
			return alignment > 0 && size >= alignment && size <= left
		}
		size += size % 2 // Os blocos começam em uma posição par.
		if size > left {
			return false
		}
		if _, err := blocks.Discard(int(size)); err != nil {
			return false
		}
		left -= size
	}
	return false
}

func (s *Studio) uploadMusic(w http.ResponseWriter, r *http.Request) {
	if r.Header.Get("Origin") != "http://"+s.address || r.Header.Get("Content-Type") != "application/octet-stream" {
		http.Error(w, "Origem inválida.", http.StatusForbidden)
		return
	}
	name := path.Base(strings.ReplaceAll(r.URL.Query().Get("nome"), `\`, "/"))
	name = strings.TrimSpace(strings.Map(func(r rune) rune {
		if unicode.IsControl(r) {
			return -1
		}
		return r
	}, name))
	if name == "" || name == "." || name == "/" || len(name) > 255 {
		http.Error(w, "Escolha um arquivo de música com nome válido.", http.StatusBadRequest)
		return
	}
	if r.ContentLength > maxMusicBytes {
		http.Error(w, "O arquivo excede 48 MB.", http.StatusRequestEntityTooLarge)
		return
	}
	body := bufio.NewReader(http.MaxBytesReader(w, r.Body, maxMusicBytes))
	header, _ := body.Peek(12)
	contentType := musicType(header)
	if contentType == "" {
		http.Error(w, "Escolha um arquivo MP3 ou WAV válido.", http.StatusUnsupportedMediaType)
		return
	}
	var riffSize uint32
	var tagSize int64
	if contentType == "audio/wav" {
		riffSize = binary.LittleEndian.Uint32(header[4:8])
	} else {
		tagSize = id3Size(header)
	}
	id := rand.Text()
	destination := s.musicPath(id)
	if err := os.MkdirAll(filepath.Dir(destination), 0700); err != nil {
		http.Error(w, "A pasta de música local está indisponível.", http.StatusInternalServerError)
		return
	}
	temp, err := os.CreateTemp(filepath.Dir(destination), ".importar-*")
	if err != nil {
		http.Error(w, "Não foi possível iniciar a importação.", http.StatusInternalServerError)
		return
	}
	defer os.Remove(temp.Name())
	written, copyErr := io.Copy(temp, body)
	incomplete := copyErr == nil && (contentType == "audio/wav" && !completeWAV(temp, written, riffSize) ||
		tagSize > 0 && written < tagSize+4)
	closeErr := temp.Close()
	var tooLarge *http.MaxBytesError
	if errors.As(copyErr, &tooLarge) {
		http.Error(w, "O arquivo excede 48 MB.", http.StatusRequestEntityTooLarge)
		return
	}
	if incomplete && closeErr == nil {
		http.Error(w, "O arquivo está incompleto ou sem áudio. Confira a faixa escolhida.", http.StatusUnsupportedMediaType)
		return
	}
	if copyErr != nil || closeErr != nil || os.Rename(temp.Name(), destination) != nil {
		http.Error(w, "Não foi possível copiar a faixa para o perfil local.", http.StatusInternalServerError)
		return
	}
	s.Lock()
	defer s.Unlock()
	previous := s.Music
	if query := r.URL.Query(); query.Has("faixa") && query.Get("faixa") != previous.ID {
		_ = os.Remove(destination)
		http.Error(w, musicChanged, http.StatusConflict)
		return
	}
	next := Music{ID: id, Name: name, ContentType: contentType, Volume: previous.Volume}
	if err := s.saveMusic(next); err != nil {
		_ = os.Remove(destination)
		http.Error(w, err.Error(), http.StatusInternalServerError)
		return
	}
	if previous.ID != "" {
		_ = os.Remove(s.musicPath(previous.ID))
	}
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(s.state(time.Now()))
}

func (s *Studio) serveMusic(w http.ResponseWriter, r *http.Request) {
	s.Lock()
	track := s.Music
	if track.ID == "" || r.URL.Query().Get("faixa") != track.ID {
		s.Unlock()
		http.NotFound(w, r)
		return
	}
	f, err := os.Open(s.musicPath(track.ID))
	s.Unlock()
	if err != nil {
		http.NotFound(w, r)
		return
	}
	defer f.Close()
	info, err := f.Stat()
	if err != nil || !info.Mode().IsRegular() || track.ContentType != "audio/mpeg" && track.ContentType != "audio/wav" {
		http.NotFound(w, r)
		return
	}
	w.Header().Set("Content-Type", track.ContentType)
	w.Header().Set("X-Content-Type-Options", "nosniff")
	w.Header().Set("Cross-Origin-Resource-Policy", "same-origin")
	http.ServeContent(w, r, track.Name, info.ModTime(), f)
}
