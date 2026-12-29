package main

import (
	"sort"
	"time"
)

// Cada praça ocupa no máximo um cartão da dupla. O índice é usado pelo
// Programa, pela mesa, pela consulta histórica e pela conferência do Guardian.
func pairedSlots(schedule []Slot) map[string]Slot {
	type candidate struct {
		rio, look Slot
		gap       time.Duration
	}
	var choices []candidate
	for _, rio := range schedule {
		if !rio.rio() {
			continue
		}
		start := rio.start()
		for _, look := range schedule {
			if !look.look() || look.Day != rio.Day {
				continue
			}
			if gap := absDuration(look.start().Sub(start)); gap <= 10*time.Minute {
				choices = append(choices, candidate{rio, look, gap})
			}
		}
	}
	sort.Slice(choices, func(i, j int) bool {
		a, b := choices[i], choices[j]
		if a.gap != b.gap {
			return a.gap < b.gap
		}
		if a.rio.key() != b.rio.key() {
			return a.rio.key() < b.rio.key()
		}
		return a.look.key() < b.look.key()
	})
	pairs := map[string]Slot{}
	for _, c := range choices {
		if pairs[c.rio.key()].Name == "" && pairs[c.look.key()].Name == "" {
			pairs[c.rio.key()] = c.look
			pairs[c.look.key()] = c.rio
		}
	}
	return pairs
}

func partner(focus Slot, pairs map[string]Slot) *Slot {
	if other, ok := pairs[focus.key()]; ok && absDuration(focus.start().Sub(other.start())) <= 10*time.Minute {
		return &other
	}
	return nil
}
