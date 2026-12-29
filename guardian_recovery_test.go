package main

import (
	"encoding/json"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"
)

func recoveryFixture(t *testing.T) (*Studio, time.Time) {
	t.Helper()
	now := time.Date(2026, 12, 28, 12, 0, 0, 0, zone)
	s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863", token: "token-local",
		status: map[string]string{"engine": "Pronto", "youtube": "Aguardando live da rodada", "obs": "Conectado"},
		retry:  make(chan struct{}, 1), workerGeneration: 1, workerReady: now.Add(-10 * time.Minute).UnixMilli(),
		pulse: now.UnixMilli(), readerPulse: now.UnixMilli(), obsPulse: now.UnixMilli()}
	return s, now
}

func TestRecoveryDetectaRotinaSemConfundirEspera(t *testing.T) {
	for _, kind := range []string{"saudavel", "sem-live", "motor", "leitor", "obs", "pausado", "manual", "atualizando", "modelos", "supervisor", "graca", "desativado"} {
		t.Run(kind, func(t *testing.T) {
			s, now := recoveryFixture(t)
			s.readerPulse = now.Add(-4 * time.Minute).UnixMilli()
			expected := ""
			switch kind {
			case "saudavel", "sem-live":
				s.readerPulse = now.UnixMilli()
				s.checked = now.Add(-time.Hour).UnixMilli()
			case "motor":
				s.pulse = now.Add(-4 * time.Minute).UnixMilli()
				expected = "motor-sem-resposta"
			case "leitor":
				expected = "leitor-sem-progresso"
			case "obs":
				s.readerPulse = now.UnixMilli()
				s.obsPulse = now.Add(-4 * time.Minute).UnixMilli()
				expected = "controle-obs-sem-progresso"
			case "pausado":
				s.Settings.Running = false
			case "manual":
				s.manual = true
			case "atualizando":
				s.updating = true
			case "modelos":
				s.status["engine"] = "Carregando leitor"
			case "supervisor":
				s.status["engine"] = "Reconectando leitor"
			case "graca":
				s.workerReady = now.Add(-time.Minute).UnixMilli()
			case "desativado":
				s.Guardian.Automatic = false
			}
			s.recoverTick(now)
			if expected == "" {
				if len(s.retry) != 0 || len(s.recovery.events) != 0 {
					t.Fatal("reinício indevido", s.recovery.events)
				}
			} else if len(s.retry) != 1 || len(s.recovery.events) != 1 || s.recovery.events[0].Cause != expected {
				t.Fatal("rotina não recuperada", s.recovery.events)
			}
		})
	}
}

func TestRecoveryConfereOutroProcessoEProgressoDeAmbasRotinas(t *testing.T) {
	s, now := recoveryFixture(t)
	s.readerPulse = 0
	s.recoverTick(now)
	<-s.retry
	// Atividade de portais e de um único componente não confirma o retorno.
	s.pulse = now.Add(time.Second).UnixMilli()
	s.recoverTick(now.Add(time.Second))
	if s.recovery.events[0].State != "Verificando" {
		t.Fatal("portal confirmou recuperação")
	}
	s.workerGeneration++
	s.workerReady = now.Add(2 * time.Second).UnixMilli()
	s.pulse, s.readerPulse = now.Add(3*time.Second).UnixMilli(), now.Add(3*time.Second).UnixMilli()
	s.recoverTick(now.Add(3 * time.Second))
	if s.recovery.events[0].State != "Verificando" {
		t.Fatal("controle OBS ausente confirmou recuperação")
	}
	s.obsPulse = now.Add(4 * time.Second).UnixMilli()
	s.recoverTick(now.Add(4 * time.Second))
	if s.recovery.events[0].State != "Rotinas voltaram a responder" || s.recovery.events[0].Finished == nil {
		t.Fatal(s.recovery.events)
	}
	if len(s.Results) != 0 {
		t.Fatal("recuperação publicou resultados")
	}
}

func TestRecoveryMantemVideoEConfereQuadroNovo(t *testing.T) {
	s, now := recoveryFixture(t)
	s.captureID, s.previewID = "captura", "previa-perdida"
	original := liveCapture{Video: "AB_cd-12345", Reader: channels[0], Day: day(now)}
	s.liveCapture = original
	s.readerPulse = now.Add(-4 * time.Minute).UnixMilli()
	s.obsStatusAt = now.UnixMilli()
	s.recoverTick(now)
	if len(s.retry) != 1 {
		t.Fatal("Recuperação não solicitada.")
	}
	<-s.retry
	s.workerGeneration++
	s.workerReady = now.Add(time.Second).UnixMilli()
	after := now.Add(2 * time.Second)
	s.pulse, s.readerPulse, s.obsPulse, s.obsStatusAt = after.UnixMilli(), after.UnixMilli(), after.UnixMilli(), after.UnixMilli()
	s.previewID = "previa-nova"
	if err := os.Mkdir(filepath.Join(s.dir, "motor"), 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(s.previewPath(), []byte("JPEG de ensaio"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := os.Chtimes(s.previewPath(), after, after); err != nil {
		t.Fatal(err)
	}
	s.liveCapture.Video = "ZX_cd-12345"
	s.recoverTick(after)
	if got := s.recovery.events[0].State; got != "Verificando" {
		t.Fatal("Outro vídeo confirmou a retomada.", got)
	}
	s.liveCapture = original
	s.recoverTick(after)
	event := s.recovery.events[0]
	if event.State != "Rotinas voltaram a responder" || len(event.Evidence) != 3 {
		t.Fatal(event)
	}
}

func TestRecoveryLimitaTentativasMesmoAposReabrirCentral(t *testing.T) {
	s, now := recoveryFixture(t)
	s.readerPulse = 0
	for i := range 3 {
		at := now.Add(time.Duration(i) * guardianCooldown)
		s.recoverTick(at)
		if len(s.retry) != 1 {
			t.Fatal("tentativa esperada", i, s.recovery.events)
		}
		<-s.retry
		s.recoverTick(at.Add(guardianVerify))
		if s.recovery.events[i].State != "Retorno não confirmado no prazo" {
			t.Fatal(s.recovery.events)
		}
		s.recoverTick(at.Add(guardianCooldown - time.Second))
		if len(s.retry) != 0 {
			t.Fatal("intervalo ignorado")
		}
	}
	s.recoverTick(now.Add(40 * time.Minute))
	if len(s.retry) != 0 {
		t.Fatal("mais de três tentativas por hora")
	}
	s.recovery.events = nil
	s.recovery.load(filepath.Join(s.dir, "guardian-recuperacoes.json"), now.Add(41*time.Minute))
	s.recoverTick(now.Add(41 * time.Minute))
	if len(s.retry) != 0 || len(s.recovery.events) != 3 {
		t.Fatal("limite perdido ao reabrir")
	}
	s.recoverTick(now.Add(time.Hour + time.Second))
	if len(s.retry) != 1 {
		t.Fatal("não voltou após o intervalo")
	}
}

func TestRecoveryNaoRepeteReinicioConcorrente(t *testing.T) {
	s, now := recoveryFixture(t)
	s.readerPulse = 0
	var group sync.WaitGroup
	for range 20 {
		group.Go(func() { s.recoverTick(now) })
	}
	group.Wait()
	if len(s.retry) != 1 || len(s.recovery.events) != 1 {
		t.Fatal(s.recovery.events)
	}
	s.Settings.Running = false
	s.recoverTick(now.Add(time.Second))
	if s.recovery.events[0].State != "Acompanhamento interrompido pelas configurações" {
		t.Fatal(s.recovery.events)
	}
}

func TestRecoverySemHistoricoGravavelNaoReinicia(t *testing.T) {
	s, now := recoveryFixture(t)
	s.readerPulse = 0
	s.dir = filepath.Join(s.dir, "inexistente")
	s.recoverTick(now)
	if len(s.retry) != 0 || s.recovery.storageError == "" {
		t.Fatal("ação sem registro")
	}
	for _, sample := range []string{"inválido", `[{"At":"2099-01-01T00:00:00Z","Cause":"leitor-sem-progresso"}]`, strings.Repeat(" ", 65537)} {
		path := filepath.Join(t.TempDir(), "journal.json")
		os.WriteFile(path, []byte(sample), 0600)
		g := guardianRecovery{}
		g.load(path, now)
		if g.storageError == "" {
			t.Fatal("histórico inválido aceito")
		}
	}
}

func TestRecoveryAPIOrigemConfigEAcaoFixa(t *testing.T) {
	s, now := recoveryFixture(t)
	h := s.routes()
	for _, path := range []string{"/api/guardian/automacao", "/api/guardian/recuperar"} {
		r := httptest.NewRequest("POST", "http://"+s.address+path, strings.NewReader(`{}`))
		r.Header.Set("Origin", "https://site.example")
		r.Header.Set("Content-Type", "application/json")
		w := httptest.NewRecorder()
		h.ServeHTTP(w, r)
		if w.Code != 403 {
			t.Fatal("origem externa", w.Code)
		}
	}
	for _, sample := range []struct {
		path, body string
		code       int
	}{
		{"automacao", `{"Automatic":false}`, 200},
		{"automacao", `{}`, 400},
		{"automacao", `{"Automatic":true} {}`, 400},
		{"recuperar", `{"command":"powershell"}`, 400},
		{"recuperar", `{"action":"change-results"}`, 400},
		{"recuperar", `{}`, 200},
	} {
		r := httptest.NewRequest("POST", "http://"+s.address+"/api/guardian/"+sample.path, strings.NewReader(sample.body))
		r.Header.Set("Origin", "http://"+s.address)
		r.Header.Set("Content-Type", "application/json")
		w := httptest.NewRecorder()
		h.ServeHTTP(w, r)
		if w.Code != sample.code {
			t.Fatal(sample, w.Code, w.Body.String())
		}
	}
	loaded := &Studio{dir: s.dir}
	if err := loaded.load(); err != nil || loaded.Guardian.Automatic {
		t.Fatal("preferência perdida", err)
	}
	data, _ := json.Marshal(s.recoveryReport(now))
	if strings.Contains(string(data), s.token) || strings.Contains(string(data), "password") || len(s.retry) != 0 {
		t.Fatal("relatório ou ação inválida", string(data))
	}
}

func TestRecoveryTelemetriaExigeTokenECanalAtual(t *testing.T) {
	s, _ := recoveryFixture(t)
	s.captureID = "captura-atual"
	s.readerPulse = 0
	for _, sample := range []struct {
		token, capture string
		code           int
	}{
		{"errado", "captura-atual", 403}, {s.token, "antiga", 409}, {s.token, "captura-atual", 200},
	} {
		body, _ := json.Marshal(Action{Key: "readerPulse", CaptureID: sample.capture})
		r := httptest.NewRequest("POST", "http://"+s.address+"/api/worker", strings.NewReader(string(body)))
		r.Header.Set("Content-Type", "application/json")
		r.Header.Set("X-Kyara", sample.token)
		w := httptest.NewRecorder()
		s.handle(w, r)
		if w.Code != sample.code {
			t.Fatal(sample, w.Code)
		}
		if sample.code != 200 && s.readerPulse != 0 {
			t.Fatal("telemetria antiga aceita")
		}
	}
	if s.readerPulse == 0 || s.status["readerPulse"] != "" {
		t.Fatal("telemetria não registrada corretamente")
	}
}
