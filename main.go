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

//go:embed web motor/*.py motor/requirements.txt motor/*.bat
var resources embed.FS

type Action struct {
	Rank                                                  *PublicRanking
	History                                               []PriorWinner
	Note                                                  string
	Op, Scene, Focus, Password, Key, Value, Last, Channel string
	CaptureID, PreviewID, Reader, LiveVideo               string
	Reset, Replace, Ack, ReleaseLive                      bool
	ID                                                    int64
	Settings                                              Preferences
	Guess                                                 Guess
	Guesses                                               []Guess
	GuessText, GuessRevision, GuessDate                   string
	GuessBase                                             []Guess
	GuessTarget                                           string
	Music                                                 Music
	Slot                                                  Slot
	ExpectedSlot                                          *Slot
	Schedule                                              []Slot
	LiveRounds                                            []Slot
	Result                                                Result
	Archive                                               []Result
	ExpectedNumber                                        *string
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
	persist := false
	var err error
	if worker {
		if a.Channel != "" && a.Channel != s.Settings.Channel {
			http.Error(w, "Canal alterado.", 409)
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
			s.liveRounds = a.LiveRounds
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
			if a.Key == "program" && (s.programPending || s.status[a.Key] != a.Value) {
				switch a.Value {
				case "Kyara 3 | Espera", "Kyara 3 | Resultados", "Cena externa", "Sem confirmação":
					s.programPending = false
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
			if a.Key != "archiveLook" || a.Result.Prize != 0 || len(a.Schedule) != 0 || len(a.Archive) != 7 || !s.Settings.Running {
				http.Error(w, "Arquivo de resultados inválido.", http.StatusConflict)
				return
			}
			if _, err = s.archiveLook(a.Archive, now); err != nil {
				http.Error(w, err.Error(), http.StatusConflict)
				return
			}
		}
		for _, slot := range a.Schedule {
			if slot.Day >= day(now) && slot.Day <= day(now.AddDate(0, 0, 1)) {
				persist = s.slot(slot) || persist
			}
		}
		if a.Result.Prize > 0 && s.Settings.Running {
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
				if ok && repair {
					s.Pending = slices.DeleteFunc(s.Pending, func(v Review) bool {
						return v.Result.key() == a.Result.key() && v.Result.Prize == a.Result.Prize
					})
				}
				if ok && a.Result.Origin != "Arquivo do canal" {
					s.last = fmt.Sprintf("%s · %dº · %s", a.Result.Name, a.Result.Prize, a.Result.Number)
				}
			}
		}
	} else {
		switch a.Op {
		case "guess", "remove":
			err = s.applyLegacyGuess(a, now)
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
			if a.Music.ID != "" && a.Music.ID != v.ID {
				err = errors.New("A faixa mudou. Confira a música atual antes de continuar.")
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
		case "slot", "unslot":
			err = s.applyPanelSchedule(a, now)
		case "result", "accept", "discard":
			err = s.applyPanelResult(a, now)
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
			err = s.savePreferences(v, now, nil)
		case "crop":
			if a.CaptureID != s.captureID || a.PreviewID != s.previewID {
				err = errors.New("O canal mudou. Selecione o recorte no novo quadro.")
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
			err = s.savePreferences(v, now, nil)
		case "settings":
			v := a.Settings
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
			password := s.password
			if a.Reset {
				password = ""
			} else if a.Password != "" {
				password = a.Password
			}
			v.Remember = v.Remember && password != ""
			err = s.savePreferences(v, now, &password)
		case "power":
			v := s.Settings
			v.Running = !v.Running
			err = s.savePreferences(v, now, nil)
		case "retry":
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
			err = errors.New("Não foi possível gravar os dados no perfil do Windows.")
		}
	}
	if err != nil {
		http.Error(w, err.Error(), 409)
		return
	}
	if worker {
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
		json.NewEncoder(&body).Encode(map[string]any{"prefs": s.Settings, "captureID": s.captureID, "password": s.password,
			"scene": z.Scene, "stage": z.Stage, "mode": z.Mode, "proofEnabled": !s.manual && !suppressed, "focus": z.Focus, "pair": z.Pair, "latest": latest, "text": text, "textSuppressed": suppressed,
			"day": z.Day, "slots": z.Schedule, "results": z.Results, "now": z.Now, "resumeLive": resume, "completedLive": completed})
	} else {
		json.NewEncoder(&body).Encode(s.state(now))
	}
}

// Os comandos individuais antigos não criam revisões da planilha.
func (s *Studio) applyLegacyGuess(a Action, now time.Time) error {
	previous := s.Guesses
	if a.Op == "guess" {
		if err := s.guess(a.Guess, now); err != nil {
			return err
		}
	} else {
		i := slices.IndexFunc(previous, func(g Guess) bool { return g.ID == a.ID })
		if i < 0 {
			return nil
		}
		s.Guesses = slices.Delete(slices.Clone(previous), i, i+1)
	}
	if err := s.save(); err != nil {
		s.Guesses = previous
		return errors.New("Não foi possível gravar os dados no perfil do Windows.")
	}
	return nil
}

func validCrop(c [4]float64) bool {
	return c == [4]float64{} || c[0] >= 0 && c[1] >= 0 && c[2] >= 0.03 && c[3] >= 0.03 && c[0]+c[2] <= 1.00001 && c[1]+c[3] <= 1.00001
}

func (s *Studio) configureStartup(enabled bool) error {
	if s.manual {
		s.status["startup"] = "Ensaio local"
		return nil
	}
	if err := setStartup(enabled, s.dir); err != nil {
		return err
	}
	if enabled {
		s.status["startup"] = "Ativa"
	} else {
		s.status["startup"] = "Desativada"
	}
	return nil
}

func (s *Studio) applyConnection(password string) error {
	file := filepath.Join(s.dir, "obs.dpapi")
	if s.Settings.Remember {
		// Substitua o arquivo anterior somente após proteger e gravar a nova senha.
		data, err := protect([]byte(password), true)
		if err != nil {
			return errors.New("Não foi possível proteger a senha no Windows.")
		}
		defer os.Remove(file + ".tmp")
		if os.WriteFile(file+".tmp", data, 0600) != nil || os.Rename(file+".tmp", file) != nil {
			return errors.New("Não foi possível salvar a senha protegida do OBS.")
		}
	} else if err := os.Remove(file); err != nil && !os.IsNotExist(err) {
		return errors.New("Falha ao remover a senha local.")
	}
	s.password = password
	return nil
}

// Somente o formulário de ajustes envia obsPassword. As demais ações preservam
// a conexão do OBS e a inicialização do Windows.
func (s *Studio) savePreferences(v Preferences, now time.Time, obsPassword *string) error {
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
	if obsPassword != nil {
		err := s.configureStartup(v.Startup)
		if err != nil {
			err = errors.New("Não foi possível configurar a abertura automática no Windows.")
		} else if err = s.applyConnection(*obsPassword); err != nil && previous.Startup != v.Startup {
			if s.configureStartup(previous.Startup) != nil {
				err = errors.Join(err, errors.New("Confira a abertura automática no Windows."))
			}
		}
		if err != nil {
			s.Settings, s.Crops = previous, previousCrops
			if s.save() != nil {
				return errors.Join(err, errors.New("Não foi possível restaurar os ajustes no disco."))
			}
			return err
		}
	}
	if !v.Running || !previous.Running {
		s.liveRounds = nil
		s.liveCapture = liveCapture{}
	}
	if s.workerReady != 0 && (channelChanged || v.Running != previous.Running) {
		s.workerReady = now.UnixMilli()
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

func (s *Studio) displayYouTube() string {
	if !strings.HasPrefix(s.status["youtube"], "Ao vivo") {
		return s.status["youtube"]
	}
	if !s.Settings.Running {
		return "Pausado"
	}
	info, err := os.Stat(s.previewPath())
	if err == nil && s.status["reader"] != "" && freshPreview(info) {
		return s.status["youtube"]
	}
	return previewUnavailable
}

func (s *Studio) displayOBS(now time.Time) string {
	obs := s.status["obs"]
	if !strings.HasPrefix(obs, "Conectado") {
		return obs
	}
	if !s.Settings.Running {
		return "Pausado"
	}
	if s.workerGeneration != 0 && s.obsStatusAt == 0 {
		return "Aguardando confirmação do OBS"
	}
	// O texto só muda quando o OBS muda. O pulso confirma a continuidade.
	if recoveryAge(now, max(s.obsPulse, s.obsStatusAt)) >= guardianStale {
		return "OBS indisponível · sem confirmação recente"
	}
	return obs
}

func (s *Studio) displayStatus(now time.Time) map[string]string {
	youtube, obs := s.displayYouTube(), s.displayOBS(now)
	hideProgram := s.status["program"] != "" && (s.programPending || !strings.HasPrefix(obs, "Conectado"))
	if youtube == s.status["youtube"] && obs == s.status["obs"] && !hideProgram {
		return s.status
	}
	// A retomada usa as confirmações originais, mesmo quando já não são atuais.
	status := maps.Clone(s.status)
	if youtube != s.status["youtube"] {
		status["youtube"] = youtube
	}
	if obs != s.status["obs"] {
		status["obs"] = obs
	}
	if hideProgram {
		status["program"] = "Sem confirmação"
		delete(status, "programAt")
	}
	return status
}

func (s *Studio) routes() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /api/resultados/ontem", s.yesterdayResults)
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
	// Um perfil já preparado via SentinelX pode ser reaberto inclusive pelo EXE baixado.
	prepared := filepath.Join(base, "SentinelX", "workspace", "Kyara-Studio-3")
	if _, e := os.Stat(home); os.IsNotExist(e) && runtime.GOOS == "windows" {
		if marker, err := os.ReadFile(filepath.Join(prepared, "perfil-kyara.txt")); err == nil && strings.TrimSpace(string(marker)) == "Kyara Studio 3" {
			home = prepared
		}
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
	if e = s.configureStartup(s.Settings.Startup); e != nil {
		log.Print("Abertura automática ", e)
		s.status["startup"] = "Configure em OBS e ajustes"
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
