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

// Valide os blocos RIFF e preserve WAV gravado em fluxo pelo FFmpeg.
func validWAV(file io.ReaderAt, size int64) bool {
	const unknown = 0xffffffff
	var buf [16]byte
	if _, err := file.ReadAt(buf[:12], 0); err != nil || musicType(buf[:12]) != "audio/wav" {
		return false
	}
	order := binary.LittleEndian
	end := size
	if declared := order.Uint32(buf[4:8]); declared != unknown {
		end = 8 + int64(declared)
	}
	if end > size || end < 44 {
		return false
	}
	var align int64
	hasData := false
	for offset := int64(12); offset < end; {
		if end-offset < 8 {
			return false
		}
		if _, err := file.ReadAt(buf[:8], offset); err != nil {
			return false
		}
		offset += 8
		kind := string(buf[:4])
		length := int64(order.Uint32(buf[4:8]))
		if kind == "data" && length == unknown {
			length = end - offset
		}
		if length > end-offset {
			return false
		}
		switch kind {
		case "fmt ":
			if length < 16 {
				return false
			}
			if _, err := file.ReadAt(buf[:], offset); err != nil {
				return false
			}
			format, channels := order.Uint16(buf[:2]), order.Uint16(buf[2:4])
			align = int64(order.Uint16(buf[12:14]))
			if format == 0 || channels == 0 || order.Uint32(buf[4:8]) == 0 || align == 0 {
				return false
			}
			if format == 1 || format == 3 {
				bits := int64(order.Uint16(buf[14:16]))
				if align != int64(channels)*((bits+7)/8) {
					return false
				}
			}
		case "data":
			if align == 0 || length == 0 || length%align != 0 {
				return false
			}
			hasData = true
		}
		// Os blocos seguintes começam em uma posição par.
		offset += length + length%2
	}
	return hasData
}

// Comprimento do quadro MPEG Layer III, incluindo o byte opcional de preenchimento.
func mp3FrameSize(header []byte) int {
	version := (header[1] >> 3) & 3
	rateIndex := (header[2] >> 2) & 3
	bitrateIndex := header[2] >> 4
	if header[0] != 0xff || header[1]&0xe6 != 0xe2 || version == 1 ||
		rateIndex == 3 || bitrateIndex == 0 || bitrateIndex == 15 {
		return 0
	}
	rate := [...]int{44100, 48000, 32000}[rateIndex]
	padding := int(header[2] >> 1 & 1)
	if version == 3 {
		kbps := [...]int{0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320}
		return 144000*kbps[bitrateIndex]/rate + padding
	}
	kbps := [...]int{0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160}
	if version == 0 { // MPEG-2.5
		rate /= 4
	} else {
		rate /= 2
	}
	return 72000*kbps[bitrateIndex]/rate + padding
}

func validMP3(file io.ReaderAt, size int64) bool {
	reader := bufio.NewReader(io.NewSectionReader(file, 0, size))
	hasFrame := false
	for size > 0 {
		header, err := reader.Peek(10)
		if err != nil {
			return false
		}
		length := 0
		switch {
		case string(header[:3]) == "ID3":
			// ID3v2 guarda o tamanho em quatro grupos de sete bits.
			for _, digit := range header[6:10] {
				if digit >= 128 {
					return false
				}
				length = length*128 + int(digit)
			}
			length += 10
			if header[3] == 4 && header[5]&0x10 != 0 {
				length += 10
			}
		case string(header[:3]) == "TAG" && size == 128, string(header[:8]) == "APETAGEX":
			return hasFrame
		default:
			length = mp3FrameSize(header)
			if length == 0 {
				return false
			}
			hasFrame = true
		}
		if int64(length) > size {
			return false
		}
		if _, err := reader.Discard(length); err != nil {
			return false
		}
		size -= int64(length)
	}
	return hasFrame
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
	incomplete := copyErr == nil && (contentType == "audio/wav" && !validWAV(temp, written) ||
		contentType == "audio/mpeg" && !validMP3(temp, written))
	closeErr := temp.Close()
	var tooLarge *http.MaxBytesError
	if errors.As(copyErr, &tooLarge) {
		http.Error(w, "O arquivo excede 48 MB.", http.StatusRequestEntityTooLarge)
		return
	}
	if incomplete && closeErr == nil {
		http.Error(w, "O arquivo de áudio está incompleto ou inválido.", http.StatusUnsupportedMediaType)
		return
	}
	if copyErr != nil || closeErr != nil || os.Rename(temp.Name(), destination) != nil {
		http.Error(w, "Não foi possível copiar a faixa para o perfil local.", http.StatusInternalServerError)
		return
	}
	s.Lock()
	defer s.Unlock()
	previous := s.Music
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
