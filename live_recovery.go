package main

import (
	"regexp"
	"time"
)

var youtubeVideoID = regexp.MustCompile(`^[a-zA-Z0-9_-]{11}$`)

type liveCapture struct {
	Video, Reader, Day string
}

// Called with Studio locked. The authenticated worker receives only the
// identifier, so it obtains a fresh stream URL on the next connection.
func (s *Studio) resumableLive(now time.Time, schedule []Slot) *liveCapture {
	if !s.Settings.Running || s.liveCapture.Video == "" || s.liveCapture.Day != day(now) {
		return nil
	}
	// Keep the existing pair rule when only one header has been confirmed.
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
			return nil
		}
	}
	session := s.liveCapture
	return &session
}
