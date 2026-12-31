package main

import (
	"testing"
	"time"
)

func TestRecuperacaoExigeDuplaCompletaDoVideo(t *testing.T) {
	s, now := recoveryFixture(t)
	video := liveCapture{"AB_cd-12345", channels[5], day(now)}
	s.liveCapture = video
	rio := Slot{"PPT", "09:20", video.Day, "Canal · " + video.Reader, video.Video}
	look := Slot{"LOOK 09", "09:23", rio.Day, rio.Source, rio.Video}
	agenda := []Slot{rio, look}
	check := func(phase string, wantsResume, wantsCompleted bool) {
		t.Helper()
		resume, completed := s.liveRecovery(now, agenda)
		if (resume != nil) != wantsResume || (completed != nil) != wantsCompleted ||
			resume != nil && *resume != video || completed != nil && *completed != video {
			t.Fatalf("%s, retomada %v, encerrada %v", phase, resume, completed)
		}
		if (s.resumableLive(now, agenda) != nil) != wantsResume {
			t.Fatal("Guardian divergiu do leitor", phase)
		}
	}
	for i := 1; i <= 7; i++ {
		s.Results = append(s.Results, Result{Slot: rio, Prize: i}, Result{Slot: look, Prize: i})
	}
	check("sem confirmação no vídeo", true, false)
	s.liveRounds = []Slot{rio}
	last := s.Results[len(s.Results)-1]
	s.Results[len(s.Results)-1].Prize = 6
	check("LOOK incompleta com posição duplicada", true, false)
	s.Results[len(s.Results)-1] = last
	check("dupla da agenda em espera", false, true)
	s.liveRounds = []Slot{rio, look}
	agenda = nil
	check("dois cabeçalhos confirmados", false, true)
	s.liveRounds[1].Video = "ZX_cd-12345"
	check("outro vídeo", true, false)
	s.liveRounds[1] = look
	s.liveRounds[1].Source = "Canal · " + channels[0]
	check("outro canal", true, false)
	s.liveRounds[1] = look
	s.Results = s.Results[:len(s.Results)-1]
	check("posição retirada", true, false)
	s.Settings.Running = false
	check("leitor pausado", false, false)
	s.Settings.Running = true
	now = now.Add(24 * time.Hour)
	check("outro dia", false, false)
}
