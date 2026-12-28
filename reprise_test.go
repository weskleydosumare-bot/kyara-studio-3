package main

import (
	"bytes"
	"crypto/rand"
	"encoding/json"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"sync"
	"testing"
	"time"
)

type replayPublication struct {
	Result
	HTTP int
}

// Testa a mesma central HTTP em um perfil descartável e com a data da gravação.
func TestRepriseComToxiproxy(t *testing.T) {
	if os.Getenv("KYARA_REPLAY_OBS_ZIP") == "" {
		t.Skip("o ensaio completo requer o ZIP oficial do OBS Portátil")
	}
	manifest, err := filepath.Abs("checks/fixtures/reprise/federal-look-20261223.json")
	if err != nil {
		t.Fatal(err)
	}
	fixture, err := os.ReadFile(manifest)
	if err != nil {
		t.Fatal(err)
	}
	var recording struct {
		Day, Clock, Channel string
	}
	if err := json.Unmarshal(fixture, &recording); err != nil {
		t.Fatal(err)
	}
	clock, err := time.ParseInLocation("2006-01-02 15:04:05", recording.Day+" "+recording.Clock, zone)
	if err != nil {
		t.Fatal(err)
	}
	port, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	profile := t.TempDir()
	if err := os.Mkdir(filepath.Join(profile, "motor"), 0700); err != nil {
		port.Close()
		t.Fatal(err)
	}
	studio := &Studio{
		Data: defaults(), dir: profile, mode: "auto", manual: true,
		password: rand.Text(), token: rand.Text(), bootID: rand.Text(), captureID: rand.Text(),
		status: map[string]string{},
	}
	studio.Settings.Channel = recording.Channel
	studio.Settings.Port = port.Addr().(*net.TCPAddr).Port
	studio.Settings.Voice = false
	studio.Settings.Startup = false
	studio.Settings.Alert = false
	port.Close()

	var lock sync.Mutex
	publications := []replayPublication{}
	started := time.Now()
	replayClock := func() time.Time { return clock.Add(time.Since(started)) }
	mux := http.NewServeMux()
	mux.HandleFunc("GET /api/state", func(w http.ResponseWriter, r *http.Request) {
		studio.handleWithClock(w, r, replayClock)
	})
	mux.HandleFunc("POST /api/worker", func(w http.ResponseWriter, r *http.Request) {
		body, err := io.ReadAll(http.MaxBytesReader(w, r.Body, 131072))
		if err != nil {
			http.Error(w, "Corpo inválido", 400)
			return
		}
		r.Body = io.NopCloser(bytes.NewReader(body))
		var action Action
		if json.Unmarshal(body, &action) != nil || action.Result.Prize == 0 {
			studio.handleWithClock(w, r, replayClock)
			return
		}
		rec := httptest.NewRecorder()
		studio.handleWithClock(rec, r, replayClock)
		lock.Lock()
		publications = append(publications, replayPublication{action.Result, rec.Code})
		lock.Unlock()
		w.Header().Set("Content-Type", rec.Header().Get("Content-Type"))
		w.WriteHeader(rec.Code)
		w.Write(rec.Body.Bytes())
	})
	mux.HandleFunc("GET /__reprise/publicacoes", func(w http.ResponseWriter, r *http.Request) {
		lock.Lock()
		defer lock.Unlock()
		json.NewEncoder(w).Encode(publications)
	})
	mux.Handle("/", studio.routes())
	server := httptest.NewUnstartedServer(mux)
	studio.address = server.Listener.Addr().String()
	server.Start()
	defer server.Close()

	python := os.Getenv("KYARA_REPLAY_PYTHON")
	if python == "" {
		python = "python"
	}
	cmd := exec.CommandContext(t.Context(), python, "checks/reprise_ocr.py", manifest)
	cmd.Env = append(os.Environ(), "KYARA_REPLAY_BACKEND="+server.URL,
		"KYARA_REPLAY_TOKEN="+studio.token, "KYARA_REPLAY_PROFILE="+profile)
	cmd.Stdout, cmd.Stderr = os.Stdout, os.Stderr
	if err := cmd.Run(); err != nil {
		t.Fatalf("o ensaio de recaptura falhou: %v", err)
	}
}
