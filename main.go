package main

import (
	"bytes"
	"context"
	"crypto/rand"
	"embed"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"io/fs"
	"log"
	"maps"
	"net"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"slices"
	"strings"
	"time"
)

//go:embed web motor/*.py motor/*.ps1 motor/requirements.txt motor/*.bat
var resources embed.FS

type Action struct {
	Rank                                                  *PublicRanking
	History                                               []PriorWinner
	Note                                                  string
	Op, Scene, Focus, Password, Key, Value, Last, Channel string
	CaptureID, PreviewID, Reader, LiveVideo               string

	Reset, Replace, Ack, ReleaseLive    bool
	Running                             *bool `json:",omitempty"`
	BrowserPlayback                     *bool `json:",omitempty"`
	ID                                  int64
	Settings                            Preferences
	ExpectedCrop                        *[4]float64 `json:",omitempty"`
	Guess                               Guess
	Guesses                             []Guess
	GuessText, GuessRevision, GuessDate string
	GuessBase                           []Guess
	GuessTarget                         string
	Music                               Music
	ExpectedMusic                       *Music `json:",omitempty"`
	Slot                                Slot
	ExpectedSlot                        *Slot `json:",omitempty"`
	Schedule                            []Slot
	LiveRounds                          []Slot
	Result                              Result
	ExpectedNumber                      *string
	ExpectedPending                     *string
	ReviewSources                       []string
	Archive                             []Result
}

func (s *Studio) handle(w http.ResponseWriter, r *http.Request) {
	s.handleWithClock(w, r, time.Now)
}

func (s *Studio) handleWithClock(w http.ResponseWriter, r *http.Request, clock func() time.Time) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.Header().Set("Cache-Control", "no-store")
	worker := r.URL.Path == "/api/worker"
	reading := r.Method == "GET" && r.URL.Path == "/api/state"
	var a Action
	if !reading {
		if r.Method != "POST" || r.Header.Get("Content-Type") != "application/json" {
			http.Error(w, "Requisição inválida.", 400)
			return
		}
		if !worker && (r.URL.Path != "/api/action" || r.Header.Get("Origin") != "http://"+s.address) {
			http.Error(w, "Origem inválida.", 403)
			return
		}
		// Uma aba lenta não pode paralisar o leitor ou a troca do Programa.
		_ = http.NewResponseController(w).SetReadDeadline(time.Now().Add(10 * time.Second))
		if json.NewDecoder(http.MaxBytesReader(w, r.Body, 1<<20)).Decode(&a) != nil {
			http.Error(w, "Dados inválidos.", 400)
			return
		}
	}
	// Serializar o estado ainda protegido, liberar a central antes de enviar
	// os bytes para o navegador, a fonte do OBS ou o motor.
	var body bytes.Buffer
	defer func() {
		if body.Len() > 0 {
			_ = http.NewResponseController(w).SetWriteDeadline(time.Now().Add(8 * time.Second))
			_, _ = body.WriteTo(w)
		}
	}()
	s.Lock()
	defer s.Unlock()
	now := clock().In(zone)
	if reading {
		json.NewEncoder(&body).Encode(s.state(now))
		return
	}
	if worker && (s.token == "" || r.Header.Get("X-Kyara") != s.token) {
		http.Error(w, "Origem inválida.", 403)
		return
	}
	if a.CaptureID != "" && a.CaptureID != s.captureID {
		http.Error(w, "Canal alterado.", 409)
		return
	}
	newPreview := worker && a.Key == "youtube" && a.Reader != "" && a.PreviewID != ""
	if newPreview {
		if a.CaptureID != s.captureID || !validDigest(a.PreviewID, 16) || !slices.Contains(channels, a.Reader) {
			http.Error(w, "Identificação da prévia inválida.", 400)
			return
		}
	} else if a.PreviewID != "" && a.PreviewID != s.previewID {
		http.Error(w, "A imagem da transmissão mudou.", 409)
		return
	}
	if a.LiveVideo != "" && (!worker || a.Key != "youtube" || a.CaptureID != s.captureID ||
		!youtubeVideoID.MatchString(a.LiveVideo) || !slices.Contains(channels, a.Reader)) {
		http.Error(w, "Identificação da live inválida.", 400)
		return
	}
	// Guarde o perfil até a gravação terminar. Alterações no meio de uma lista
	// usam uma cópia para que a versão anterior possa ser restaurada.
	previous := s.Data
	previousLast, previousConflict := s.last, s.conflict
	persist := false
	var err error
	if worker {
		if a.Channel != "" && a.Channel != s.Settings.Channel {
			http.Error(w, "Canal alterado.", 409)
			return
		}
		// A consulta do arquivo pode ter começado antes da captura.
		if a.Archive != nil && (s.previewID != "" || !s.Settings.Running || a.Key != "archiveLook" ||
			a.Result.Prize != 0 || len(a.Schedule) != 0 || len(a.Archive) != 7) {
			http.Error(w, "Arquivo de resultados indisponível ou inválido.", http.StatusConflict)
			return
		}
		s.pulse = now.UnixMilli()
		live := !newPreview && a.PreviewID != "" && a.PreviewID == s.previewID &&
			a.CaptureID == s.captureID && a.Channel == s.Settings.Channel && s.Settings.Running
		if a.LiveRounds != nil {
			if !live || len(a.LiveRounds) < 1 || len(a.LiveRounds) > 2 ||
				slices.ContainsFunc(a.LiveRounds, func(slot Slot) bool { return !slot.valid() || slot.Day != day(now) }) ||
				len(a.LiveRounds) == 2 && a.LiveRounds[0].look() == a.LiveRounds[1].look() {
				http.Error(w, "Rodadas da live inválidas.", 409)
				return
			}
		}
		if a.Rank != nil {
			if a.Key != "rank"+a.Rank.Region || !s.acceptRanking(*a.Rank, now) {
				http.Error(w, "Lista de atrasados inválida.", 400)
				return
			}
		}
		if a.History != nil && a.Key == "history" && len(a.History) <= 550 {
			s.archive = a.History
		}
		if a.Key == "readerPulse" {
			s.readerPulse = now.UnixMilli()
		} else if a.Key == "obsPulse" {
			s.obsPulse = now.UnixMilli()
		} else if a.Key != "" {
			if a.Key == "obs" {
				s.obsStatusAt = now.UnixMilli()
			}
			if a.Key == "program" && s.status[a.Key] != a.Value {
				switch a.Value {
				case "Kyara 3 | Espera", "Kyara 3 | Resultados", "Cena externa", "Sem confirmação":
					log.Print("Programa do OBS · ", a.Value)
					s.status["programAt"] = now.Format("02/01 15:04:05")
				default:
					http.Error(w, "Cena do Programa inválida.", 400)
					return
				}
			}
			s.status[a.Key] = a.Value
			if a.Key == "engine" && a.Value == "Pronto" && s.workerReady == 0 {
				s.workerReady = now.UnixMilli()
			}
			if a.Key == "youtube" {
				s.checked = now.UnixMilli()
				sameLive := a.LiveVideo != "" && s.liveCapture.Video == a.LiveVideo &&
					s.liveCapture.Reader == a.Reader && s.liveCapture.Day == day(now)
				switch {
				case a.ReleaseLive:
					s.liveCapture = liveCapture{}
				case newPreview && a.LiveVideo != "" && s.Settings.Running:
					s.liveCapture = liveCapture{Video: a.LiveVideo, Reader: a.Reader, Day: day(now)}
				case newPreview:
					s.liveCapture = liveCapture{}
				}
				if (newPreview || a.PreviewID == "") && (a.PreviewID != s.previewID || a.Reader != s.status["reader"]) {
					old := s.previewPath()
					s.previewID = a.PreviewID
					if !sameLive || a.ReleaseLive {
						s.liveRounds = nil
					}
					_ = os.Remove(old)
				}
				s.status["reader"] = a.Reader
			}
		}
		if a.Last != "" {
			s.last = a.Last
		}
		if a.Archive != nil {
			if s.previewID != "" {
				http.Error(w, "Aguarde o fim da captura para recuperar o arquivo.", http.StatusConflict)
				return
			}
			if a.Key != "archiveLook" || a.Result.Prize != 0 || len(a.Schedule) != 0 || len(a.Archive) != 7 || !s.Settings.Running {
				http.Error(w, "Arquivo de resultados inválido.", http.StatusConflict)
				return
			}
			if _, err = s.archiveLook(a.Archive, now); err != nil {
				http.Error(w, err.Error(), http.StatusConflict)
				return
			}
		}
		if a.Op == "reconcile-result" {
			persist, err = s.reconcileResult(a, now, live)
		} else if a.Result.Prize > 0 && s.Settings.Running {
			if a.Result.Origin == "" {
				a.Result.Origin = "Leitura"
			}
			ocr := strings.HasPrefix(a.Result.Origin, "OCR")
			if (ocr || a.Result.Origin == "Arquivo do canal") && a.Result.productSeventh() && !s.seventhMatches(a.Result) {
				http.Error(w, "Aguarde a leitura dos dois primeiros prêmios e da centena final.", http.StatusConflict)
				return
			}
			repair := false
			for _, saved := range s.Results {
				if saved.key() == a.Result.key() && saved.Prize == a.Result.Prize && saved.Number != a.Result.Number {
					repair = s.canRepairOCR(saved, a.Result)
					if !repair {
						a.Note = "Conferir " + a.Result.Origin + " · salvo " + saved.Number + " · recebido " + a.Result.Number
					}
					break
				}
			}
			if !repair && a.Note != "" && a.Result.Day == day(now) && a.Result.valid() {
				seen := false
				for _, v := range s.Pending {
					if v.Result.key() == a.Result.key() && v.Result.Prize == a.Result.Prize {
						seen = true
					}
				}
				for _, v := range s.Results {
					if v.key() == a.Result.key() && v.Prize == a.Result.Prize && v.Number == a.Result.Number {
						seen = true
					}
				}
				if !seen {
					s.Pending = append(s.Pending, Review{a.Result, a.Note})
					persist = true
				}
			} else {
				var ok bool
				ok, err = s.recordPrize(a.Result, now, repair, live && ocr)
				persist = persist || ok
				if ok {
					s.Pending = slices.DeleteFunc(slices.Clone(s.Pending), func(v Review) bool {
						return v.Result.key() == a.Result.key() && v.Result.Prize == a.Result.Prize
					})
				}
				if ok && a.Result.Origin != "Arquivo do canal" {
					s.last = fmt.Sprintf("%s · %dº · %s", a.Result.Name, a.Result.Prize, a.Result.Number)
				}
			}
		}
		if err == nil && len(a.Schedule) > 0 {
			s.Schedule = slices.Clone(s.Schedule)
			for _, slot := range a.Schedule {
				if slot.Day >= day(now) && slot.Day <= day(now.AddDate(0, 0, 1)) {
					persist = s.slot(slot) || persist
				}
			}
		}
	} else {
		switch a.Op {
		case "guess":
			err = s.guess(a.Guess, now)
			persist = err == nil
		case "guesses":
			err = s.addGuesses(a.Guesses, now)
		case "guess-sheet":
			err = s.saveGuessSheetMerged(a.GuessDate, a.GuessText, a.GuessRevision, a.GuessBase, now)
		case "guess-undo":
			err = s.undoGuessSheet(a.GuessDate, a.GuessRevision, now)
		case "guess-restore":
			err = s.restoreGuessSheet(a.GuessDate, a.GuessRevision, a.GuessTarget, now)
		case "music", "remove-music":
			v := s.Music
			if expected := a.ExpectedMusic; expected != nil &&
				(expected.ID != v.ID || expected.Enabled != v.Enabled || expected.Volume != v.Volume) {
				err = errMusicChanged
				break
			}
			if a.ExpectedMusic == nil && a.Music.ID != "" && a.Music.ID != v.ID {
				err = errMusicChanged
				break
			}
			if a.Op == "remove-music" {
				err = s.saveMusic(Music{Volume: v.Volume})
				if err == nil && v.ID != "" {
					_ = os.Remove(s.musicPath(v.ID))
				}
				break
			}
			if a.Music.Volume < 0 || a.Music.Volume > 100 || a.Music.Enabled && v.ID == "" {
				err = errors.New("Confira a faixa e o volume da música.")
				break
			}
			v.Volume, v.Enabled = a.Music.Volume, a.Music.Enabled
			err = s.saveMusic(v)
		case "remove":
			for i, g := range s.Guesses {
				if g.ID == a.ID {
					s.Guesses = slices.Delete(slices.Clone(s.Guesses), i, i+1)
					persist = true
					break
				}
			}
		case "slot", "unslot":
			err = s.editSchedule(&a, now)
		case "accept", "discard", "result":
			persist, err = s.manualResult(a, now)
		case "scene":
			switch a.Scene {
			case "auto", "espera", "resultados":
				s.setScene(a.Scene, now)
			default:
				err = errors.New("Cena desconhecida.")
			}
		case "channel":
			if !slices.Contains(channels, a.Channel) {
				err = errors.New("Selecione um canal da lista.")
				break
			}
			v := s.Settings
			v.Channel = a.Channel
			err = s.savePreferences(v)
		case "crop":
			if a.CaptureID != s.captureID || a.PreviewID != s.previewID {
				err = errors.New("O canal mudou. Selecione o recorte no novo quadro.")
				break
			}
			if a.ExpectedCrop != nil && *a.ExpectedCrop != s.Settings.Crop {
				err = errors.New("O recorte mudou em outra janela. Confira o quadro antes de continuar.")
				break
			}
			if !validCrop(a.Settings.Crop) {
				err = errors.New("Recorte inválido.")
				break
			}
			if a.Settings.Crop != [4]float64{} && (!s.Settings.Running || s.status["reader"] != s.Settings.Channel) {
				err = errors.New("Aguarde a imagem do canal preferencial para ajustar o recorte.")
				break
			}
			v := s.Settings
			v.Crop = a.Settings.Crop
			err = s.savePreferences(v)
		case "browser-playback":
			if a.BrowserPlayback == nil || s.manual || runtime.GOOS != "windows" {
				err = errors.New("A reprodução pelo Chrome está disponível no Leitor do Windows.")
				break
			}
			if *a.BrowserPlayback != s.Settings.BrowserPlayback {
				v := s.Settings
				v.BrowserPlayback = *a.BrowserPlayback
				err = s.savePreferences(v)
			}
		case "settings":
			v := a.Settings
			v.BrowserPlayback = s.Settings.BrowserPlayback
			if v.Channel == "" {
				v.Channel, v.Crop = s.Settings.Channel, s.Settings.Crop
				v.Running = s.Settings.Running
			}
			v.Source = strings.TrimSpace(v.Source)
			if !slices.Contains(channels, v.Channel) || v.Port < 1 || v.Port > 65535 || v.Source == "" || len(v.Source) > 80 || len(a.Password) > 512 {
				err = errors.New("Revise o canal, a porta e a fonte de texto.")
				break
			}
			if !validCrop(v.Crop) {
				err = errors.New("Recorte inválido.")
				break
			}
			if v.Port != s.Settings.Port && a.Password == "" && s.password != "" {
				err = errors.New("Informe a senha ao mudar de porta.")
				break
			}
			if s.manual {
				// O perfil de ensaio nunca deve alterar a chave Run do operador.
				v.Startup = s.Settings.Startup
				s.status["startup"] = "Ensaio local"
			} else if e := setStartup(v.Startup, s.dir); e != nil {
				err = errors.New("Não foi possível configurar a abertura automática no Windows.")
				break
			} else if v.Startup {
				s.status["startup"] = "Ativa"
			} else {
				s.status["startup"] = "Desativada"
			}
			if a.Reset {
				s.password = ""
			} else if a.Password != "" {
				s.password = a.Password
			}
			file := filepath.Join(s.dir, "obs.dpapi")
			if v.Remember && s.password != "" {
				b, e := protect([]byte(s.password), true)
				if e != nil || os.WriteFile(file, b, 0600) != nil {
					err = errors.New("Não foi possível proteger a senha no Windows.")
					break
				}
			} else {
				v.Remember = false
				if e := os.Remove(file); e != nil && !os.IsNotExist(e) {
					err = errors.New("Falha ao remover a senha local.")
					break
				}
			}
			err = s.savePreferences(v)
		case "power":
			// Painéis antigos enviam apenas o comando de alternar. O estado explícito
			// permite repetir a mesma solicitação sem inverter a operação.
			v := s.Settings
			v.Running = !v.Running
			if a.Running != nil {
				v.Running = *a.Running
			}
			if v.Running != s.Settings.Running {
				err = s.savePreferences(v)
			}
		case "retry":
			if s.manual {
				err = errors.New("O motor de captura não é executado no ensaio local.")
				break
			}
			select {
			case s.retry <- struct{}{}:
			default:
			}
		case "quit":
			log.Print("Encerramento solicitado pelo painel")
			select {
			case s.quit <- struct{}{}:
			default:
			}
		default:
			err = errors.New("Ação desconhecida.")
		}
	}
	if persist {
		if e := s.save(); e != nil {
			s.Data = previous
			s.last, s.conflict = previousLast, previousConflict
			err = errors.New("Não foi possível gravar os dados no perfil do Windows.")
		}
	}
	if err != nil {
		http.Error(w, err.Error(), 409)
		return
	}
	if persist && a.Op == "reconcile-result" {
		log.Printf("Conferência automática · %s %dº · %s", a.Result.Name, a.Result.Prize, a.Result.Number)
	}
	if worker {
		if a.LiveRounds != nil {
			s.liveRounds = a.LiveRounds
		}
		if a.Ack {
			w.WriteHeader(http.StatusNoContent)
			return
		}
		z := s.snapshot(now, false)
		text := ""
		var latest int64
		for _, v := range s.Results {
			if v.Day == z.Day && (z.Focus == nil || v.key() == z.Focus.key() || z.Pair != nil && v.key() == z.Pair.key()) && v.At >= latest {
				latest = v.At
				text = fmt.Sprintf("%s · %dº prêmio • %s", v.Name, v.Prize, v.Number)
			}
		}
		suppressed := s.Visual.Paused || s.Visual.HidePrizes
		if suppressed {
			text = ""
		}
		resume, completed := s.liveRecovery(now, z.Schedule)
		json.NewEncoder(&body).Encode(map[string]any{"prefs": s.Settings, "captureID": s.captureID, "previewID": s.previewID, "password": s.password,
			"scene": z.Scene, "stage": z.Stage, "mode": z.Mode, "proofEnabled": !s.manual && !suppressed, "focus": z.Focus, "pair": z.Pair, "latest": latest, "text": text, "textSuppressed": suppressed,
			"day": z.Day, "slots": z.Schedule, "results": z.Results, "pending": z.Pending, "now": z.Now, "resumeLive": resume, "completedLive": completed})
	} else {
		json.NewEncoder(&body).Encode(s.state(now))
	}
}

// Com a central bloqueada, compare a agenda exibida (incluindo estimativas)
// antes de gravar ou remover o ajuste manual.
func (s *Studio) editSchedule(a *Action, now time.Time) error {
	key := a.Focus
	slot := a.Slot
	if a.Op == "slot" {
		slot.Source, slot.Video = "Manual", ""
		slot.Name = strings.TrimSpace(strings.ToUpper(slot.Name))
		if !slot.valid() || slot.Day < day(now) || slot.Day > day(now.AddDate(0, 0, 1)) {
			return errors.New("Escolha hoje ou amanhã e um horário válido.")
		}
		slot.Time = slot.start().Format("15:04")
		key = slot.key()
	}
	// Painéis antigos omitem ExpectedSlot. Um objeto vazio indica uma rodada nova.
	if expected := a.ExpectedSlot; expected != nil {
		var current Slot
		for _, v := range s.agenda(now) {
			if v.key() == key {
				current = v
				break
			}
		}
		if current.Day != expected.Day || current.Name != expected.Name ||
			current.Time != expected.Time || current.Source != expected.Source {
			return errors.New("A agenda mudou. Confira a rodada e o horário antes de continuar.")
		}
		if a.Op == "unslot" && current.Source != "Manual" {
			return nil
		}
	}
	before := slices.Clone(s.Schedule)
	if a.Op == "slot" {
		if !s.slot(slot) {
			return nil
		}
	} else {
		i := slices.IndexFunc(s.Schedule, func(v Slot) bool {
			return v.key() == key && v.Source == "Manual"
		})
		if i < 0 {
			return nil
		}
		s.Schedule = slices.Delete(s.Schedule, i, i+1)
	}
	if err := s.save(); err != nil {
		s.Schedule = before
		return errors.New("Não foi possível gravar os dados no perfil do Windows.")
	}
	return nil
}

func (s *Studio) manualResult(a Action, now time.Time) (bool, error) {
	if a.ExpectedNumber != nil {
		current := ""
		for _, saved := range s.Results {
			if saved.key() == a.Focus && saved.Prize == a.Result.Prize {
				current = saved.Number
				break
			}
		}
		if current != *a.ExpectedNumber {
			return false, errors.New("O resultado mudou. Confira o número publicado antes de continuar.")
		}
	}
	pending := slices.IndexFunc(s.Pending, func(q Review) bool {
		return q.Result.key() == a.Focus && q.Result.Prize == a.Result.Prize
	})
	proposed := ""
	if pending >= 0 {
		proposed = s.Pending[pending].Result.Number
	}
	if a.Op == "result" {
		if a.ExpectedPending != nil && proposed != *a.ExpectedPending {
			return false, errors.New("A pendência mudou. Confira a proposta antes de publicar.")
		}
		schedule := s.agenda(now)
		index := slices.IndexFunc(schedule, func(slot Slot) bool { return slot.key() == a.Focus })
		if index < 0 {
			return false, errors.New("Selecione uma rodada de hoje.")
		}
		a.Result.Slot = schedule[index]
		a.Result.Origin = "Operador"
	} else {
		if pending < 0 && a.Result.Number == "" && a.ExpectedNumber == nil {
			// Painéis antigos enviavam apenas a rodada e a posição.
			return false, nil
		}
		if pending < 0 || a.Result.Number != "" && a.Result.Number != proposed {
			return false, errors.New("A pendência mudou ou já foi resolvida. Confira a lista de resultados.")
		}
		a.Result = s.Pending[pending].Result
		a.Result.Origin = "Conferência manual"
		a.Replace = true
	}
	changed := false
	if a.Op != "discard" {
		var err error
		changed, err = s.record(a.Result, now, a.Replace)
		if err != nil {
			return false, err
		}
	}
	if pending >= 0 {
		s.Pending = slices.Delete(slices.Clone(s.Pending), pending, pending+1)
		changed = true
	}
	return changed, nil
}

func (s *Studio) reconcileResult(a Action, now time.Time, live bool) (bool, error) {
	r := a.Result
	if !s.Settings.Running || !r.valid() || r.Day != day(now) || r.Prize < 1 || r.Prize > 7 ||
		a.ExpectedNumber == nil || a.ExpectedPending == nil || !digits.MatchString(r.Number) {
		return false, errors.New("Conferência automática inválida.")
	}
	position := func(v Result) bool { return v.key() == r.key() && v.Prize == r.Prize }
	pending := slices.IndexFunc(s.Pending, func(review Review) bool { return position(review.Result) })
	if pending < 0 || s.Pending[pending].Result.Number != *a.ExpectedPending {
		return false, nil
	}
	index := slices.IndexFunc(s.Results, position)
	current := ""
	if index >= 0 {
		current = s.Results[index].Number
		r.Slot = s.Results[index].Slot
	} else {
		r.Slot = s.Pending[pending].Result.Slot
	}
	if current != *a.ExpectedNumber {
		return false, nil
	}
	confirmedByLive := live && strings.HasPrefix(r.Origin, "OCR") && r.Number == current
	if !confirmedByLive {
		if !validReviewSources(a.ReviewSources) || !r.rio() && !r.look() || r.start().After(now) {
			return false, errors.New("A conferência exige confirmação de dois portais.")
		}
		if r.Number != current {
			if index >= 0 && slices.Contains([]string{"Operador", "Conferência manual"}, s.Results[index].Origin) {
				return false, nil
			}
			if !s.reviewMatchesBoard(r) {
				return false, nil
			}
			region := "Rio"
			if r.look() {
				region = "LOOK"
			}
			r.Origin = region + " · " + strings.Join(a.ReviewSources, " + ")
			if _, err := s.recordPrize(r, now, index >= 0, false); err != nil {
				return false, err
			}
		}
	}
	s.Pending = slices.Delete(slices.Clone(s.Pending), pending, pending+1)
	return true, nil
}

func validReviewSources(sources []string) bool {
	if len(sources) < 2 || len(sources) > 3 {
		return false
	}
	for i, source := range sources {
		if !slices.Contains([]string{"Certo", "Fácil", "Loterias"}, source) || slices.Contains(sources[:i], source) {
			return false
		}
	}
	return true
}

func (s *Studio) reviewMatchesBoard(candidate Result) bool {
	if candidate.Prize == 6 {
		return s.sixthMatches(candidate)
	}
	if candidate.productSeventh() {
		return s.seventhMatches(candidate)
	}
	board := Studio{Data: Data{Results: []Result{candidate}}}
	for _, saved := range s.Results {
		if saved.key() == candidate.key() && saved.Prize != candidate.Prize {
			board.Results = append(board.Results, saved)
		}
	}
	for _, saved := range board.Results {
		if saved.Prize == 6 && !board.sixthMatches(saved) ||
			saved.productSeventh() && candidate.Prize <= 2 && !board.seventhMatches(saved) {
			return false
		}
	}
	return true
}

func validCrop(c [4]float64) bool {
	return c == [4]float64{} || c[0] >= 0 && c[1] >= 0 && c[2] >= 0.03 && c[3] >= 0.03 && c[0]+c[2] <= 1.00001 && c[1]+c[3] <= 1.00001
}

func (s *Studio) savePreferences(v Preferences) error {
	previous, previousCrops := s.Settings, s.Crops
	channelChanged := v.Channel != previous.Channel
	if channelChanged {
		s.Crops = maps.Clone(previousCrops)
		if s.Crops == nil {
			s.Crops = make(map[string][4]float64)
		}
		s.Crops[previous.Channel] = previous.Crop
		v.Crop = s.Crops[v.Channel]
		if !validCrop(v.Crop) {
			v.Crop = [4]float64{}
		}
	}
	s.Settings = v
	if err := s.save(); err != nil {
		s.Settings, s.Crops = previous, previousCrops
		return errors.New("Não foi possível gravar os dados no perfil do Windows.")
	}
	if !v.Running {
		s.liveRounds = nil
		s.liveCapture = liveCapture{}
	}
	if s.workerReady != 0 && (channelChanged || v.Running != previous.Running) {
		s.workerReady = time.Now().UnixMilli()
	}
	if channelChanged {
		oldFrame := s.previewPath()
		s.captureID = rand.Text()
		s.previewID = ""
		s.liveRounds = nil
		s.liveCapture = liveCapture{}
		delete(s.status, "reader")
		s.status["ocr"] = "Aguardando quadro do canal"
		delete(s.status, "ocrCheck")
		s.status["voice"] = "Em espera"
		s.status["archive"] = "Em espera"
		if v.Running {
			s.status["youtube"] = "Atualizando canal"
			s.status["agenda"] = "Atualizando agenda"
		} else {
			s.status["youtube"] = "Pausado"
		}
		s.checked = 0
		_ = os.Remove(oldFrame)
	}
	return nil
}

func (s *Studio) previewPath() string {
	name := "frame-" + s.captureID
	if s.previewID != "" {
		name += "-" + s.previewID
	}
	return filepath.Join(s.dir, "motor", name+".jpg")
}

const previewUnavailable = "Prévia indisponível · aguardando novo quadro"

// Mesmo critério para o JPEG e para o estado público. A data do sorteio
// pode ser histórica numa reprise, mas o arquivo é gravado no relógio local.
func freshPreview(info fs.FileInfo) bool {
	return info != nil && info.Mode().IsRegular() && info.Size() > 0 && time.Since(info.ModTime()) < 10*time.Second
}

func (s *Studio) displayStatus() map[string]string {
	if !strings.HasPrefix(s.status["youtube"], "Ao vivo") {
		return s.status
	}
	label := "Pausado"
	if s.Settings.Running {
		info, err := os.Stat(s.previewPath())
		if err == nil && s.status["reader"] != "" && freshPreview(info) {
			return s.status
		}
		label = previewUnavailable
	}
	// Preserve o anúncio da sessão e a proteção contra atualização. O próximo
	// quadro válido restaura o rótulo sem reiniciar o leitor nem o placar.
	status := maps.Clone(s.status)
	status["youtube"] = label
	return status
}

func (s *Studio) routes() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /api/mobile", s.mobileLocal)
	mux.HandleFunc("POST /api/mobile", s.mobileLocal)
	mux.HandleFunc("POST /api/visual", s.visualAPI)
	mux.HandleFunc("POST /api/visual/importar", s.visualAPI)
	mux.HandleFunc("GET /media/original/{file}", s.serveOriginal)
	mux.HandleFunc("/api/", s.handle)
	mux.HandleFunc("GET /api/guardian", s.guardianStatus)
	mux.HandleFunc("GET /api/guardian/auditoria", s.guardianAudit)
	mux.HandleFunc("GET /api/guardian/resultados", s.verificationStatus)
	mux.HandleFunc("GET /api/guardian/programa", s.programHistory)
	mux.HandleFunc("GET /api/guardian/programa/{id}", s.programHistory)
	mux.HandleFunc("POST /api/guardian/ocr", s.guardianReadImage)
	mux.HandleFunc("GET /api/guardian/modelos", s.guardianModelList)
	mux.HandleFunc("POST /api/guardian/assessor", s.guardianAnalyze)
	mux.HandleFunc("/api/guardian/freellmapi", s.guardianGatewayConfig)
	mux.HandleFunc("GET /api/guardian/automacao", s.guardianAutomationStatus)
	mux.HandleFunc("POST /api/guardian/automacao", s.guardianAutomationSettings)
	mux.HandleFunc("POST /api/guardian/recuperar", s.guardianRecoverNow)
	mux.HandleFunc("GET /api/atualizacao", s.updateStatus)
	mux.HandleFunc("POST /api/atualizacao/pasta", s.openDownloads)
	mux.HandleFunc("POST /api/atualizacao/instalar", s.installUpdate)
	mux.HandleFunc("POST /api/musica", s.uploadMusic)
	mux.HandleFunc("POST /api/palpites/ler", s.readGuessUpload)
	mux.HandleFunc("GET /media/musica", s.serveMusic)
	mux.HandleFunc("GET /media/kiara.webm", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "video/webm")
		w.Header().Set("Cross-Origin-Resource-Policy", "same-origin")
		http.ServeFile(w, r, filepath.Join(s.dir, "media", "kiara.webm"))
	})
	mux.HandleFunc("/frame.jpg", func(w http.ResponseWriter, r *http.Request) {
		s.Lock()
		capture, preview, reader, p := s.captureID, s.previewID, s.status["reader"], s.previewPath()
		s.Unlock()
		query := r.URL.Query()
		if query.Get("captura") != "" && query.Get("captura") != capture ||
			query.Has("previa") && query.Get("previa") != preview || preview != "" && reader == "" {
			http.NotFound(w, r)
			return
		}
		frame, err := os.Open(p)
		if err != nil {
			http.NotFound(w, r)
			return
		}
		info, err := frame.Stat()
		if err != nil || !freshPreview(info) {
			frame.Close()
			http.NotFound(w, r)
			return
		}
		tag := fmt.Sprintf("\"%x-%x\"", info.ModTime().UnixNano(), info.Size())
		w.Header().Set("ETag", tag)
		if r.Header.Get("If-None-Match") == tag {
			frame.Close()
			w.WriteHeader(http.StatusNotModified)
			return
		}
		data, err := io.ReadAll(frame)
		frame.Close()
		if err != nil {
			http.NotFound(w, r)
			return
		}
		w.Header().Set("Content-Type", "image/jpeg")
		http.ServeContent(w, r, "frame.jpg", info.ModTime(), bytes.NewReader(data))
	})
	files, _ := fs.Sub(resources, "web")
	static := http.FileServer(http.FS(files))
	mux.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/tv" || r.URL.Path == "/espera" || r.URL.Path == "/resultados" {
			r.URL.Path = "/tv.html"
		}
		static.ServeHTTP(w, r)
	})
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Host != s.address {
			http.Error(w, "Acesso local", 403)
			return
		}
		w.Header().Set("Cache-Control", "no-store")
		w.Header().Set("Referrer-Policy", "no-referrer")
		w.Header().Set("Content-Security-Policy", "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; style-src 'self' 'unsafe-inline'; frame-ancestors 'self'; object-src 'none'")
		mux.ServeHTTP(w, r)
	})
}
func open(url string) {
	if runtime.GOOS == "windows" {
		exec.Command("rundll32.exe", "url.dll,FileProtocolHandler", url).Start()
	}
}
func windowsProfileDirectory(base, executable string) string {
	home := filepath.Join(base, "KyaraStudio3")
	prepared := filepath.Join(base, "SentinelX", "workspace", "Kyara-Studio-3")
	if strings.EqualFold(filepath.Clean(executable), filepath.Join(prepared, updateExe)) {
		if profile, err := os.Stat(filepath.Join(prepared, "estudio.json")); err == nil && profile.Mode().IsRegular() {
			return prepared
		}
	}
	if _, err := os.Stat(home); os.IsNotExist(err) {
		if marker, err := os.ReadFile(filepath.Join(prepared, "perfil-kyara.txt")); err == nil && strings.TrimSpace(string(marker)) == "Kyara Studio 3" {
			return prepared
		}
	}
	return home
}

func main() {
	if len(os.Args) == 2 && os.Args[1] == "-aplicar-atualizacao-validada" {
		if err := runUpdate(); err != nil {
			log.Fatal(err)
		}
		return
	}
	base := os.Getenv("LOCALAPPDATA")
	if base == "" {
		base, _ = os.UserConfigDir()
	}
	home := filepath.Join(base, "KyaraStudio3")
	if runtime.GOOS == "windows" {
		self, _ := os.Executable()
		home = windowsProfileDirectory(base, self)
	}
	dir := flag.String("dir", home, "dados")
	port := flag.Int("port", 18863, "porta")
	quiet := flag.Bool("quiet", false, "sem abrir navegador")
	manual := flag.Bool("manual", false, "somente painel")
	flag.Parse()
	if e := os.MkdirAll(*dir, 0700); e != nil {
		log.Fatal(e)
	}
	file, e := os.OpenFile(filepath.Join(*dir, "central.log"), os.O_CREATE|os.O_WRONLY|os.O_APPEND, 0600)
	if e == nil {
		defer file.Close()
		log.SetOutput(file)
	}
	s := &Studio{address: fmt.Sprintf("127.0.0.1:%d", *port), dir: *dir, mode: "auto", manual: *manual,
		token: rand.Text(), bootID: rand.Text(), captureID: rand.Text(), retry: make(chan struct{}, 1), quit: make(chan struct{}, 1),
		status: map[string]string{"engine": "Iniciando", "obs": "Aguardando", "youtube": "Aguardando o leitor", "voice": "Aguardando", "ocr": "Aguardando"}}
	url := "http://" + s.address + "/"
	ln, e := net.Listen("tcp4", s.address)
	if e != nil {
		log.Print(e)
		if !*quiet {
			open(url)
		}
		return
	}
	if e = s.load(); e != nil {
		log.Fatal(e)
	}
	s.loadHistory()
	if *manual {
		s.status["startup"] = "Ensaio local"
	} else if e = setStartup(s.Settings.Startup, s.dir); e != nil {
		log.Print("Abertura automática ", e)
		s.status["startup"] = "Configure em OBS e ajustes"
	} else if s.Settings.Startup {
		s.status["startup"] = "Ativa"
	} else {
		s.status["startup"] = "Desativada"
	}
	if s.Settings.Remember {
		if b, err := os.ReadFile(filepath.Join(s.dir, "obs.dpapi")); err == nil {
			if pwd, e := protect(b, false); e == nil {
				s.password = string(pwd)
			}
		}
	}
	if *manual {
		s.status["engine"] = "Modo manual"
	}
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	s.guardian.load(filepath.Join(s.dir, "guardian-estados.json"))
	s.verification.load(filepath.Join(s.dir, "guardian-resultados.json"))
	s.recovery.load(filepath.Join(s.dir, "guardian-recuperacoes.json"), time.Now())
	go s.observeGuardian(ctx)
	go s.observeRecovery(ctx)
	go s.observeResults(ctx)
	if s.MobileEnabled {
		if err := s.startMobile(); err != nil {
			s.mobile.problem = err.Error()
			log.Print("Conexão Android: ", err)
		}
	}
	defer s.stopMobile()
	srv := &http.Server{Handler: s.routes(), ReadHeaderTimeout: 5 * time.Second}
	go srv.Serve(ln)
	if !*manual && runtime.GOOS == "windows" {
		go removeCompletedUpdates()
	}
	log.Print("Kyara Studio ", version, " ", url)
	if !*quiet {
		open(url)
	}
	if !*manual {
		go s.supervise(ctx)
	}
	<-s.quit
	cancel()
	time.Sleep(500 * time.Millisecond)
	srv.Close()
}
