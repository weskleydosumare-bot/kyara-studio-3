package main

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"slices"
	"strings"
	"time"
)

const guessHistoryLimit = 100

type guessEdit struct {
	Day      string
	At       int64
	Added    int
	Removed  int
	After    string
	Previous []Guess
}

type guessEditSummary struct {
	At       int64
	Added    int
	Removed  int
	Count    int
	Revision string
}

type guessSheet struct {
	Text          string
	Revision      string
	CanUndo       bool
	History       []guessEditSummary
	Ignored       []int
	Duplicates    int
	SavedAt       int64
	Merged        bool
	MergeBase     []Guess `json:",omitempty"`
	MergeRevision string  `json:",omitempty"`
}

type guessIdentity struct {
	Kind, Value, Slot, Game, Time string
}

func (g Guess) identity() guessIdentity {
	return guessIdentity{g.Kind, g.Value, g.Slot, g.Game, g.Time}
}

func guessesForDay(guesses []Guess, date string) []Guess {
	today := make([]Guess, 0)
	for _, g := range guesses {
		if g.Day == date {
			today = append(today, g)
		}
	}
	return today
}

func guessRevision(date string, guesses []Guess) string {
	if len(guesses) == 0 {
		guesses = []Guess{}
	}
	encoded, _ := json.Marshal(guesses)
	sum := sha256.Sum256(append([]byte(date), encoded...))
	return hex.EncodeToString(sum[:])
}

func formatGuessLines(guesses []Guess) string {
	lines := make([]string, 0, len(guesses))
	for _, g := range guesses {
		value := g.Value
		if g.Kind == "Grupo" || guessCombination(g.Kind) != 0 {
			value = g.Kind + " " + value
		}
		if g.Slot != "" {
			value = g.Slot + " " + value
		} else {
			value = strings.TrimSpace(strings.Join([]string{g.Game, g.Time, value}, " "))
		}
		lines = append(lines, value)
	}
	return strings.Join(lines, "\n")
}

func (s *Studio) guessSheet(date string, today []Guess) guessSheet {
	sheet := guessSheet{Text: formatGuessLines(today), Revision: guessRevision(date, today), History: []guessEditSummary{}}
	for i := len(s.GuessEdits) - 1; i >= 0; i-- {
		edit := s.GuessEdits[i]
		if edit.Day != date {
			continue
		}
		if len(sheet.History) == 0 {
			sheet.CanUndo = edit.After == sheet.Revision
			sheet.SavedAt = edit.At
		}
		items := today
		if i+1 < len(s.GuessEdits) {
			items = s.GuessEdits[i+1].Previous
		}
		sheet.History = append(sheet.History, guessEditSummary{At: edit.At, Added: edit.Added, Removed: edit.Removed, Count: len(items), Revision: edit.After})
	}
	if s.guessNotice.Day == date {
		sheet.Ignored, sheet.Duplicates = s.guessNotice.Ignored, s.guessNotice.Duplicates
		sheet.Merged = s.guessNotice.Merged
		if sheet.Merged {
			sheet.MergeBase = s.guessNotice.MergeBase
			sheet.MergeRevision = guessRevision(date, sheet.MergeBase)
		}
	}
	return sheet
}

func (s *Studio) saveGuessSheetMerged(date, text, revision string, base []Guess, now time.Time) error {
	current := guessesForDay(s.Guesses, date)
	if revision == guessRevision(date, current) {
		return s.saveGuessSheet(date, text, revision, now)
	}
	if base == nil || len(base) > 500 || guessRevision(date, base) != revision {
		return errGuessSheetChanged
	}
	parsed, err := interpretGuessText(text, s.agenda(now), date)
	if err != nil {
		return err
	}
	if strings.TrimSpace(text) != "" && len(parsed.Items) == 0 {
		return errors.New("Aguardando um palpite reconhecível. A lista anterior foi preservada.")
	}
	alignGuessScopes(parsed.Items, append(slices.Clone(current), base...), s.agenda(now))
	before, wanted := map[guessIdentity]bool{}, map[guessIdentity]bool{}
	for _, g := range base {
		before[g.identity()] = true
	}
	for _, g := range parsed.Items {
		wanted[g.identity()] = true
	}
	merged := []Guess{}
	for _, g := range current {
		if !before[g.identity()] || wanted[g.identity()] {
			merged = append(merged, g)
		}
	}
	for _, g := range parsed.Items {
		if !before[g.identity()] {
			merged = append(merged, g)
		}
	}
	if err = s.saveGuessSheet(date, formatGuessLines(merged), guessRevision(date, current), now); err == nil {
		// The submitting window may still be typing. Return its own accepted
		// branch as a merge base, without adopting concurrent additions as deletions.
		registered := map[guessIdentity]Guess{}
		for _, g := range base {
			registered[g.identity()] = g
		}
		for _, g := range guessesForDay(s.Guesses, date) {
			registered[g.identity()] = g
		}
		for i, g := range parsed.Items {
			parsed.Items[i] = registered[g.identity()]
		}
		s.guessNotice = guessParseNotice{Day: date, Ignored: parsed.Ignored, Duplicates: parsed.Duplicates, Merged: true, MergeBase: parsed.Items}
	}
	return err
}

func (s *Studio) restoreGuessSheet(date, revision, target string, now time.Time) error {
	if date != day(now) || revision != guessRevision(date, guessesForDay(s.Guesses, date)) {
		return errGuessSheetChanged
	}
	for i, e := range s.GuessEdits {
		if e.Day != date || e.After != target {
			continue
		}
		items := guessesForDay(s.Guesses, date)
		if i+1 < len(s.GuessEdits) {
			items = s.GuessEdits[i+1].Previous
		} else if target != revision {
			return errors.New("Esta revisão não está mais disponível.")
		}
		return s.saveGuessSheet(date, formatGuessLines(items), revision, now)
	}
	return errors.New("Esta revisão não está mais disponível.")
}

func (r Result) fromArchive() bool {
	return r.Origin == "Arquivo do canal" || strings.HasSuffix(r.Origin, " · arquivo")
}

func (z *State) addHit(hit Hit, firstPublished int64) {
	placed := hit.Guess.PlacedAt
	if placed == 0 {
		placed = hit.Guess.ID
	}
	if placed >= firstPublished {
		hit.Bingo = false
		z.LateHits = append(z.LateHits, hit)
		return
	}
	z.Hits = append(z.Hits, hit)
}

func (s *Studio) fillCombinationHits(z *State, firstPublished map[string]int64) {
	for _, g := range z.Guesses {
		if guessCombination(g.Kind) == 0 {
			continue
		}
		parts := strings.Split(g.Value, "-")
		rounds := map[string]map[string]Result{}
		for _, r := range z.Results {
			if !guessApplies(g, r) {
				continue
			}
			value := r.Number
			if guessGroupCombination(g.Kind) {
				value = fmt.Sprintf("%02d", r.Group)
			} else if len(value) >= 2 {
				value = value[len(value)-2:]
			}
			if !slices.Contains(parts, value) {
				continue
			}
			if rounds[r.Name] == nil {
				rounds[r.Name] = map[string]Result{}
			}
			previous, exists := rounds[r.Name][value]
			// Uma repetição no arquivo não invalida uma combinação já publicada.
			prefer := !exists || r.Prize < previous.Prize
			if exists && previous.fromArchive() != r.fromArchive() {
				prefer = !r.fromArchive()
			}
			if prefer {
				rounds[r.Name][value] = r
			}
		}
		names := []string{}
		for name := range rounds {
			names = append(names, name)
		}
		slices.Sort(names)
		for _, name := range names {
			found := rounds[name]
			if len(found) != len(parts) {
				continue
			}
			var chosen Result
			prizes := make([]int, 0, len(parts))
			archived := false
			for _, part := range parts {
				r := found[part]
				prizes = append(prizes, r.Prize)
				archived = archived || r.fromArchive()
				if chosen.Prize == 0 || r.Prize < chosen.Prize {
					chosen = r
				}
			}
			slices.Sort(prizes)
			z.addHit(Hit{Guess: g, Result: chosen, Prizes: prizes, Bingo: chosen.Prize == 1 && !archived}, firstPublished[name])
		}
	}
}

var errGuessSheetChanged = errors.New("A lista mudou em outra janela. Confira o texto e tente salvar novamente.")

func (s *Studio) saveGuessSheet(date, text, revision string, now time.Time) error {
	if date != day(now) {
		return errors.New("O dia mudou. Confira a lista de hoje antes de salvar.")
	}
	before := guessesForDay(s.Guesses, date)
	if revision != guessRevision(date, before) {
		return errGuessSheetChanged
	}
	parsed, err := interpretGuessText(text, s.agenda(now), date)
	if err != nil {
		return err
	}
	if strings.TrimSpace(text) != "" && len(parsed.Items) == 0 {
		return errors.New("Aguardando um palpite reconhecível. A lista anterior foi preservada.")
	}
	after := parsed.Items
	alignGuessScopes(after, before, s.agenda(now))
	s.guessNotice = guessParseNotice{Day: date, Ignored: parsed.Ignored, Duplicates: parsed.Duplicates}
	registered := make(map[guessIdentity]Guess, len(before))
	for _, g := range before {
		registered[g.identity()] = g
	}
	nextID := now.UnixMilli()
	for _, g := range s.Guesses {
		nextID = max(nextID, g.ID+1)
	}
	added := 0
	for i, g := range after {
		if existing, ok := registered[g.identity()]; ok {
			after[i] = existing
			delete(registered, g.identity())
			continue
		}
		after[i].ID, after[i].PlacedAt = nextID, now.UnixMilli()
		nextID++
		added++
	}
	if slices.Equal(before, after) {
		return nil
	}
	history := make([]guessEdit, 0, guessHistoryLimit)
	for _, edit := range s.GuessEdits {
		if edit.Day == date {
			history = append(history, edit)
		}
	}
	if len(history) == guessHistoryLimit {
		history = history[1:]
	}
	history = append(history, guessEdit{
		Day: date, At: now.UnixMilli(), Added: added, Removed: len(registered),
		After: guessRevision(date, after), Previous: before,
	})
	return s.commitGuessSheet(date, after, history)
}

func (s *Studio) undoGuessSheet(date, revision string, now time.Time) error {
	if date != day(now) || revision != guessRevision(date, guessesForDay(s.Guesses, date)) {
		return errGuessSheetChanged
	}
	if len(s.GuessEdits) == 0 {
		return errors.New("Nenhuma alteração para desfazer.")
	}
	last := s.GuessEdits[len(s.GuessEdits)-1]
	if last.Day != date || last.After != revision {
		return errors.New("A última alteração já não corresponde à lista aberta.")
	}
	return s.commitGuessSheet(date, last.Previous, s.GuessEdits[:len(s.GuessEdits)-1])
}

func (s *Studio) commitGuessSheet(date string, today []Guess, history []guessEdit) error {
	oldGuesses, oldHistory := s.Guesses, s.GuessEdits
	updated := make([]Guess, 0, len(s.Guesses)+len(today))
	for _, g := range s.Guesses {
		if g.Day != date {
			updated = append(updated, g)
		}
	}
	s.Guesses, s.GuessEdits = append(updated, today...), history
	if err := s.save(); err != nil {
		s.Guesses, s.GuessEdits = oldGuesses, oldHistory
		return errors.New("Não foi possível salvar a lista no perfil do Windows.")
	}
	return nil
}
