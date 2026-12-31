package main

import (
	"errors"
	"slices"
	"strings"
	"time"
)

func (s *Studio) matchesPanelSlot(target, expected Slot, now time.Time) bool {
	if expected.Name != target.Name || expected.Day != target.Day {
		return false
	}
	for _, current := range s.agenda(now) {
		if current.Name == target.Name && current.Day == target.Day {
			return expected.Time != "" && current.Time == expected.Time && current.Source == expected.Source
		}
	}
	return expected.Time == ""
}

// A central mantém o bloqueio desde a conferência do horário até a gravação.
func (s *Studio) applyPanelSchedule(a Action, now time.Time) error {
	slot := a.Slot
	if a.Op == "unslot" {
		slot.Day, slot.Name, _ = strings.Cut(a.Focus, "/")
	} else {
		slot.Name = strings.ToUpper(strings.TrimSpace(slot.Name))
		slot.Source, slot.Video = "Manual", ""
		if len(slot.Time) != len("15:04") || !slot.valid() {
			return errors.New("Confira a sigla e use um horário válido no formato HH:MM.")
		}
	}
	if slot.Name == "" || (slot.Day != day(now) && slot.Day != day(now.AddDate(0, 0, 1))) {
		return errors.New("Escolha uma rodada de hoje ou amanhã.")
	}
	if a.ExpectedSlot != nil && !s.matchesPanelSlot(slot, *a.ExpectedSlot, now) {
		return errors.New("A agenda mudou. Confira a rodada atualizada antes de continuar.")
	}

	before := slices.Clone(s.Schedule)
	if a.Op == "unslot" {
		i := slices.IndexFunc(s.Schedule, func(saved Slot) bool {
			return saved.key() == a.Focus && saved.Source == "Manual"
		})
		if i < 0 {
			return nil
		}
		s.Schedule = slices.Delete(s.Schedule, i, i+1)
	} else if !s.slot(slot) {
		return nil
	}
	if err := s.save(); err != nil {
		s.Schedule = before
		return errors.New("Não foi possível gravar a agenda no perfil local.")
	}
	// A próxima preparação pode ter mudado. Não renove um atalho já vencido.
	if (s.mode == "espera" || s.mode == "resultados") && (s.autoAt.IsZero() || now.Before(s.autoAt)) {
		s.setScene(s.mode, now)
	}
	return nil
}
