package main

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"slices"
	"sort"
	"strings"
	"time"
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

const programResultsScene = "Kyara 3 | Resultados"

func (s *Studio) programCaptures() ([]programCapture, error) {
	list := []programCapture{}
	folder, err := os.OpenRoot(filepath.Join(s.dir, "guardian-programa"))
	if os.IsNotExist(err) {
		return list, nil
	}
	if err != nil {
		return nil, err
	}
	defer folder.Close()
	dir, err := folder.Open(".")
	if err != nil {
		return nil, err
	}
	defer dir.Close()
	entries, err := dir.ReadDir(-1)
	if err != nil {
		return nil, err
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
		if err != nil || item.SHA256 != id || item.Scene != programResultsScene || len(item.Rounds) < 1 || len(item.Rounds) > 2 {
			continue
		}
		if pic, e := folder.Stat(id + ".png"); e == nil && pic.Mode().IsRegular() {
			list = append(list, item)
		}
	}
	sort.Slice(list, func(i, j int) bool {
		if list[i].At == list[j].At {
			return list[i].SHA256 < list[j].SHA256
		}
		return list[i].At > list[j].At
	})
	return list[:min(30, len(list))], nil
}

// Confere a captura mais recente das rodadas esperadas, na mesma imagem.
// Uma imagem anterior à publicação atual não prova divergência no Programa.
func programEvidence(now time.Time, captures []programCapture, results map[string]map[int]Result, slots ...Slot) verificationProgram {
	keys := make([]string, len(slots))
	var latestPublication int64
	for i, slot := range slots {
		keys[i] = slot.key()
		for _, result := range results[keys[i]] {
			latestPublication = max(latestPublication, result.At)
		}
	}
	for _, capture := range captures {
		if capture.At <= 0 || capture.At > now.UnixMilli() || len(capture.Rounds) != len(slots) {
			continue
		}
		var seenRounds [2]bool
		match := true
		for _, round := range capture.Rounds {
			i := slices.Index(keys, Slot{Day: round.Day, Name: round.Name}.key())
			if i < 0 || seenRounds[i] {
				match = false
				break
			}
			seenRounds[i] = true
			match = match && round.Time == slots[i].Time && programPrizesMatch(round.Prizes, results[keys[i]])
		}
		if !seenRounds[0] || (len(slots) == 2 && !seenRounds[1]) {
			continue
		}
		if match {
			return verificationProgram{State: programMatched, SHA256: capture.SHA256}
		}
		if capture.At < latestPublication {
			return verificationProgram{State: programOutdated, SHA256: capture.SHA256}
		}
		return verificationProgram{State: programDivergent, SHA256: capture.SHA256}
	}
	return verificationProgram{State: programMissing}
}

func programPrizesMatch(prizes []programPrize, results map[int]Result) bool {
	if len(prizes) != 7 {
		return false
	}
	var seen [8]bool
	for _, prize := range prizes {
		position := prize.Prize
		if position < 1 || position > 7 || seen[position] {
			return false
		}
		result, exists := results[position]
		if !exists || result.Number != prize.Number || result.Origin != prize.Origin {
			return false
		}
		seen[position] = true
	}
	return true
}

// Só oferece capturas locais do Programa, identificadas pelo resumo do PNG.
// Nunca usa um caminho fornecido no relatório ou pelo navegador.
func (s *Studio) programHistory(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Cross-Origin-Resource-Policy", "same-origin")
	w.Header().Set("X-Content-Type-Options", "nosniff")
	id := r.PathValue("id")
	if id == "" {
		list, err := s.programCaptures()
		if err != nil {
			http.Error(w, "Capturas indisponíveis.", 500)
			return
		}
		w.Header().Set("Content-Type", "application/json; charset=utf-8")
		json.NewEncoder(w).Encode(list)
		return
	}
	if !validDigest(id, 32) {
		http.NotFound(w, r)
		return
	}
	folder, err := os.OpenRoot(filepath.Join(s.dir, "guardian-programa"))
	if os.IsNotExist(err) {
		http.NotFound(w, r)
		return
	}
	if err != nil {
		http.Error(w, "Não foi possível abrir as capturas do Programa.", 500)
		return
	}
	defer folder.Close()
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
}
