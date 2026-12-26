package main

import (
	"context"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

type guardianAITransport func(*http.Request) (*http.Response, error)

func (f guardianAITransport) RoundTrip(r *http.Request) (*http.Response, error) { return f(r) }

func guardianAIEnvelope(content string) string {
	body, _ := json.Marshal(map[string]any{
		"done": true, "message": map[string]string{"role": "assistant", "content": content},
	})
	return string(body)
}

func TestGuardianAIDiagnosticoLocal(t *testing.T) {
	probe := `{"hypotheses":["Confira a disponibilidade do componente."],"evidenceRefs":["E1"],"recommendedRunbookIDs":[],"insufficientEvidence":false}`
	s := &Studio{
		Data:     defaults(),
		status:   map[string]string{"obs": "Conectado · GDI+ verificado", "ocrCheck": "NÚMEROS PRIVADOS"},
		password: "SENHA_PRIVADA_OBS",
		dir:      t.TempDir(),
	}
	evidence, valid := s.guardianAIEvidence("obs", time.Now().In(zone))
	if !valid || evidence.State != "Ativo" {
		t.Fatal(evidence, valid)
	}
	client := &http.Client{Transport: guardianAITransport(func(req *http.Request) (*http.Response, error) {
		if req.URL.Scheme != "http" || req.URL.Host != "127.0.0.1:11434" {
			t.Fatalf("endereço fora do Ollama local: %s", req.URL)
		}
		switch req.URL.Path {
		case "/api/tags":
			result := `{"models":[{"name":"modelo-local:1"},{"name":"modelo-local:1"},{"name":"servico:cloud"},{"name":"remoto:1","remote_model":"externo","remote_host":"https://example.com"}]}`
			return &http.Response{StatusCode: 200, Body: io.NopCloser(strings.NewReader(result))}, nil
		case "/api/chat":
			body, err := io.ReadAll(req.Body)
			if err != nil || !strings.Contains(string(body), "OBS Studio") || strings.Contains(string(body), "PRIVAD") {
				t.Fatalf("dados enviados: %s (%v)", body, err)
			}
			return &http.Response{StatusCode: 200, Body: io.NopCloser(strings.NewReader(guardianAIEnvelope(probe)))}, nil
		default:
			t.Fatalf("rota inesperada: %s", req.URL.Path)
			return nil, nil
		}
	})}
	models, err := guardianModels(context.Background(), client)
	if err != nil || len(models) != 1 || models[0] != "modelo-local:1" {
		t.Fatalf("modelos locais: %v, %v", models, err)
	}
	got, err := guardianAISuggest(context.Background(), client, models[0], evidence)
	if err != nil || len(got.Hypotheses) != 1 || got.InsufficientEvidence || len(got.EvidenceRefs) != 1 {
		t.Fatalf("resposta: %+v, %v", got, err)
	}
}

func TestGuardianAIRecusaRespostaInvalida(t *testing.T) {
	format := `{"hypotheses":["Hipótese"],"evidenceRefs":["E1"],"recommendedRunbookIDs":[],"insufficientEvidence":false}`
	for _, wrong := range []string{
		strings.Replace(format, `"E1"`, `"E9"`, 1),
		strings.Replace(format, `"recommendedRunbookIDs":[]`, `"recommendedRunbookIDs":["executar"]`, 1),
		strings.Replace(format, `"hypotheses"`, `"Hypotheses"`, 1),
		strings.Replace(format, `"insufficientEvidence":false`, `"insufficientEvidence":false,"insufficientEvidence":true`, 1),
		strings.Replace(format, `"Hipótese"`, `null`, 1),
		format + "{}",
	} {
		if _, err := guardianAIReply([]byte(guardianAIEnvelope(wrong)), 1); err == nil {
			t.Fatal("resposta ilegítima aceita")
		}
	}
	body := strings.Replace(guardianAIEnvelope(format), `"done":true`, `"done":true,"Done":true`, 1)
	if _, err := guardianAIReply([]byte(body), 1); err == nil {
		t.Fatal("envelope ambíguo aceito")
	}
	noRefs := strings.Replace(format, `["E1"]`, `[]`, 1)
	if result, err := guardianAIReply([]byte(guardianAIEnvelope(noRefs)), 1); err != nil || !result.InsufficientEvidence {
		t.Fatal("hipótese sem evidência tratada como comprovada", result, err)
	}
}

func TestGuardianAIRotaIsolada(t *testing.T) {
	s := &Studio{Data: defaults(), address: "127.0.0.1:18863", dir: t.TempDir()}
	req := httptest.NewRequest(http.MethodPost, "http://"+s.address+"/api/guardian/assessor", strings.NewReader("{}"))
	req.Header.Set("Origin", "https://origem-externa.example")
	response := httptest.NewRecorder()
	s.routes().ServeHTTP(response, req)
	if response.Code != http.StatusForbidden {
		t.Fatal("origem externa aceita", response.Code)
	}
	req = httptest.NewRequest(http.MethodPost, "http://"+s.address+"/api/guardian/assessor", strings.NewReader(`{"modelo":"modelo:cloud","componente":"obs"}`))
	req.Header.Set("Origin", "http://"+s.address)
	response = httptest.NewRecorder()
	s.routes().ServeHTTP(response, req)
	if response.Code != http.StatusBadRequest {
		t.Fatal("modelo remoto aceito", response.Code)
	}
}
