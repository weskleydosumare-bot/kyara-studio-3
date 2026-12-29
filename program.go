package main

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"sort"
	"strings"
)

type programPrize struct {
	Prize          int
	Number, Origin string
	At             int64
	Reader         string `json:",omitempty"`
	ReadAt         int64  `json:",omitempty"`
}

type programRound struct {
	Name, Day, Time string
	Prizes          []programPrize
}

type programCapture struct {
	SHA256, Scene        string
	At                   int64
	Port                 int
	Recording, Streaming bool
	Rounds               []programRound
}

// Só oferece capturas locais do Programa, identificadas pelo resumo do PNG.
// Nunca usa um caminho fornecido no relatório ou pelo navegador.
func (s *Studio) programHistory(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Cross-Origin-Resource-Policy", "same-origin")
	w.Header().Set("X-Content-Type-Options", "nosniff")
	folder, err := os.OpenRoot(filepath.Join(s.dir, "guardian-programa"))
	if err != nil && !os.IsNotExist(err) {
		http.Error(w, "Não foi possível abrir as capturas do Programa.", 500)
		return
	}
	if folder != nil {
		defer folder.Close()
	}
	if id := r.PathValue("id"); id != "" {
		if folder == nil || !validDigest(id, 32) {
			http.NotFound(w, r)
			return
		}
		image, err := folder.Open(id + ".png")
		if err != nil {
			http.NotFound(w, r)
			return
		}
		defer image.Close()
		b, err := io.ReadAll(io.LimitReader(image, 12<<20))
		sum := sha256.Sum256(b)
		if err != nil || hex.EncodeToString(sum[:]) != id || http.DetectContentType(b) != "image/png" {
			http.Error(w, "A captura não passou na conferência de integridade.", 409)
			return
		}
		w.Header().Set("Content-Type", "image/png")
		w.Write(b)
		return
	}
	list := []programCapture{}
	if folder != nil {
		dir, err := folder.Open(".")
		if err != nil {
			http.Error(w, "Capturas indisponíveis.", 500)
			return
		}
		defer dir.Close()
		entries, err := dir.ReadDir(-1)
		if err != nil {
			http.Error(w, "Capturas indisponíveis.", 500)
			return
		}
		for _, entry := range entries {
			id, ok := strings.CutSuffix(entry.Name(), ".json")
			if !ok || !validDigest(id, 32) || !entry.Type().IsRegular() {
				continue
			}
			f, err := folder.Open(entry.Name())
			if err != nil {
				continue
			}
			var item programCapture
			err = json.NewDecoder(io.LimitReader(f, 32<<10)).Decode(&item)
			f.Close()
			if err != nil || item.SHA256 != id || item.Scene != "Kyara 3 | Resultados" || len(item.Rounds) < 1 || len(item.Rounds) > 2 {
				continue
			}
			if pic, e := folder.Stat(id + ".png"); e == nil && pic.Mode().IsRegular() {
				list = append(list, item)
			}
		}
	}
	sort.Slice(list, func(i, j int) bool { return list[i].At > list[j].At })
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	json.NewEncoder(w).Encode(list[:min(30, len(list))])
}
