package main

import (
	"crypto/subtle"
	"crypto/tls"
	"encoding/json"
	"errors"
	"io"
	"net"
	"net/http"
	"net/netip"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"sync"
	"time"
)

type mobileDevice struct {
	ID   string
	Name string
	At   int64
}
type mobileTicket struct {
	Token, Action string
	Until         time.Time
}
type mobileAttempt struct {
	Count int
	Until time.Time
}
type mobileService struct {
	sync.Mutex
	bind                                netip.AddrPort
	port                                int
	server                              *http.Server
	fingerprint, code, address, problem string
	until                               time.Time
	devices                             map[string]mobileDevice
	tickets                             map[string]mobileTicket
	attempts                            map[string]mobileAttempt
}

func (m *mobileService) addresses() []string {
	if m.bind.IsValid() {
		return []string{m.bind.Addr().String()}
	}
	return mobileAddresses()
}

// O painel também precisa dos pareamentos com a conexão desativada.
// Chamar sob o bloqueio de mobileService.
func (s *Studio) loadMobileDevices() error {
	devices := map[string]mobileDevice{}
	b, err := os.ReadFile(filepath.Join(s.dir, "mobile-pareamentos.json"))
	if err != nil && !errors.Is(err, os.ErrNotExist) {
		return err
	}
	if err == nil && (json.Unmarshal(b, &devices) != nil || devices == nil) {
		return errors.New("Não foi possível ler os pareamentos no PC")
	}
	s.mobile.devices = devices
	return nil
}

func (s *Studio) startMobile() error {
	m := &s.mobile
	m.Lock()
	defer m.Unlock()
	if m.server != nil {
		return nil
	}
	certificate, fingerprint, err := mobileIdentity(s.dir)
	if err != nil {
		return err
	}
	if err := s.loadMobileDevices(); err != nil {
		return err
	}
	address := &net.TCPAddr{Port: mobilePort}
	if m.bind.IsValid() {
		address = net.TCPAddrFromAddrPort(m.bind)
	}
	ln, err := net.ListenTCP("tcp4", address)
	if err != nil {
		return errors.New("A porta da conexão Android está ocupada")
	}
	m.tickets, m.attempts = map[string]mobileTicket{}, map[string]mobileAttempt{}
	m.fingerprint, m.problem = fingerprint, ""
	m.port = ln.Addr().(*net.TCPAddr).Port
	server := &http.Server{Handler: s.mobileHandler(), ReadHeaderTimeout: 5 * time.Second, ReadTimeout: 8 * time.Second,
		WriteTimeout: 8 * time.Second, IdleTimeout: 15 * time.Second, MaxHeaderBytes: 8192,
		TLSConfig: &tls.Config{MinVersion: tls.VersionTLS12, Certificates: []tls.Certificate{certificate}}}
	m.server = server
	go func() { _ = server.Serve(tls.NewListener(ln, server.TLSConfig)) }()
	return nil
}

func (s *Studio) stopMobile() {
	m := &s.mobile
	m.Lock()
	defer m.Unlock()
	if m.server != nil {
		_ = m.server.Close()
	}
	m.server, m.code, m.until = nil, "", time.Time{}
	m.tickets = map[string]mobileTicket{}
}

func mobileJSON(w http.ResponseWriter, code int, value any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.Header().Set("Cache-Control", "no-store")
	w.Header().Set("X-Content-Type-Options", "nosniff")
	w.WriteHeader(code)
	_ = json.NewEncoder(w).Encode(value)
}

func mobileRead(w http.ResponseWriter, r *http.Request, target any, limit int64) bool {
	if r.Method != "POST" || r.Header.Get("Content-Type") != "application/json" {
		mobileJSON(w, 400, map[string]string{"error": "Pedido inválido"})
		return false
	}
	decoder := json.NewDecoder(http.MaxBytesReader(w, r.Body, limit))
	decoder.DisallowUnknownFields()
	if decoder.Decode(target) != nil || decoder.Decode(new(any)) != io.EOF {
		mobileJSON(w, 400, map[string]string{"error": "Dados inválidos"})
		return false
	}
	return true
}

func (s *Studio) mobileHandler() http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		peer, local := mobilePeer(r.RemoteAddr)
		if !local || r.TLS == nil || r.Header.Get("Origin") != "" {
			mobileJSON(w, 403, map[string]string{"error": "Conexão privada necessária"})
			return
		}
		if r.URL.Path == "/operacao/parear" {
			s.mobilePair(w, r, peer)
			return
		}
		token := strings.TrimPrefix(r.Header.Get("Authorization"), "Bearer ")
		if len(token) != 43 || !strings.HasPrefix(r.Header.Get("Authorization"), "Bearer ") {
			mobileJSON(w, 401, map[string]string{"error": "Pareamento necessário"})
			return
		}
		key := mobileDigest(token)
		s.mobile.Lock()
		_, allowed := s.mobile.devices[key]
		s.mobile.Unlock()
		if !allowed {
			mobileJSON(w, 401, map[string]string{"error": "Pareamento revogado"})
			return
		}
		switch r.URL.Path {
		case "/operacao/estado":
			if r.Method != "GET" {
				mobileJSON(w, 405, map[string]string{"error": "Método inválido"})
				return
			}
			s.Lock()
			state := s.mobileState(time.Now())
			hold := s.Visual.Paused
			s.Unlock()
			mobileJSON(w, 200, map[string]any{"simulation": false, "product": "Kyara Studio 3", "version": version, "hold": hold,
				"actions": mobileActions(hold), "studio": state})
		case "/operacao/historico":
			if r.Method != "GET" {
				mobileJSON(w, 405, map[string]string{"error": "Método inválido"})
				return
			}
			minimum := day(time.Now().AddDate(0, 0, -30))
			maximum := day(time.Now())
			s.Lock()
			rows := []mobileResult{}
			for _, result := range s.Results {
				if result.Day >= minimum && result.Day <= maximum {
					rows = append(rows, mobilePrize(result))
				}
			}
			s.Unlock()
			mobileJSON(w, 200, map[string]any{"results": rows})

		case "/operacao/obs":
			if r.Method != "GET" {
				mobileJSON(w, 405, map[string]string{"error": "Método inválido"})
				return
			}
			s.Lock()
			status := s.displayOBS(time.Now())
			automatic := s.Settings.Switch
			s.Unlock()
			mode := "incerto"
			if strings.HasPrefix(status, "Conectado") {
				if automatic {
					mode = "automatico"
				} else {
					mode = "manual"
				}
			}
			mobileJSON(w, 200, map[string]any{"simulation": false, "obs": mode, "status": status})
		case "/operacao/preparar", "/operacao/confirmar":
			s.mobileCommand(w, r, key)
		case "/operacao/palpites":
			s.mobileGuesses(w, r, key)
		default:
			mobileJSON(w, 404, map[string]string{"error": "Rota indisponível"})
		}
	})
}

func mobileActions(hold bool) []string {
	if hold {
		return []string{"desativar_emergencia"}
	}
	return []string{"ativar_emergencia", "tela_aguardando", "tela_resultados", "tela_programacao"}
}

func (s *Studio) mobilePair(w http.ResponseWriter, r *http.Request, peer string) {
	var input struct {
		Pairing string `json:"pairing"`
		Name    string `json:"name,omitempty"`
	}
	if !mobileRead(w, r, &input, 2048) {
		return
	}
	m := &s.mobile
	m.Lock()
	defer m.Unlock()
	now := time.Now()
	for key, attempt := range m.attempts {
		if now.After(attempt.Until) {
			delete(m.attempts, key)
		}
	}
	a, known := m.attempts[peer]
	if !known && len(m.attempts) >= 100 {
		mobileJSON(w, 429, map[string]string{"error": "Aguarde para tentar novamente"})
		return
	}
	if now.After(a.Until) {
		a = mobileAttempt{Until: now.Add(5 * time.Minute)}
	}
	a.Count++
	m.attempts[peer] = a
	if a.Count > 6 {
		mobileJSON(w, 429, map[string]string{"error": "Aguarde para tentar novamente"})
		return
	}
	if m.code == "" || !now.Before(m.until) || subtle.ConstantTimeCompare([]byte(input.Pairing), []byte(m.code)) != 1 {
		mobileJSON(w, 401, map[string]string{"error": "Código inválido ou expirado"})
		return
	}
	if len(m.devices) >= 8 {
		mobileJSON(w, 409, map[string]string{"error": "Revogue um aparelho no PC antes de adicionar outro"})
		return
	}
	name := strings.TrimSpace(input.Name)
	if name == "" {
		name = "Android"
	}
	if len(name) > 60 {
		name = "Android"
	}
	token, id := mobileSecret(32), mobileSecret(12)
	key := mobileDigest(token)
	m.devices[key] = mobileDevice{ID: id, Name: name, At: now.UnixMilli()}
	if err := mobileWrite(filepath.Join(s.dir, "mobile-pareamentos.json"), m.devices); err != nil {
		delete(m.devices, key)
		mobileJSON(w, 500, map[string]string{"error": "Não foi possível salvar o pareamento"})
		return
	}
	m.code, m.until = "", time.Time{}
	delete(m.attempts, peer)
	mobileJSON(w, 200, map[string]any{"simulation": false, "product": "Kyara Studio 3", "token": token, "device": id})
}

func (s *Studio) mobileCommand(w http.ResponseWriter, r *http.Request, token string) {
	var input struct {
		Action       string `json:"action"`
		Confirmation string `json:"confirmation,omitempty"`
	}
	if !mobileRead(w, r, &input, 2048) {
		return
	}
	m := &s.mobile
	m.Lock()
	now := time.Now()
	if _, valid := m.devices[token]; !valid {
		m.Unlock()
		mobileJSON(w, 401, map[string]string{"error": "Pareamento revogado"})
		return
	}
	for key, ticket := range m.tickets {
		if !now.Before(ticket.Until) {
			delete(m.tickets, key)
		}
	}
	if r.URL.Path == "/operacao/preparar" {
		s.Lock()
		hold := s.Visual.Paused
		s.Unlock()
		valid := false
		for _, action := range mobileActions(hold) {
			valid = valid || action == input.Action
		}
		if !valid || len(m.tickets) >= 64 {
			m.Unlock()
			mobileJSON(w, 409, map[string]string{"error": "Ação indisponível"})
			return
		}
		code := mobileSecret(24)
		m.tickets[code] = mobileTicket{Token: token, Action: input.Action, Until: now.Add(30 * time.Second)}
		m.Unlock()
		mobileJSON(w, 200, map[string]any{"confirmation": code, "expires_in": 30})
		return
	}
	ticket, exists := m.tickets[input.Confirmation]
	if exists && ticket.Token == token {
		delete(m.tickets, input.Confirmation)
	}
	if !exists || !now.Before(ticket.Until) || ticket.Token != token || ticket.Action != input.Action {
		m.Unlock()
		mobileJSON(w, 409, map[string]string{"error": "Confirmação inválida ou expirada"})
		return
	}
	defer m.Unlock()
	s.Lock()
	previous := s.Visual
	previousMode, previousAuto := s.mode, s.autoAt
	var err error
	switch input.Action {
	case "ativar_emergencia":
		s.Visual.Paused = true
	case "desativar_emergencia":
		s.Visual.Paused = false
	case "tela_aguardando":
		if s.Visual.Paused {
			err = errors.New("Exibição pausada")
		} else {
			s.setScene("espera", now)
		}
	case "tela_resultados":
		if s.Visual.Paused {
			err = errors.New("Exibição pausada")
		} else {
			s.setScene("resultados", now)
		}
	case "tela_programacao":
		if s.Visual.Paused {
			err = errors.New("Exibição pausada")
		} else {
			s.setScene("auto", now)
		}
	default:
		err = errors.New("Ação indisponível")
	}
	if err == nil {
		err = s.save()
	}
	if err != nil {
		s.Visual = previous
		s.mode, s.autoAt = previousMode, previousAuto
	}
	s.Unlock()
	if err != nil {
		mobileJSON(w, 409, map[string]string{"error": "Operação não aplicada"})
		return
	}
	mobileJSON(w, 200, map[string]string{"status": "verificado"})
}

func (s *Studio) mobileGuesses(w http.ResponseWriter, r *http.Request, token string) {
	var input struct{ Text, Revision, Date string }
	if !mobileRead(w, r, &input, 310000) {
		return
	}
	s.mobile.Lock()
	defer s.mobile.Unlock()
	if _, allowed := s.mobile.devices[token]; !allowed {
		mobileJSON(w, 401, map[string]string{"error": "Pareamento revogado"})
		return
	}
	s.Lock()
	err := s.saveGuessSheet(input.Date, input.Text, input.Revision, time.Now().In(zone))
	if err != nil {
		s.Unlock()
		mobileJSON(w, 409, map[string]string{"error": err.Error()})
		return
	}
	state := s.mobileState(time.Now())
	s.Unlock()
	mobileJSON(w, 200, map[string]any{"studio": state})
}

type mobileResult struct {
	Name, Time, Day, Number, Origin string
	Prize, Group                    int
}

func mobilePrize(r Result) mobileResult {
	return mobileResult{r.Name, r.Time, r.Day, r.Number, r.Origin, r.Prize, r.Group}
}

func (s *Studio) mobileState(now time.Time) map[string]any {
	z := s.state(now)
	// O celular destaca o prêmio, mesmo quando vários palpites acertaram.
	winners := make(map[string]bool)
	for _, hit := range z.Hits {
		if hit.Bingo && hit.Result.Prize == 1 {
			winners[hit.Result.key()] = true
		}
	}
	rows := make([]mobileResult, 0, len(z.Results))
	hits := []mobileResult{}
	for _, r := range z.Results {
		rows = append(rows, mobilePrize(r))
		if r.Prize != 1 || !winners[r.key()] {
			continue
		}
		// Na espera vale o resumo do dia. Em apuração, só as rodadas em tela.
		if z.Focus == nil || r.key() == z.Focus.key() || z.Pair != nil && r.key() == z.Pair.key() {
			hits = append(hits, mobilePrize(r))
		}
	}
	clean := func(slot *Slot) *Slot {
		if slot == nil {
			return nil
		}
		value := *slot
		value.Video = ""
		return &value
	}
	agenda := slices.Clone(z.Schedule)
	for i := range agenda {
		agenda[i].Video = ""
	}
	return map[string]any{"Day": z.Day, "Clock": z.Clock, "Now": z.Now, "Scene": z.Scene, "Stage": z.Stage, "Mode": z.Mode,
		"Focus": clean(z.Focus), "Pair": clean(z.Pair), "Next": clean(z.Next), "Schedule": agenda, "Results": rows, "Bingo": hits,
		"Status": map[string]string{"obs": z.Status["obs"], "ocr": z.Status["ocr"], "youtube": z.Status["youtube"], "engine": z.Status["engine"]},
		"Picks":  map[string]any{"Text": z.Picks.Text, "Revision": z.Picks.Revision, "Ignored": z.Picks.Ignored},
		"Paused": s.Visual.Paused, "HidePrizes": s.Visual.HidePrizes}
}
