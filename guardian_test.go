package main

import (
	"context"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

type releaseResponse struct {
	status int
	body   string
}

func (r releaseResponse) Do(request *http.Request) (*http.Response, error) {
	if request.URL.String() != updateAPI {
		panic("endpoint inesperado")
	}
	return &http.Response{StatusCode: r.status, Body: io.NopCloser(strings.NewReader(r.body))}, nil
}

func TestAtualizacaoOficial(t *testing.T) {
	for _, sample := range []struct {
		status      int
		body, state string
	}{
		{404, "", "sem-publicacao"},
		{200, `{"tag_name":"v3.0.0"}`, "em-dia"},
		{200, `{"tag_name":"v3.9.0"}`, "disponivel"},
		{200, `{"tag_name":"2.10.9"}`, "instalada-mais-recente"},
		{200, `{"tag_name":"v3.0.2","prerelease":true}`, ""},
		{200, `{"tag_name":"javascript:alert(1)"}`, ""},
		{429, "", ""},
	} {
		data, err := checkRelease(context.Background(), releaseResponse{sample.status, sample.body}, "3.0.0")
		if sample.state == "" {
			if err == nil {
				t.Fatal("consulta inválida aceita", sample)
			}
		} else if err != nil || data.State != sample.state || !strings.HasPrefix(data.Page, updateReleases) {
			t.Fatal(sample, data, err)
		}
	}
}

func TestGuardianDiario(t *testing.T) {
	now := time.Date(2026, 12, 26, 21, 30, 0, 0, zone)
	path := filepath.Join(t.TempDir(), "journal.json")
	j := guardianJournal{}
	j.load(path)
	report := guardianReport{At: now, Components: []guardianComponent{{"OBS Studio", "Em espera", "segredo fora do diário"}}}
	j.observe(path, report)
	j.observe(path, report)
	if len(j.events) != 1 {
		t.Fatal("estado repetido", j.events)
	}
	report.Components[0].State = "Ativo"
	j.observe(path, report)
	read := guardianJournal{}
	read.load(path)
	data, err := os.ReadFile(path)
	if err != nil || !read.writable || len(read.events) != 2 || read.previous["OBS Studio"] != "Ativo" ||
		strings.Contains(string(data), "segredo") {
		t.Fatal("diário", err, string(data))
	}
}

func TestGuardianFederal(t *testing.T) {
	now := time.Date(2026, 12, 26, 21, 31, 0, 0, zone)
	s := &Studio{Data: defaults(), dir: t.TempDir(), mode: "auto", status: map[string]string{"engine": "Pronto", "obs": "Conectado"}}
	slot := Slot{Name: "FEDERAL", Day: day(now), Time: "21:30", Source: "Canal"}
	for index, origin := range []string{"OCR", "OCR em 3 quadros", "Arquivo do canal", "Manual"} {
		s.record(Result{Slot: slot, Prize: index + 1, Origin: origin, Number: "0001"}, now, false)
	}
	report := s.guardianSnapshot(now)
	if report.Federal.Prizes != 4 || report.Federal.OCR != 2 || report.Federal.Archive != 1 || len(report.Channels) != 6 {
		t.Fatal(report)
	}
	if r := s.guardianSnapshot(now.AddDate(0, 0, 1)); r.Federal.Prizes != 0 {
		t.Fatal("resultado de ontem na Federal de hoje", r.Federal)
	}
}

func TestGuardianRotasLocais(t *testing.T) {
	s := &Studio{Data: defaults(), address: "127.0.0.1:18863", dir: t.TempDir()}
	h := s.routes()
	for _, path := range []string{"/api/guardian/ocr", "/api/atualizacao/pasta", "/api/atualizacao/instalar"} {
		r := httptest.NewRequest("POST", "http://"+s.address+path, nil)
		r.Header.Set("Origin", "https://origem-externa.example")
		w := httptest.NewRecorder()
		h.ServeHTTP(w, r)
		if w.Code != http.StatusForbidden {
			t.Fatal(path, w.Code)
		}
	}
	audit := s.inspectMotor()
	if audit.Equal != 0 || audit.Checked == 0 || len(audit.Missing) != audit.Checked {
		t.Fatal(audit)
	}
	if slot, ok := guardianSlot("LOOK", "2026-12-26", "21:20"); !ok || slot.Name != "LOOK 21" {
		t.Fatal(slot, ok)
	}
	if _, ok := guardianSlot("FEDERAL", "2026-02-30", "20:00"); ok {
		t.Fatal("data impossível aceita")
	}
	if _, ok := guardianSlot("../../motor", "2026-12-26", "21:20"); ok {
		t.Fatal("rodada inválida aceita")
	}
}
