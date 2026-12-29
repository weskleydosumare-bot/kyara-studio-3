package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"strconv"
	"strings"
	"time"
)

const guardianGatewayPort = 31415

var guardianFreeAI = guardianAIClient()
var guardianGatewayID = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_.:/@-]{0,199}$`)
var guardianGatewayKey = regexp.MustCompile(`^[!-~]{16,512}$`)

type guardianGatewaySettings struct {
	Port int    `json:"porta"`
	Key  string `json:"chave"`
}

func (g guardianGatewaySettings) valid() bool {
	return g.Port > 0 && g.Port <= 65535 && guardianGatewayKey.MatchString(g.Key)
}

func guardianGatewayModelID(id string) bool {
	return guardianGatewayID.MatchString(id) && id != "auto" && id != "fusion" && !strings.HasPrefix(id, "auto:")
}

func (s *Studio) guardianGatewayPath() string {
	return filepath.Join(s.dir, "guardian-freellmapi.dpapi")
}

func (s *Studio) loadGuardianGateway() (guardianGatewaySettings, error) {
	var settings guardianGatewaySettings
	file, err := os.Open(s.guardianGatewayPath())
	if err != nil {
		return settings, err
	}
	defer file.Close()
	sealed, err := readLimited(file, 4096)
	if err != nil {
		return settings, err
	}
	raw, err := protect(sealed, false)
	if err != nil || json.Unmarshal(raw, &settings) != nil || !settings.valid() {
		return guardianGatewaySettings{}, errors.New("configuração protegida indisponível")
	}
	return settings, nil
}

func (s *Studio) saveGuardianGateway(settings guardianGatewaySettings) error {
	body, err := json.Marshal(settings)
	if err != nil {
		return err
	}
	sealed, err := protect(body, true)
	if err != nil {
		return err
	}
	file, err := os.CreateTemp(s.dir, ".guardian-freellmapi-*.tmp")
	if err != nil {
		return err
	}
	defer os.Remove(file.Name())
	_, err = file.Write(sealed)
	if err = errors.Join(err, file.Close()); err != nil {
		return err
	}
	return os.Rename(file.Name(), s.guardianGatewayPath())
}

func (s *Studio) guardianGatewayConfig(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Cache-Control", "no-store")
	if r.Method == http.MethodGet {
		if r.Header.Get("Origin") != "" && !s.guardianOrigin(w, r) {
			return
		}
		settings, err := s.loadGuardianGateway()
		if err != nil && !errors.Is(err, os.ErrNotExist) {
			http.Error(w, "A configuração protegida está indisponível. Configure a chave novamente.", http.StatusServiceUnavailable)
			return
		}
		port := guardianGatewayPort
		if err == nil {
			port = settings.Port
		}
		w.Header().Set("Content-Type", "application/json")
		json.NewEncoder(w).Encode(map[string]any{"porta": port, "configurado": err == nil})
		return
	}
	if !s.guardianOrigin(w, r) {
		return
	}
	switch r.Method {
	case http.MethodPut:
		var settings guardianGatewaySettings
		if !s.recoveryRequest(w, r, &settings) {
			return
		}
		settings.Key = strings.TrimSpace(settings.Key)
		if !settings.valid() {
			http.Error(w, "Informe a porta local e a chave unificada do FreeLLMAPI.", http.StatusBadRequest)
			return
		}
		if err := s.saveGuardianGateway(settings); err != nil {
			http.Error(w, "Não foi possível guardar a chave no perfil protegido do Windows.", http.StatusServiceUnavailable)
			return
		}
	case http.MethodDelete:
		if err := os.Remove(s.guardianGatewayPath()); err != nil && !errors.Is(err, os.ErrNotExist) {
			http.Error(w, "Não foi possível remover a chave do perfil.", http.StatusServiceUnavailable)
			return
		}
	default:
		w.Header().Set("Allow", "GET, PUT, DELETE")
		http.Error(w, "Método indisponível.", http.StatusMethodNotAllowed)
		return
	}
	w.WriteHeader(http.StatusNoContent)
}

type guardianGatewayStatus int

func (s guardianGatewayStatus) Error() string { return "FreeLLMAPI HTTP " + strconv.Itoa(int(s)) }

func guardianGatewayMessage(err error) string {
	var status guardianGatewayStatus
	switch {
	case errors.Is(err, os.ErrNotExist):
		return "Configure a chave unificada do FreeLLMAPI no Guardian."
	case errors.As(err, &status) && (status == 401 || status == 403):
		return "O FreeLLMAPI recusou a chave. Confira a chave unificada."
	case status == 429:
		return "A cota do modelo está temporariamente esgotada."
	default:
		return "FreeLLMAPI indisponível. Confira o aplicativo e a porta local."
	}
}

func queryGuardianGateway(ctx context.Context, client *http.Client, settings guardianGatewaySettings, method, route string, body []byte, limit int64) ([]byte, error) {
	address := fmt.Sprintf("http://127.0.0.1:%d/v1%s", settings.Port, route)
	request, err := http.NewRequestWithContext(ctx, method, address, bytes.NewReader(body))
	if err != nil {
		return nil, err
	}
	request.Header.Set("Authorization", "Bearer "+settings.Key)
	if method == http.MethodPost {
		request.Header.Set("Content-Type", "application/json")
	}
	response, err := client.Do(request)
	if err != nil {
		return nil, err
	}
	defer response.Body.Close()
	if response.StatusCode != http.StatusOK {
		return nil, guardianGatewayStatus(response.StatusCode)
	}
	return readLimited(response.Body, limit)
}

func guardianGatewayModels(ctx context.Context, client *http.Client, settings guardianGatewaySettings) ([]string, error) {
	ctx, cancel := context.WithTimeout(ctx, 4*time.Second)
	defer cancel()
	data, err := queryGuardianGateway(ctx, client, settings, http.MethodGet, "/models?execution_status=ready", nil, 2<<20)
	if err != nil {
		return nil, err
	}
	var body struct {
		Data []struct {
			ID     string `json:"id"`
			Status string `json:"execution_status"`
		} `json:"data"`
	}
	if err := json.Unmarshal(data, &body); err != nil {
		return nil, err
	}
	models := []string{}
	for _, item := range body.Data {
		if item.Status == "ready" && guardianGatewayModelID(item.ID) {
			models = append(models, item.ID)
		}
	}
	slices.Sort(models)
	return slices.Compact(models), nil
}

func guardianGatewayReply(data []byte, evidenceCount int) (guardianAISuggestion, error) {
	var empty guardianAISuggestion
	invalid := errors.New("resposta do FreeLLMAPI incompleta")
	envelope, err := guardianAIObject(data, "choices", "error")
	if err != nil || (envelope["error"] != nil && !bytes.Equal(bytes.TrimSpace(envelope["error"]), []byte("null"))) {
		return empty, invalid
	}
	var choices []json.RawMessage
	if json.Unmarshal(envelope["choices"], &choices) != nil || len(choices) != 1 {
		return empty, invalid
	}
	choice, err := guardianAIObject(choices[0], "message", "finish_reason")
	var finish string
	if err != nil || json.Unmarshal(choice["finish_reason"], &finish) != nil || finish != "stop" {
		return empty, invalid
	}
	message, err := guardianAIObject(choice["message"], "content", "tool_calls", "function_call")
	if err != nil || (message["function_call"] != nil && !bytes.Equal(bytes.TrimSpace(message["function_call"]), []byte("null"))) {
		return empty, invalid
	}
	var tools []json.RawMessage
	var content string
	if (message["tool_calls"] != nil && (json.Unmarshal(message["tool_calls"], &tools) != nil || len(tools) != 0)) ||
		json.Unmarshal(message["content"], &content) != nil {
		return empty, invalid
	}
	return guardianAISuggestionFromContent(content, evidenceCount)
}

func guardianGatewaySuggest(ctx context.Context, client *http.Client, settings guardianGatewaySettings, model string, evidence guardianAIEvidence) (guardianAISuggestion, error) {
	messages, err := guardianAIMessages(evidence)
	if err != nil {
		return guardianAISuggestion{}, err
	}
	body, err := json.Marshal(map[string]any{
		"model": model, "messages": messages, "stream": false, "max_tokens": 500,
	})
	if err != nil {
		return guardianAISuggestion{}, err
	}
	data, err := queryGuardianGateway(ctx, client, settings, http.MethodPost, "/chat/completions", body, 128<<10)
	if err != nil {
		return guardianAISuggestion{}, err
	}
	return guardianGatewayReply(data, len(evidence.Evidence))
}

func (s *Studio) guardianAnalyzeGateway(w http.ResponseWriter, r *http.Request, model string, evidence guardianAIEvidence) {
	settings, err := s.loadGuardianGateway()
	if err == nil {
		var models []string
		models, err = guardianGatewayModels(r.Context(), guardianFreeAI, settings)
		if err == nil && !slices.Contains(models, model) {
			http.Error(w, "Atualize a lista e selecione um modelo disponível no FreeLLMAPI.", http.StatusServiceUnavailable)
			return
		}
	}
	if err != nil {
		http.Error(w, guardianGatewayMessage(err), http.StatusServiceUnavailable)
		return
	}
	result, err := guardianGatewaySuggest(r.Context(), guardianFreeAI, settings, model, evidence)
	if err != nil {
		var status guardianGatewayStatus
		if errors.As(err, &status) {
			http.Error(w, guardianGatewayMessage(err), http.StatusBadGateway)
		} else {
			http.Error(w, "O FreeLLMAPI não retornou um diagnóstico válido. A supervisão do Guardian segue ativa.", http.StatusBadGateway)
		}
		return
	}
	w.Header().Set("Cache-Control", "no-store")
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	json.NewEncoder(w).Encode(result)
}
