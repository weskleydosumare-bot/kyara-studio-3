package main

import (
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"net/url"
	"runtime"
	"strconv"
	"strings"
	"sync/atomic"
	"testing"
)

func TestGuardianFreeLLMUsesTheConfiguredRouter(t *testing.T) {
	const key = "freellmapi-teste-sem-provedor"
	var requests atomic.Int32
	router := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		requests.Add(1)
		if r.Header.Get("Authorization") != "Bearer "+key {
			t.Error("a chave unificada deve chegar ao roteador")
			w.WriteHeader(http.StatusUnauthorized)
			return
		}
		switch r.Method + " " + r.URL.RequestURI() {
		case "GET /v1/models?execution_status=ready":
			io.WriteString(w, `{"data":[{"id":"meta/llama-3"},{"id":"auto"},{"id":"fusion"},{"id":"meta/llama-3"}]}`)
		case "POST /v1/chat/completions":
			var body struct {
				Model    string              `json:"model"`
				Stream   bool                `json:"stream"`
				Messages []map[string]string `json:"messages"`
				Tools    json.RawMessage     `json:"tools"`
			}
			err := json.NewDecoder(r.Body).Decode(&body)
			if err != nil || body.Model != "auto" || body.Stream || len(body.Messages) != 2 || len(body.Tools) != 0 {
				t.Error("pedido de diagnóstico incorreto")
				w.WriteHeader(http.StatusBadRequest)
				return
			}
			observation := body.Messages[1]["content"]
			if !strings.Contains(observation, "OBS Studio") || strings.Contains(observation, "segredo-do-perfil") ||
				strings.Contains(observation, "detalhe-da-live") || strings.Contains(observation, key) {
				t.Error("somente a observação resumida deve ir ao roteador")
			}
			content := `{"hypotheses":["Confira o estado do OBS."],"evidenceRefs":["E1"],"recommendedRunbookIDs":[],"insufficientEvidence":false}`
			json.NewEncoder(w).Encode(map[string]any{"choices": []any{map[string]any{
				"finish_reason": "stop", "message": map[string]string{"role": "assistant", "content": content},
			}}})
		default:
			t.Error("rota fora do contrato OpenAI")
			w.WriteHeader(http.StatusNotFound)
		}
	}))
	defer router.Close()
	parsed, err := url.Parse(router.URL)
	if err != nil {
		t.Fatal(err)
	}
	port, err := strconv.Atoi(parsed.Port())
	if err != nil {
		t.Fatal(err)
	}
	dir := t.TempDir()
	s := &Studio{Data: defaults(), dir: dir, address: "127.0.0.1:18863",
		status: map[string]string{"obs": "Conectado · detalhe-da-live"}, password: "segredo-do-perfil"}
	call := func(method, path, origin, body string) *httptest.ResponseRecorder {
		t.Helper()
		req := httptest.NewRequest(method, "http://"+s.address+"/api/guardian/"+path, strings.NewReader(body))
		req.Header.Set("Origin", origin)
		req.Header.Set("Content-Type", "application/json")
		out := httptest.NewRecorder()
		s.routes().ServeHTTP(out, req)
		return out
	}
	origin := "http://" + s.address
	configuration, err := json.Marshal(map[string]any{"porta": port, "chave": key})
	if err != nil {
		t.Fatal(err)
	}
	if r := call("POST", "freellmapi", "https://origem-externa.example", string(configuration)); r.Code != 403 {
		t.Fatal("alteração de origem externa aceita")
	}
	if r := call("POST", "freellmapi", origin, string(configuration)); r.Code != 200 || strings.Contains(r.Body.String(), key) {
		t.Fatalf("configuração falhou ou devolveu a credencial: HTTP %d", r.Code)
	}
	if runtime.GOOS == "windows" {
		reopened := &Studio{dir: dir}
		reopened.loadGuardianFreeLLM()
		if reopened.freeLLMConfig() != (guardianFreeLLMConfig{Port: port, Key: key}) {
			t.Fatal("o perfil reaberto não recuperou a configuração protegida")
		}
	}

	list := call("GET", "modelos?provedor=freellmapi", "", "")
	var options struct {
		Available bool
		Models    []string
	}
	if list.Code != 200 || json.Unmarshal(list.Body.Bytes(), &options) != nil ||
		!options.Available || strings.Join(options.Models, ",") != "auto,meta/llama-3" {
		t.Fatal("catálogo pronto incorreto")
	}
	if r := call("POST", "assessor", origin, `{"provedor":"freellmapi","componente":"obs","modelo":"não-listado"}`); r.Code != 400 {
		t.Fatal("modelo com formato inválido aceito")
	}
	if r := call("POST", "assessor", origin, `{"provedor":"freellmapi","componente":"obs","modelo":"outro-modelo"}`); r.Code != 503 {
		t.Fatal("modelo não listado aceito")
	}
	validRequest := `{"provedor":"freellmapi","componente":"obs","modelo":"auto"}`
	result := call("POST", "assessor", origin, validRequest)
	if result.Code != 200 || !strings.Contains(result.Body.String(), "Confira o estado do OBS.") || requests.Load() != 4 {
		t.Fatalf("diagnóstico não consultou o roteador esperado: HTTP %d", result.Code)
	}
	if r := call("POST", "freellmapi", origin, `{"apagar":true}`); r.Code != 200 {
		t.Fatal("limpeza da chave falhou")
	}
	if r := call("POST", "assessor", origin, validRequest); r.Code != 503 || requests.Load() != 4 {
		t.Fatal("consulta continuou depois de remover a credencial")
	}
}

func TestGuardianFreeLLMRejectsToolsAndTruncatedSuggestions(t *testing.T) {
	const valid = `{"hypotheses":["Confira a conexão."],"evidenceRefs":["E1"],"recommendedRunbookIDs":[],"insufficientEvidence":false}`
	for _, fixture := range []struct {
		Reason, Content string
		Tools           []any
	}{
		{"length", valid, nil},
		{"stop", strings.Replace(valid, `"E1"`, `"E9"`, 1), nil},
		{"stop", valid, []any{map[string]string{"id": "qualquer"}}},
	} {
		body, err := json.Marshal(map[string]any{"choices": []any{map[string]any{
			"finish_reason": fixture.Reason, "message": map[string]any{"content": fixture.Content, "tool_calls": fixture.Tools},
		}}})
		if err != nil {
			t.Fatal(err)
		}
		if _, err := guardianFreeLLMReply(body, 1); err == nil {
			t.Fatal("resposta inválida foi apresentada como sugestão")
		}
	}
}
