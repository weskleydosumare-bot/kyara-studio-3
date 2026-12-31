package main

import (
	"errors"
	"fmt"
	"regexp"
	"slices"
	"strings"
	"time"
	"unicode/utf8"
)

type guessParseNotice struct {
	Day        string
	Ignored    []int
	Duplicates int
	Merged     bool
	MergeBase  []Guess
}
type guessInterpretation struct {
	Items      []Guess
	Ignored    []int
	Duplicates int
}
type guessDestination struct{ Slot, Game, Time string }

var guessAccents = strings.NewReplacer("á", "a", "à", "a", "â", "a", "ã", "a", "ä", "a", "é", "e", "è", "e", "ê", "e", "ë", "e", "í", "i", "ì", "i", "î", "i", "ó", "o", "ò", "o", "ô", "o", "õ", "o", "ö", "o", "ú", "u", "ù", "u", "û", "u", "ü", "u", "ç", "c", "‐", "-", "‑", "-", "–", "-", "—", "-", "−", "-")

func cleanGuessText(s string) string {
	return strings.TrimSpace(guessAccents.Replace(strings.ToLower(s)))
}

var guessAnimalNames = []string{"Avestruz", "Águia", "Burro", "Borboleta", "Cachorro", "Cabra", "Carneiro", "Camelo", "Cobra", "Coelho", "Cavalo", "Elefante", "Galo", "Gato", "Jacaré", "Leão", "Macaco", "Porco", "Pavão", "Peru", "Touro", "Tigre", "Urso", "Veado", "Vaca"}
var guessAnimals = func() map[string]string {
	m := map[string]string{}
	for i, n := range guessAnimalNames {
		m[cleanGuessText(n)] = fmt.Sprintf("%02d", i+1)
	}
	return m
}()
var guessAnimalPattern = regexp.MustCompile(`\b(?:avestruz|aguia|burro|borboleta|cachorro|cabra|carneiro|camelo|cobra|coelho|cavalo|elefante|galo|gato|jacare|leao|macaco|porco|pavao|peru|touro|tigre|urso|veado|vaca)\b`)
var guessModalities = regexp.MustCompile(`\b(?:milhar(?:es)?\s+(?:e|com)\s+centenas?|duplas?\s+(?:de\s+)?(?:passe|grupos?)|ternos?\s+(?:de\s+)?grupos?|tg|duplas?(?:\s+de\s+dezenas?)?|ternos?(?:\s+de\s+dezenas?)?|milhar(?:es)?|centenas?|dezenas?|grupos?)\b`)
var guessPrivateLine = regexp.MustCompile(`\b(?:pix|telefone|whatsapp|celular|contato|cpf|cnpj|valor|concurso|edicao|senha|cep)\b|https?:|@|r\$`)
var guessDates = regexp.MustCompile(`\b\d{4}[./-]\d{1,2}[./-]\d{1,2}\b|\b\d{1,2}[./-]\d{1,2}[./-]\d{4}\b`)
var guessOrdinals = regexp.MustCompile(`\b\d+\s*[ºª°]\s*(?:premio)?`)
var guessPhones = regexp.MustCompile(`(?:\+?55\s*)?\(\d{2}\)\s*9?\d{4}[- ]?\d{4}\b|\b\d{2}\s+9\d{4}[- ]\d{4}\b|\b\d{5}-\d{4}\b`)
var guessGroupAlias = regexp.MustCompile(`\bg\s*\.?\s*(\d{1,2})\b`)
var guessGames = regexp.MustCompile(`\b(?:rio|rj|look|federal)\b`)
var guessTimes = regexp.MustCompile(`\b([01]?\d|2[0-3])\s*[:h]\s*([0-5]\d)\b`)
var guessHourOnly = regexp.MustCompile(`\b([01]?\d|2[0-3])\s*h\b`)
var guessGameWords = regexp.MustCompile(`\b(?:rio|rj|look|federal|goias|go|de janeiro)\b`)
var guessFiller = regexp.MustCompile(`\b(?:meus?|palpites?|horarios?|hora|hoje|data|do dia|extracao|sorteio|bichos?|para|as)\b`)
var guessAssociations = regexp.MustCompile(`\b\d{2}(?:\s*[-+×x/]\s*\d{2})+\b`)
var guessNumbers = regexp.MustCompile(`\b\d{1,4}\b`)
var guessPairNumbers = regexp.MustCompile(`\b\d{1,2}\b`)
var guessLetters = regexp.MustCompile(`[a-wyz]`)
var guessAnd = regexp.MustCompile(`\be\b`)
var guessNumericCombination = regexp.MustCompile(`^[\s:;=,.\d]*$`)
var guessDigit = regexp.MustCompile(`[0-9]`)

func guessKind(label string) string {
	switch {
	case label == "tg":
		return "Terno de grupos"
	case strings.HasPrefix(label, "dupla") && (strings.Contains(label, "grupo") || strings.Contains(label, "passe")):
		return "Dupla de passe"
	case strings.HasPrefix(label, "terno") && strings.Contains(label, "grupo"):
		return "Terno de grupos"
	case strings.HasPrefix(label, "dupla"):
		return "Dupla de dezenas"
	case strings.HasPrefix(label, "terno"):
		return "Terno de dezenas"
	case strings.HasPrefix(label, "milhar"):
		return "Milhar"
	case strings.HasPrefix(label, "centena"):
		return "Centena"
	case strings.HasPrefix(label, "dezena"):
		return "Dezena"
	case strings.HasPrefix(label, "grupo"):
		return "Grupo"
	}
	return ""
}
func guessCombination(kind string) int {
	switch kind {
	case "Dupla de dezenas", "Dupla de passe":
		return 2
	case "Terno de dezenas", "Terno de grupos":
		return 3
	}
	return 0
}
func guessGroupCombination(kind string) bool {
	return kind == "Dupla de passe" || kind == "Terno de grupos"
}
func validGuessScope(g Guess) bool {
	if g.Game != "" && !slices.Contains([]string{"RIO", "LOOK", "FEDERAL"}, g.Game) {
		return false
	}
	if g.Time != "" {
		_, err := time.Parse("15:04", g.Time)
		if err != nil || len(g.Time) != 5 {
			return false
		}
	}
	return g.Slot == "" || g.Game == "" && g.Time == ""
}
func guessApplies(g Guess, r Result) bool {
	if g.Day != r.Day || g.Slot != "" && g.Slot != r.Name || g.Time != "" && g.Time != r.Time || r.Name == "FEDERAL" && r.Prize > 5 {
		return false
	}
	switch g.Game {
	case "RIO":
		return !r.look() && r.Name != "FEDERAL"
	case "LOOK":
		return r.look()
	case "FEDERAL":
		return r.Name == "FEDERAL"
	}
	return true
}

// A descoberta da agenda pode resolver "LOOK 09:23" para a rodada LOOK 09.
// Preserve o destino já cadastrado quando os dois representam a mesma rodada,
// para que uma edição em outra linha não renove ID nem horário do palpite.
func alignGuessScopes(items, registered []Guess, agenda []Slot) {
	canonical := func(g Guess) guessIdentity {
		if g.Game == "FEDERAL" && g.Time == "" {
			g.Slot, g.Game = "FEDERAL", ""
		} else if g.Slot == "" && g.Game != "" && g.Time != "" {
			matches := []Slot{}
			for _, slot := range agenda {
				if slot.Day == g.Day && slot.Time == g.Time && guessApplies(g, Result{Slot: slot, Prize: 1}) {
					matches = append(matches, slot)
				}
			}
			if len(matches) == 1 {
				g.Slot, g.Game, g.Time = matches[0].Name, "", ""
			}
		}
		return g.identity()
	}
	type scopeKey struct {
		Day      string
		Identity guessIdentity
	}
	known := map[scopeKey]Guess{}
	for _, g := range registered {
		key := scopeKey{g.Day, canonical(g)}
		if _, exists := known[key]; !exists {
			known[key] = g
		}
	}
	for i, g := range items {
		if previous, exists := known[scopeKey{g.Day, canonical(g)}]; exists {
			items[i].Slot, items[i].Game, items[i].Time = previous.Slot, previous.Game, previous.Time
		}
	}
}

// Interpretação da aba de referência: cada linha tem seu próprio diagnóstico;
// cabeçalhos e texto livre nunca tornam a lista inteira inválida.
func interpretGuessText(text string, agenda []Slot, date string) (guessInterpretation, error) {
	out := guessInterpretation{Items: []Guess{}, Ignored: []int{}}
	if utf8.RuneCountInString(text) > 50000 {
		return out, errors.New("Máximo de 50 mil caracteres e 500 palpites por dia.")
	}
	seen := map[guessIdentity]bool{}
	add := func(kind, value string, d guessDestination) {
		g := Guess{Day: date, Kind: kind, Value: value, Slot: d.Slot, Game: d.Game, Time: d.Time}
		if !validGuess(g) {
			return
		}
		id := g.identity()
		if seen[id] {
			out.Duplicates++
			return
		}
		seen[id] = true
		out.Items = append(out.Items, g)
	}
	register := func(fragment, label string, d guessDestination) {
		kind := guessKind(label)
		size := guessCombination(kind)
		combine := func(parts []string) {
			if len(parts) != 2 && len(parts) != 3 || size != 0 && len(parts) != size {
				return
			}
			parts = slices.Clone(parts)
			slices.Sort(parts)
			if len(slices.Compact(slices.Clone(parts))) != len(parts) {
				return
			}
			target := kind
			if target == "" {
				if len(parts) == 2 {
					target = "Dupla de dezenas"
				} else {
					target = "Terno de dezenas"
				}
			}
			add(target, strings.Join(parts, "-"), d)
		}
		if size != 0 || kind == "" {
			fragment = guessAssociations.ReplaceAllStringFunc(fragment, func(s string) string { combine(guessPairNumbers.FindAllString(s, -1)); return " " })
			if size != 0 {
				if guessNumericCombination.MatchString(fragment) {
					parts := guessPairNumbers.FindAllString(fragment, -1)
					for i := range parts {
						if len(parts[i]) == 1 {
							parts[i] = "0" + parts[i]
						}
					}
					if len(parts)%size == 0 {
						for i := 0; i < len(parts); i += size {
							combine(parts[i : i+size])
						}
					}
				}
				return
			}
		}
		numbers := guessNumbers.FindAllString(fragment, -1)
		if len(numbers) == 0 && (kind == "" || kind == "Grupo") {
			for _, animal := range guessAnimalPattern.FindAllString(fragment, -1) {
				add("Grupo", guessAnimals[animal], d)
			}
		}
		for _, n := range numbers {
			if kind == "Grupo" {
				if len(n) == 1 {
					n = "0" + n
				}
				add(kind, n, d)
				continue
			}
			inferred := map[int]string{2: "Dezena", 3: "Centena", 4: "Milhar"}[len(n)]
			if inferred != "" && (kind == "" || kind == inferred || strings.Contains(label, "centena") && inferred == "Centena") {
				add(inferred, n, d)
			}
			if len(n) == 4 && kind == "Milhar" && strings.Contains(label, "centena") {
				add("Centena", n[1:], d)
			}
		}
	}
	destinations := []guessDestination{{}}
	section := ""
	text = strings.ReplaceAll(strings.ReplaceAll(strings.TrimPrefix(text, "\ufeff"), "\r\n", "\n"), "\r", "\n")
	for index, raw := range strings.Split(text, "\n") {
		line := cleanGuessText(raw)
		if line == "" {
			destinations = []guessDestination{{}}
			section = ""
			continue
		}
		if guessPrivateLine.MatchString(line) {
			continue
		}
		line = guessDates.ReplaceAllString(line, " ")
		line = guessOrdinals.ReplaceAllString(line, " ")
		line = guessPhones.ReplaceAllString(line, " ")
		line = guessGroupAlias.ReplaceAllString(line, "grupo $1")
		// Preserve the named rounds already accepted by Studio 3.
		explicit := ""
		for _, slot := range agenda {
			n := strings.ToLower(slot.Name)
			if slot.Day == date && (line == n || strings.HasPrefix(line, n+" ")) && len(n) > len(explicit) {
				explicit = n
			}
		}
		if explicit != "" {
			line = strings.TrimSpace(strings.TrimPrefix(line, explicit))
		}
		clocks := guessTimes.FindAllStringSubmatch(line, -1)
		if len(clocks) > 1 {
			out.Ignored = append(out.Ignored, index+1)
			continue
		}
		clock := ""
		if len(clocks) == 1 {
			hour := clocks[0][1]
			if len(hour) == 1 {
				hour = "0" + hour
			}
			clock = hour + ":" + clocks[0][2]
		}
		if clock == "" {
			if h := guessHourOnly.FindStringSubmatch(line); h != nil {
				hour := h[1]
				if len(hour) == 1 {
					hour = "0" + hour
				}
				clock = hour + ":00"
				line = guessHourOnly.ReplaceAllString(line, " ")
			}
		}
		games := []string{}
		for _, game := range guessGames.FindAllString(line, -1) {
			if game == "rj" {
				game = "rio"
			}
			game = strings.ToUpper(game)
			if !slices.Contains(games, game) {
				games = append(games, game)
			}
		}
		line = guessGames.ReplaceAllString(line, " ")
		line = guessTimes.ReplaceAllString(line, " ")
		line = guessGameWords.ReplaceAllString(line, " ")
		line = strings.TrimSpace(guessFiller.ReplaceAllString(line, " "))
		targets := destinations
		if explicit != "" {
			targets = []guessDestination{{Slot: strings.ToUpper(explicit)}}
		} else if len(games) > 0 {
			targets = nil
			for _, game := range games {
				targets = append(targets, guessDestination{Game: game, Time: clock})
			}
		} else if clock != "" {
			// O horário da linha vale para todos os jogos, sem alterar o cabeçalho.
			targets = make([]guessDestination, len(destinations))
			for i, destination := range destinations {
				targets[i] = guessDestination{Game: destination.Game, Time: clock}
			}
		}
		marks := guessModalities.FindAllStringIndex(line, -1)
		if !guessDigit.MatchString(line) && !guessAnimalPattern.MatchString(line) {
			if explicit != "" || len(games) > 0 || clock != "" {
				destinations = targets
				section = ""
			}
			if len(marks) > 0 {
				m := marks[len(marks)-1]
				section = line[m[0]:m[1]]
			}
			continue
		}
		before := len(out.Items) + out.Duplicates
		for _, target := range targets {
			if target.Game != "" && target.Time != "" {
				matches := []Slot{}
				for _, s := range agenda {
					if s.Day == date && s.Time == target.Time && (target.Game == "LOOK" && s.look() || target.Game == "FEDERAL" && s.Name == "FEDERAL" || target.Game == "RIO" && !s.look() && s.Name != "FEDERAL") {
						matches = append(matches, s)
					}
				}
				if len(matches) == 1 {
					target = guessDestination{Slot: matches[0].Name}
				}
			}
			if len(marks) > 0 {
				for i, m := range marks {
					end := len(line)
					if i+1 < len(marks) {
						end = marks[i+1][0]
					}
					register(line[m[1]:end], line[m[0]:m[1]], target)
				}
			} else if !guessLetters.MatchString(guessAnd.ReplaceAllString(guessAnimalPattern.ReplaceAllString(line, ""), "")) {
				register(line, section, target)
			}
		}
		if len(out.Items)+out.Duplicates == before {
			out.Ignored = append(out.Ignored, index+1)
		}
		if len(out.Items) > 500 {
			return out, errors.New("A lista aceita até 500 palpites por dia.")
		}
	}
	return out, nil
}
