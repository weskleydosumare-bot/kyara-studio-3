package main

import (
	"regexp"
	"time"
)

var youtubeVideoID = regexp.MustCompile(`^[a-zA-Z0-9_-]{11}$`)

type liveCapture struct {
	Video, Reader, Day string
}

func (s *Studio) resumableLive(now time.Time, schedule []Slot) *liveCapture {
	resume, _ := s.liveRecovery(now, schedule)
	return resume
}

// Com a central bloqueada, identifica a captura pelas rodadas confirmadas
// na imagem. O painel pode já estar em espera ou mostrar a próxima dupla.
func (s *Studio) liveRecovery(now time.Time, schedule []Slot) (resume, completed *liveCapture) {
	if !s.Settings.Running || s.liveCapture.Video == "" || s.liveCapture.Day != day(now) {
		return nil, nil
	}
	session := s.liveCapture
	// Um placar de outra captura não libera o vídeo que está em recuperação.
	for _, round := range s.liveRounds {
		if round.Video != session.Video || round.Day != session.Day || round.Source != "Canal · "+session.Reader {
			return &session, nil
		}
	}
	if len(s.liveRounds) > 0 {
		first := s.liveRounds[0]
		var second *Slot
		if len(s.liveRounds) == 2 {
			second = &s.liveRounds[1]
		} else {
			if schedule == nil {
				schedule = s.agenda(now)
			}
			second = partner(first, pairedSlots(schedule))
		}
		if _, complete := completedPositions(s.Results, first, second); complete {
			return nil, &session
		}
	}
	return &session, nil
}
