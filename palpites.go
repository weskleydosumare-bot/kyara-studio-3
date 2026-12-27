package main

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"regexp"
	"slices"
	"strings"
	"time"
	"unicode"
)

const guessHistoryLimit = 12

type guessEdit struct {
	Day      string
	At       int64
	Added    int
	Removed  int
	After    string
	Previous []Guess
}

type guessEditSummary struct {
	At      int64
	Added   int
	Removed int
}

type guessSheet struct {
	Text     string
	Revision string
	CanUndo  bool
	History  []guessEditSummary
}

type guessIdentity struct {
	Kind, Value, Slot string
}

func (g Guess) identity() guessIdentity {
	return guessIdentity{g.Kind, g.Value, g.Slot}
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
		if g.Kind == "Grupo" {
			value = "Grupo " + value
		}
		if g.Slot != "" {
			value = g.Slot + " " + value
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
		}
		sheet.History = append(sheet.History, guessEditSummary{At: edit.At, Added: edit.Added, Removed: edit.Removed})
	}
	return sheet
}

var guessClock = regexp.MustCompile(`^([0-9]{1,2}):([0-9]{2})(?:[ \t]+|$)`)
var lookHour = regexp.MustCompile(`^([0-9]{2})[ \t]+`)
var guessType = regexp.MustCompile(`(?i)^(grupo|dezena|centena|milhar)(?:[ \t]+|[ \t]*:[ \t]*)`)

func guessScope(line string, agenda []Slot, date string) (string, string, error) {
	line = strings.ToUpper(strings.TrimSpace(line))
	family := ""
	candidate := ""
	for _, slot := range agenda {
		if slot.Day == date && strings.HasPrefix(line, slot.Name+" ") && len(slot.Name) > len(candidate) {
			candidate = slot.Name
		}
	}
	if candidate != "" {
		line = strings.TrimSpace(strings.TrimPrefix(line, candidate))
	} else {
		for _, name := range []string{"LOOK", "RIO"} {
			if strings.HasPrefix(line, name+" ") {
				family = name
				line = strings.TrimSpace(strings.TrimPrefix(line, name))
				break
			}
		}
	}
	clock := ""
	if parts := guessClock.FindStringSubmatch(line); parts != nil {
		hour := parts[1]
		if len(hour) == 1 {
			hour = "0" + hour
		}
		clock = hour + ":" + parts[2]
		if _, err := time.Parse("15:04", clock); err != nil {
			return "", "", errors.New("horário inválido")
		}
		line = strings.TrimSpace(strings.TrimPrefix(line, parts[0]))
		if family == "LOOK" {
			candidate = "LOOK " + clock[:2]
		}
	} else if family == "LOOK" {
		if parts := lookHour.FindStringSubmatch(line); parts != nil {
			candidate = "LOOK " + parts[1]
			line = strings.TrimSpace(strings.TrimPrefix(line, parts[0]))
		}
	}
	if candidate == "" && family == "" && clock == "" {
		return "", line, nil
	}
	matches := []Slot{}
	for _, slot := range agenda {
		if slot.Day != date {
			continue
		}
		if candidate != "" {
			if slot.Name == candidate {
				matches = append(matches, slot)
			}
		} else if (family != "RIO" || !slot.look()) && clock == slot.Time {
			matches = append(matches, slot)
		}
	}
	if len(matches) != 1 {
		return "", "", errors.New("indique uma rodada de hoje, como LOOK 09:20 ou PT")
	}
	return matches[0].Name, line, nil
}

func parseGuessLine(line string, agenda []Slot, date string) ([]Guess, error) {
	slot, numbers, err := guessScope(line, agenda, date)
	if err != nil {
		return nil, err
	}
	kind := ""
	if parts := guessType.FindStringSubmatch(numbers); parts != nil {
		kind = map[string]string{"GRUPO": "Grupo", "DEZENA": "Dezena", "CENTENA": "Centena", "MILHAR": "Milhar"}[parts[1]]
		numbers = strings.TrimSpace(strings.TrimPrefix(numbers, parts[0]))
	}
	tokens := strings.FieldsFunc(numbers, func(r rune) bool {
		return unicode.IsSpace(r) || strings.ContainsRune("+,;", r)
	})
	if len(tokens) == 0 {
		return nil, errors.New("digite um número")
	}
	guesses := make([]Guess, 0, len(tokens))
	for _, value := range tokens {
		inputKind := kind
		if inputKind == "" {
			inputKind = map[int]string{2: "Dezena", 3: "Centena", 4: "Milhar"}[len(value)]
		}
		if inputKind == "Grupo" && len(value) == 1 {
			value = "0" + value
		}
		g := Guess{Day: date, Kind: inputKind, Value: value, Slot: slot}
		if !validGuess(g) {
			return nil, errors.New("use dezena, centena, milhar ou grupo de 01 a 25")
		}
		guesses = append(guesses, g)
	}
	return guesses, nil
}

func parseGuessText(text string, agenda []Slot, date string, imported bool) ([]Guess, int, error) {
	seen := make(map[guessIdentity]bool)
	var guesses []Guess
	ignored := 0
	lineNumber := 0
	for line := range strings.SplitSeq(strings.TrimPrefix(text, "\ufeff"), "\n") {
		lineNumber++
		line = strings.TrimSpace(line)
		if line == "" {
			continue
		}
		parsed, err := parseGuessLine(line, agenda, date)
		if err != nil {
			if imported {
				ignored++
				continue
			}
			return nil, ignored, fmt.Errorf("Linha %d. %s.", lineNumber, err)
		}
		for _, g := range parsed {
			id := g.identity()
			if !seen[id] {
				seen[id] = true
				guesses = append(guesses, g)
			}
		}
		if len(guesses) > 300 {
			return nil, ignored, errors.New("A lista aceita até 300 palpites por dia.")
		}
	}
	return guesses, ignored, nil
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
	after, _, err := parseGuessText(text, s.agenda(now), date, false)
	if err != nil {
		return err
	}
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
