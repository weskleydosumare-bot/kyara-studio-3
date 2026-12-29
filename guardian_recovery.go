package main

import (
	"context"
	"encoding/json"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"sync"
	"time"
)

const (
	guardianStale       = 3 * time.Minute
	guardianVerify      = 5 * time.Minute
	guardianCooldown    = 10 * time.Minute
	guardianHourlyLimit = 3
)

type guardianOptions struct{ Automatic bool }

// O histórico contém apenas identificadores fixos e horários. Textos recebidos
// da live, respostas da IA, palpites e credenciais não entram nas ações.
type recoveryEvent struct {
	At           time.Time
	Finished     *time.Time `json:",omitempty"`
	Cause, State string
	Generation   uint64
	Action       string   `json:",omitempty"`
	Evidence     []string `json:",omitempty"`
}

type guardianRecovery struct {
	mu           sync.Mutex
	events       []recoveryEvent
	storageError string
	live         *liveCapture
	previewID    string
	verifyOBS    bool
}

type recoveryHealth struct {
	automatic, running, manual, updating bool
	engine                               string
	generation                           uint64
	ready, worker, reader, obs           int64
	live                                 *liveCapture
	previewID                            string
	frameAt                              int64
	obsStatus                            string
	obsStatusAt                          int64
}

func (s *Studio) recoveryHealth(now time.Time) recoveryHealth {
	s.Lock()
	defer s.Unlock()
	h := recoveryHealth{automatic: s.Guardian.Automatic, running: s.Settings.Running,
		manual: s.manual, updating: s.updating, engine: s.status["engine"], generation: s.workerGeneration,
		ready: s.workerReady, worker: s.pulse, reader: s.readerPulse, obs: s.obsPulse,
		live: s.resumableLive(now, nil), previewID: s.previewID, obsStatus: s.status["obs"], obsStatusAt: s.obsStatusAt}
	if h.live != nil && h.previewID != "" {
		if info, err := os.Stat(s.previewPath()); err == nil && info.Mode().IsRegular() &&
			info.Size() > 0 && now.Sub(info.ModTime()) < 10*time.Second {
			h.frameAt = info.ModTime().UnixMilli()
		}
	}
	return h
}

func recoveryAge(now time.Time, at int64) time.Duration {
	if at == 0 {
		return 0
	}
	return max(0, now.Sub(time.UnixMilli(at)))
}

func (h recoveryHealth) cause(now time.Time) string {
	// Instalação, carregamento de modelos e quedas do processo já pertencem ao
	// supervisor. O Guardian só trata uma rotina que estava pronta e parou.
	if !h.running || h.manual || h.updating || h.engine != "Pronto" || h.ready == 0 ||
		recoveryAge(now, h.ready) < guardianStale {
		return ""
	}
	for _, item := range []struct {
		id string
		at int64
	}{
		{"motor-sem-resposta", h.worker}, {"leitor-sem-progresso", h.reader}, {"controle-obs-sem-progresso", h.obs},
	} {
		at := item.at
		if at < h.ready {
			at = h.ready
		}
		if recoveryAge(now, at) >= guardianStale {
			return item.id
		}
	}
	return ""
}

func recoveryCauseLabel(cause string) string {
	switch cause {
	case "motor-sem-resposta":
		return "Motor sem resposta"
	case "leitor-sem-progresso":
		return "Leitor sem progresso"
	case "controle-obs-sem-progresso":
		return "Controle do OBS sem progresso"
	default:
		return ""
	}
}

func (g *guardianRecovery) load(path string, now time.Time) {
	info, err := os.Stat(path)
	if os.IsNotExist(err) {
		return
	}
	if err != nil || !info.Mode().IsRegular() || info.Size() > 64<<10 {
		g.storageError = "O histórico de recuperação não pôde ser conferido. A recuperação automática foi suspensa."
		return
	}
	b, err := os.ReadFile(path)
	if os.IsNotExist(err) {
		return
	}
	if err != nil || len(b) > 64<<10 || json.Unmarshal(b, &g.events) != nil || len(g.events) > 50 {
		g.storageError = "O histórico de recuperação não pôde ser conferido. A recuperação automática foi suspensa."
		return
	}
	for i := range g.events {
		e := &g.events[i]
		if e.At.IsZero() || e.At.After(now.Add(time.Minute)) || recoveryCauseLabel(e.Cause) == "" {
			g.storageError = "O histórico de recuperação contém um registro inválido. A recuperação automática foi suspensa."
			return
		}
		if e.State == "Verificando" {
			e.State, e.Finished = "Central reiniciada antes da confirmação", &now
		}
	}
}

func (g *guardianRecovery) save(path string) bool {
	b, err := json.Marshal(g.events)
	if err == nil {
		err = os.WriteFile(path+".tmp", b, 0600)
	}
	if err == nil {
		err = os.Rename(path+".tmp", path)
	}
	if err != nil {
		g.storageError = "Não foi possível registrar a recuperação. Novas tentativas foram suspensas."
		return false
	}
	return true
}

func (g *guardianRecovery) remaining(now time.Time) (int, time.Time) {
	var recent []time.Time
	var next time.Time
	for _, e := range g.events {
		if now.Sub(e.At) < time.Hour {
			recent = append(recent, e.At)
		}
		if due := e.At.Add(guardianCooldown); due.After(next) {
			next = due
		}
	}
	if len(recent) >= guardianHourlyLimit {
		slices.SortFunc(recent, func(a, b time.Time) int { return a.Compare(b) })
		if due := recent[len(recent)-guardianHourlyLimit].Add(time.Hour); due.After(next) {
			next = due
		}
	}
	return max(0, guardianHourlyLimit-len(recent)), next
}

// tick é serializado também para chamadas simultâneas da API. Somente o canal
// fixo do supervisor recebe a ação; não existe comando executável fornecido por IA.
func (s *Studio) recoverTick(now time.Time) {
	g := &s.recovery
	g.mu.Lock()
	defer g.mu.Unlock()
	h := s.recoveryHealth(now)
	path := filepath.Join(s.dir, "guardian-recuperacoes.json")
	if n := len(g.events); n > 0 && g.events[n-1].State == "Verificando" {
		e := &g.events[n-1]
		state := ""
		obsConfirmed := g.verifyOBS && h.obsStatusAt > e.At.UnixMilli() && strings.HasPrefix(h.obsStatus, "Conectado")
		resumed := g.live != nil && h.live != nil && *h.live == *g.live &&
			h.previewID != g.previewID && h.frameAt > e.At.UnixMilli()
		switch {
		case !h.running || !h.automatic || h.manual || h.updating:
			state = "Acompanhamento interrompido pelas configurações"
		case h.generation > e.Generation && h.engine == "Pronto" && h.ready > e.At.UnixMilli() &&
			h.worker > h.ready && h.reader > h.ready && h.obs > h.ready &&
			recoveryAge(now, h.worker) < 30*time.Second && recoveryAge(now, h.reader) < 30*time.Second && recoveryAge(now, h.obs) < 30*time.Second &&
			(g.live == nil || resumed) && (!g.verifyOBS || obsConfirmed):
			state = "Rotinas voltaram a responder"
			e.Evidence = []string{"Novo motor e rotinas em atividade"}
			if resumed {
				e.Evidence = append(e.Evidence, "Quadro recente do mesmo vídeo")
			}
			if obsConfirmed {
				e.Evidence = append(e.Evidence, "Conexão do OBS confirmada")
			}
		case !now.Before(e.At.Add(guardianVerify)):
			state = "Retorno não confirmado no prazo"
		}
		if state != "" {
			e.State, e.Finished = state, &now
			g.live, g.previewID, g.verifyOBS = nil, "", false
			g.save(path)
		}
		return
	}
	if !h.automatic || g.storageError != "" {
		return
	}
	cause := h.cause(now)
	left, next := g.remaining(now)
	if cause == "" || left == 0 || now.Before(next) {
		return
	}
	// Revalide sob o mesmo bloqueio usado pela pausa e pela troca de configuração.
	s.Lock()
	defer s.Unlock()
	if !s.Guardian.Automatic || !s.Settings.Running || s.updating || s.workerGeneration != h.generation ||
		s.workerReady != h.ready || s.pulse != h.worker || s.readerPulse != h.reader || s.obsPulse != h.obs || len(s.retry) != 0 {
		return
	}
	g.events = append(g.events, recoveryEvent{At: now, Cause: cause, State: "Verificando",
		Generation: h.generation, Action: "Reiniciar o motor e conferir a retomada"})
	if len(g.events) > 50 {
		g.events = g.events[len(g.events)-50:]
	}
	if !g.save(path) {
		return
	}
	g.live, g.previewID = h.live, h.previewID
	g.verifyOBS = cause == "controle-obs-sem-progresso" ||
		(h.obsStatusAt != 0 && strings.HasPrefix(h.obsStatus, "Conectado"))
	select {
	case s.retry <- struct{}{}:
	default:
		g.events[len(g.events)-1].State = "Supervisor já estava ocupado"
		g.events[len(g.events)-1].Finished = &now
		g.save(path)
	}
}

func (s *Studio) observeRecovery(ctx context.Context) {
	tick := time.NewTicker(5 * time.Second)
	defer tick.Stop()
	for {
		s.recoverTick(time.Now())
		select {
		case <-ctx.Done():
			return
		case <-tick.C:
		}
	}
}

type recoveryReport struct {
	At                                                                           time.Time
	Automatic                                                                    bool
	State, Issue, StorageError                                                   string
	StaleSeconds, VerifySeconds, CooldownSeconds, HourlyLimit, AttemptsRemaining int
	NextAttempt                                                                  *time.Time `json:",omitempty"`
	WorkerAgeSeconds, ReaderAgeSeconds, OBSAgeSeconds                            *int64
	Events                                                                       []recoveryEvent
}

func (s *Studio) recoveryReport(now time.Time) recoveryReport {
	g := &s.recovery
	g.mu.Lock()
	defer g.mu.Unlock()
	h := s.recoveryHealth(now)
	left, next := g.remaining(now)
	report := recoveryReport{At: now, Automatic: h.automatic, State: "Monitorando as rotinas",
		Issue: recoveryCauseLabel(h.cause(now)), StorageError: g.storageError,
		StaleSeconds: int(guardianStale / time.Second), VerifySeconds: int(guardianVerify / time.Second),
		CooldownSeconds: int(guardianCooldown / time.Second), HourlyLimit: guardianHourlyLimit,
		AttemptsRemaining: left, Events: append([]recoveryEvent{}, g.events...)}
	if now.Before(next) {
		report.NextAttempt = &next
	}
	ages := []struct {
		value  int64
		target **int64
	}{{h.worker, &report.WorkerAgeSeconds}, {h.reader, &report.ReaderAgeSeconds}, {h.obs, &report.OBSAgeSeconds}}
	for _, item := range ages {
		if item.value != 0 {
			age := int64(recoveryAge(now, item.value) / time.Second)
			*item.target = &age
		}
	}
	switch {
	case g.storageError != "":
		report.State = "Histórico indisponível"
	case h.manual:
		report.State = "Ensaio local; recuperação suspensa"
	case !h.running:
		report.State = "Leitor pausado"
	case !h.automatic:
		report.State = "Recuperação automática desativada"
	case h.updating:
		report.State = "Atualização em andamento"
	case len(g.events) > 0 && g.events[len(g.events)-1].State == "Verificando":
		report.State = "Verificando o retorno após reinício"
	case h.engine == "Falha ao encerrar leitor · aguardando liberação":
		report.State = "Aguardando a liberação do leitor antigo"
	case h.ready == 0 || h.engine != "Pronto":
		report.State = "Aguardando o supervisor preparar o motor"
	case report.Issue != "" && (left == 0 || now.Before(next)):
		report.State = "Aguardando intervalo entre tentativas"
		if left == 0 {
			report.State = "Limite de recuperação atingido · confira o histórico"
		}
	}
	return report
}

func (s *Studio) guardianAutomationStatus(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	json.NewEncoder(w).Encode(s.recoveryReport(time.Now()))
}

func (s *Studio) recoveryRequest(w http.ResponseWriter, r *http.Request, target any) bool {
	if !s.guardianOrigin(w, r) {
		return false
	}
	if r.Header.Get("Content-Type") != "application/json" {
		http.Error(w, "Use uma solicitação JSON.", 400)
		return false
	}
	decoder := json.NewDecoder(http.MaxBytesReader(w, r.Body, 1024))
	decoder.DisallowUnknownFields()
	if decoder.Decode(target) != nil || decoder.Decode(new(any)) != io.EOF {
		http.Error(w, "Configuração inválida.", 400)
		return false
	}
	return true
}

func (s *Studio) guardianAutomationSettings(w http.ResponseWriter, r *http.Request) {
	var input struct{ Automatic *bool }
	if !s.recoveryRequest(w, r, &input) {
		return
	}
	if input.Automatic == nil {
		http.Error(w, "Informe a opção de recuperação.", 400)
		return
	}
	s.Lock()
	previous := s.Guardian
	s.Guardian.Automatic = *input.Automatic
	err := s.save()
	if err != nil {
		s.Guardian = previous
	}
	s.Unlock()
	if err != nil {
		http.Error(w, "Não foi possível salvar a opção no perfil.", 500)
		return
	}
	s.guardianAutomationStatus(w, r)
}

func (s *Studio) guardianRecoverNow(w http.ResponseWriter, r *http.Request) {
	var input struct{}
	if !s.recoveryRequest(w, r, &input) {
		return
	}
	s.recoverTick(time.Now())
	s.guardianAutomationStatus(w, r)
}
