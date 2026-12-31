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

type Music struct {
	ID, Name, ContentType string
	Enabled               bool
	Volume                int
}

var musicID = regexp.MustCompile(`^[A-Z2-7]{26}$`)
var errMusicChanged = errors.New("A música ou seus ajustes mudaram. Confira a faixa antes de continuar.")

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
			if size < 16 || err != nil || binary.LittleEndian.Uint16(format) == 0 ||
				binary.LittleEndian.Uint16(format[2:]) == 0 || binary.LittleEndian.Uint32(format[4:]) == 0 {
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
	query := r.URL.Query()
	name := path.Base(strings.ReplaceAll(query.Get("nome"), `\`, "/"))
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
	if contentType == "audio/wav" {
		riffSize = binary.LittleEndian.Uint32(header[4:8])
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
	incompleteWAV := copyErr == nil && contentType == "audio/wav" && !completeWAV(temp, written, riffSize)
	incompleteMP3 := copyErr == nil && contentType == "audio/mpeg" && !mp3HasFrame(temp, written)
	closeErr := temp.Close()
	var tooLarge *http.MaxBytesError
	if errors.As(copyErr, &tooLarge) {
		http.Error(w, "O arquivo excede 48 MB.", http.StatusRequestEntityTooLarge)
		return
	}
	if copyErr != nil || closeErr != nil {
		http.Error(w, "Não foi possível copiar a faixa para o perfil local.", http.StatusInternalServerError)
		return
	}
	if incompleteWAV {
		http.Error(w, "O arquivo WAV está incompleto.", http.StatusUnsupportedMediaType)
		return
	}
	if incompleteMP3 {
		http.Error(w, "Escolha um arquivo MP3 ou WAV válido.", http.StatusUnsupportedMediaType)
		return
	}
	s.Lock()
	defer s.Unlock()
	previous := s.Music
	// A faixa pode ter mudado durante o envio. Esperado vazio indica perfil sem faixa.
	expect := "esperado"
	if !query.Has(expect) {
		expect = "faixa"
	}
	if query.Has(expect) && query.Get(expect) != previous.ID {
		http.Error(w, errMusicChanged.Error(), http.StatusConflict)
		return
	}
	if err := os.Rename(temp.Name(), destination); err != nil {
		http.Error(w, "Não foi possível gravar a faixa no perfil local.", http.StatusInternalServerError)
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
	defer func() {
		f.Close()
		// No Windows, a exclusão pode ter falhado enquanto a faixa estava aberta.
		s.Lock()
		retired := s.Music.ID != track.ID
		s.Unlock()
		if retired {
			_ = os.Remove(f.Name())
		}
	}()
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
