package main

import (
	"bytes"
	"context"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"runtime"
	"slices"
	"strings"
	"testing"
	"time"
)

func gatewayTestEnvelope(content string) string {
	encoded, _ := json.Marshal(content)
	return `{"choices":[{"finish_reason":"stop","message":{"content":` + string(encoded) + `}}]}`
}

func TestGuardianFreeLLMAPIDiagnosticoLocal(t *testing.T) {
	settings := guardianGatewaySettings{Port: 31420, Key: "freellmapi-chavedeensaio"}
	const response = `{"hypotheses":["Verifique o componente."],"evidenceRefs":["E1"],"recommendedRunbookIDs":[],"insufficientEvidence":false}`
	s := &Studio{Data: defaults(), dir: t.TempDir(), password: "senha-privada",
		status: map[string]string{"obs": "Conectado · GDI+ verificado", "ocrCheck": "números-privados"}}
	evidence, ok := s.guardianAIEvidence("obs", time.Now().In(zone))
	if !ok {
		t.Fatal("Componente indisponível no ensaio.")
	}
	client := &http.Client{Transport: guardianAITransport(func(req *http.Request) (*http.Response, error) {
		if req.URL.Scheme != "http" || req.URL.Host != "127.0.0.1:31420" ||
			req.Header.Get("Authorization") != "Bearer "+settings.Key {
			t.Fatal("Rota ou autenticação diferente do gateway local.")
		}
		var body string
		switch req.URL.Path {
		case "/v1/models":
			if req.Method != http.MethodGet || req.URL.Query().Get("execution_status") != "ready" {
				t.Fatal("A listagem não pediu apenas o catálogo disponível.")
			}
			body = `{"data":[{"id":"auto","execution_status":"ready"},{"id":"alias-cloud"},{"id":"groq/modelo","execution_status":"ready"},{"id":"groq/modelo","execution_status":"ready"},{"id":"esgotado","execution_status":"exhausted"}]}`
		case "/v1/chat/completions":
			raw, err := io.ReadAll(req.Body)
			if err != nil || req.Method != http.MethodPost || !bytes.Contains(raw, []byte("OBS Studio")) ||
				bytes.Contains(raw, []byte("privad")) || bytes.Contains(raw, []byte(settings.Key)) {
				t.Fatal("A solicitação de diagnóstico diverge da observação permitida.")
			}
			body = gatewayTestEnvelope(response)
		default:
			t.Fatalf("Rota inesperada: %s", req.URL.Path)
		}
		return &http.Response{StatusCode: http.StatusOK, Body: io.NopCloser(strings.NewReader(body))}, nil
	})}
	models, err := guardianGatewayModels(context.Background(), client, settings)
	if err != nil || !slices.Equal(models, []string{"groq/modelo"}) {
		t.Fatal(models, err)
	}
	result, err := guardianGatewaySuggest(context.Background(), client, settings, models[0], evidence)
	if err != nil || result.InsufficientEvidence || !slices.Equal(result.EvidenceRefs, []string{"E1"}) {
		t.Fatal(result, err)
	}
}

func TestGuardianFreeLLMAPIRecusaAcaoETruncamento(t *testing.T) {
	bad := gatewayTestEnvelope(`{"hypotheses":[],"evidenceRefs":["E1"],"recommendedRunbookIDs":["executar"],"insufficientEvidence":false}`)
	if _, err := guardianGatewayReply([]byte(bad), 1); err == nil {
		t.Fatal("O assessor aceitou uma ação.")
	}
	good := gatewayTestEnvelope(`{"hypotheses":["Hipótese"],"evidenceRefs":["E1"],"recommendedRunbookIDs":[],"insufficientEvidence":false}`)
	for _, result := range []string{
		strings.Replace(good, `"stop"`, `"length"`, 1),
		strings.Replace(good, `"message":{"content"`, `"message":{"tool_calls":[{"type":"function"}],"content"`, 1),
	} {
		if _, err := guardianGatewayReply([]byte(result), 1); err == nil {
			t.Fatal("O assessor aceitou uma resposta interrompida ou com chamadas de ferramenta.")
		}
	}
}

func TestGuardianFreeLLMAPICredencialDoPerfil(t *testing.T) {
	s := &Studio{Data: defaults(), address: "127.0.0.1:18863", dir: t.TempDir()}
	const path = "/api/guardian/freellmapi"
	const key = "freellmapi-chavedeensaio"
	const input = `{"porta":31415,"chave":"` + key + `"}`
	call := func(method, origin, body string) *httptest.ResponseRecorder {
		req := httptest.NewRequest(method, "http://"+s.address+path, strings.NewReader(body))
		req.Header.Set("Origin", origin)
		req.Header.Set("Content-Type", "application/json")
		reply := httptest.NewRecorder()
		s.routes().ServeHTTP(reply, req)
		return reply
	}
	if r := call(http.MethodPut, "https://externo.example", input); r.Code != http.StatusForbidden {
		t.Fatal("Origem externa aceita.")
	}
	if runtime.GOOS != "windows" {
		return
	}
	local := "http://" + s.address
	// Guardar novamente cobre a troca de chave no mesmo perfil.
	for i := 0; i < 2; i++ {
		if r := call(http.MethodPut, local, input); r.Code != http.StatusNoContent {
			t.Fatal(r.Code, r.Body.String())
		}
	}
	data, err := os.ReadFile(s.guardianGatewayPath())
	if err != nil || bytes.Contains(data, []byte(key)) {
		t.Fatal("Chave sem proteção no perfil.")
	}
	if r := call(http.MethodGet, local, ""); r.Code != http.StatusOK || strings.Contains(r.Body.String(), key) ||
		!strings.Contains(r.Body.String(), `"configurado":true`) {
		t.Fatal("Estado da configuração expôs a chave ou divergiu do perfil.")
	}
	got, err := s.loadGuardianGateway()
	if err != nil || got.Key != key {
		t.Fatal("Chave protegida não recuperada.")
	}
	if r := call(http.MethodDelete, local, ""); r.Code != http.StatusNoContent {
		t.Fatal("Credencial não removida.", r.Code)
	}
}
