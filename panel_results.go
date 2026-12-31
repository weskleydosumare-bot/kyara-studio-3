package main

import (
	"encoding/json"
	"errors"
	"net/http"
	"slices"
	"time"
)

// O arquivo é consultado pelo painel, fora do estado que alimenta o OBS.
type archivedPrize struct {
	Name, Time, Number, Origin string
	Prize, Group               int
}

type archivedDay struct {
	Day     string
	Results []archivedPrize
}

func (s *Studio) previousDay(now time.Time) archivedDay {
	s.Lock()
	defer s.Unlock()
	previous := archivedDay{Day: day(now.In(zone).AddDate(0, 0, -1)), Results: []archivedPrize{}}
	for _, r := range s.Results {
		if r.Day == previous.Day {
			previous.Results = append(previous.Results, archivedPrize{
				Name: r.Name, Time: r.Time, Number: r.Number, Origin: r.Origin, Prize: r.Prize, Group: r.Group,
			})
		}
	}
	return previous
}

func (s *Studio) yesterdayResults(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Content-Type", "application/json")
	json.NewEncoder(w).Encode(s.previousDay(time.Now()))
}

// Chamado com a central bloqueada. A fila e o placar só mudam juntos.
func (s *Studio) applyPanelResult(a Action, now time.Time) error {
	pending := slices.IndexFunc(s.Pending, func(q Review) bool {
		return q.Result.key() == a.Focus && q.Result.Prize == a.Result.Prize
	})
	if a.Op != "result" {
		if pending < 0 || (a.Result.Number != "" && a.Result.Number != s.Pending[pending].Result.Number) {
			return errors.New("A pendência mudou. Confira a lista atualizada.")
		}
	}
	if a.ExpectedNumber != nil {
		current := ""
		for _, saved := range s.Results {
			if saved.key() == a.Focus && saved.Prize == a.Result.Prize {
				current = saved.Number
				break
			}
		}
		if current != *a.ExpectedNumber {
			return errors.New("O número publicado mudou. Confira novamente antes de corrigir.")
		}
	}
	result := a.Result
	if a.Op == "result" {
		schedule := s.agenda(now)
		i := slices.IndexFunc(schedule, func(slot Slot) bool {
			return slot.Day == day(now) && slot.key() == a.Focus
		})
		if i < 0 {
			return errors.New("Selecione uma rodada de hoje.")
		}
		result.Slot = schedule[i]
		result.Origin = "Operador"
	} else if a.Op == "accept" {
		result = s.Pending[pending].Result
		result.Origin = "Conferência manual"
	}

	results, reviews, conflict := slices.Clone(s.Results), slices.Clone(s.Pending), s.conflict
	if a.Op != "discard" {
		changed, err := s.record(result, now, a.Replace || a.Op == "accept")
		if err != nil || !changed && pending < 0 {
			return err
		}
	}
	if pending >= 0 {
		s.Pending = slices.Delete(s.Pending, pending, pending+1)
	}
	if err := s.save(); err != nil {
		s.Results, s.Pending, s.conflict = results, reviews, conflict
		return errors.New("Não foi possível gravar os dados no perfil do Windows.")
	}
	return nil
}
