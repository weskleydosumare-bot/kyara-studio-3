package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"runtime"
	"slices"
	"strconv"
	"strings"
	"sync"
	"time"
)

const guardianFreeLLMID = "freellmapi"
const guardianFreeLLMDesktopPort = 31415

var guardianFreeLLMKey = regexp.MustCompile(`^freellmapi-[A-Za-z0-9_-]{8,240}$`)

type guardianFreeLLMConfig struct {
	Port int
	Key  string
}

type guardianFreeLLMState struct {
	mu      sync.Mutex
	config  guardianFreeLLMConfig
	problem bool
}

func (c guardianFreeLLMConfig) port() int {
	if c.Port == 0 {
		return guardianFreeLLMDesktopPort
	}
	return c.Port
}

func (s *Studio) freeLLMSecretPath() string {
	return filepath.Join(s.dir, "guardian-freellmapi.dpapi")
}

func (s *Studio) loadGuardianFreeLLM() {
	if runtime.GOOS != "windows" {
		return
	}
	file, err := os.Open(s.freeLLMSecretPath())
	if errors.Is(err, os.ErrNotExist) {
		return
	}
	state := &s.guardianFreeLLM
	if err != nil {
		state.problem = true
		return
	}
	defer file.Close()
	protected, err := readLimited(file, 8192)
	if err != nil {
		state.problem = true
		return
	}
	data, err := protect(protected, false)
	var config guardianFreeLLMConfig
	if err != nil || json.Unmarshal(data, &config) != nil ||
		!guardianFreeLLMKey.MatchString(config.Key) || config.Port < 1 || config.Port > 65535 {
		state.problem = true
		return
	}
	state.config = config
}

func (s *Studio) freeLLMConfig() guardianFreeLLMConfig {
	state := &s.guardianFreeLLM
	state.mu.Lock()
	defer state.mu.Unlock()
	return state.config
}

func saveFreeLLMConfig(path string, config guardianFreeLLMConfig) error {
	if config.Key == "" {
		if err := os.Remove(path); err != nil && !errors.Is(err, os.ErrNotExist) {
			return err
		}
		return nil
	}
	data, err := json.Marshal(config)
	if err != nil {
		return err
	}
	data, err = protect(data, true)
	if err != nil {
		return err
	}
	file, err := os.CreateTemp(filepath.Dir(path), ".guardian-freellmapi-*.tmp")
	if err != nil {
		return err
	}
	defer os.Remove(file.Name())
	_, err = file.Write(data)
	closeErr := file.Close()
	if err != nil {
		return err
	}
	if closeErr != nil {
		return closeErr
	}
	return os.Rename(file.Name(), path)
}

func (s *Studio) guardianFreeLLMSettings(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Cache-Control", "no-store")
	state := &s.guardianFreeLLM
	if r.Method == http.MethodPost {
		if !s.guardianOrigin(w, r) {
			return
		}
		if r.Header.Get("Content-Type") != "application/json" {
			http.Error(w, "Envie os ajustes em JSON.", http.StatusBadRequest)
			return
		}
		var input struct {
			Port  int    `json:"porta"`
			Key   string `json:"chave"`
			Clear bool   `json:"apagar"`
		}
		decoder := json.NewDecoder(http.MaxBytesReader(w, r.Body, 2048))
		decoder.DisallowUnknownFields()
		if decoder.Decode(&input) != nil || decoder.Decode(new(any)) != io.EOF {
			http.Error(w, "Ajustes do FreeLLMAPI inválidos.", http.StatusBadRequest)
			return
		}
		input.Key = strings.TrimSpace(input.Key)
		if !input.Clear && (input.Port < 1 || input.Port > 65535 || input.Key != "" && !guardianFreeLLMKey.MatchString(input.Key)) {
			http.Error(w, "Confira a porta e a chave unificada do FreeLLMAPI.", http.StatusBadRequest)
			return
		}
		state.mu.Lock()
		next := state.config
		if input.Clear {
			next = guardianFreeLLMConfig{Port: next.port()}
		} else {
			next.Port = input.Port
			if input.Key != "" {
				next.Key = input.Key
			}
			if next.Key == "" {
				state.mu.Unlock()
				http.Error(w, "Informe a chave unificada do FreeLLMAPI.", http.StatusBadRequest)
				return
			}
		}
		if runtime.GOOS == "windows" {
			if err := saveFreeLLMConfig(s.freeLLMSecretPath(), next); err != nil {
				state.mu.Unlock()
				http.Error(w, "Não foi possível salvar a configuração protegida no perfil.", http.StatusInternalServerError)
				return
			}
		}
		state.config, state.problem = next, false
		state.mu.Unlock()
	}
	state.mu.Lock()
	port, configured, problem := state.config.port(), state.config.Key != "", state.problem
	state.mu.Unlock()
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(map[string]any{
		"port": port, "configured": configured, "persistent": runtime.GOOS == "windows", "problem": problem,
	})
}

func queryGuardianFreeLLM(ctx context.Context, client *http.Client, config guardianFreeLLMConfig, method, route string, payload []byte, limit int64) ([]byte, error) {
	if config.Key == "" {
		return nil, errors.New("Configure a chave unificada do FreeLLMAPI no painel")
	}
	// A interface aceita apenas a porta. A chave nunca é enviada para um host escolhido pelo navegador.
	address := "http://127.0.0.1:" + strconv.Itoa(config.port())
	req, err := http.NewRequestWithContext(ctx, method, address+route, bytes.NewReader(payload))
	if err != nil {
		return nil, err
	}
	req.Header.Set("Authorization", "Bearer "+config.Key)
	req.Header.Set("Accept", "application/json")
	if method == http.MethodPost {
		req.Header.Set("Content-Type", "application/json")
	}
	response, err := client.Do(req)
	if err != nil {
		return nil, errors.New("O FreeLLMAPI local não respondeu. Confira se está aberto e se a porta está correta")
	}
	defer response.Body.Close()
	switch response.StatusCode {
	case http.StatusOK:
		return readLimited(response.Body, limit)
	case http.StatusUnauthorized, http.StatusForbidden:
		return nil, errors.New("O FreeLLMAPI recusou a chave unificada")
	case http.StatusTooManyRequests:
		return nil, errors.New("O FreeLLMAPI informou limite de uso")
	case http.StatusServiceUnavailable:
		return nil, errors.New("O FreeLLMAPI está sem modelos disponíveis. Confira os provedores no painel dele")
	default:
		return nil, fmt.Errorf("O FreeLLMAPI respondeu HTTP %d", response.StatusCode)
	}
}

func guardianFreeLLMModels(ctx context.Context, client *http.Client, config guardianFreeLLMConfig) ([]string, error) {
	ctx, cancel := context.WithTimeout(ctx, 4*time.Second)
	defer cancel()
	data, err := queryGuardianFreeLLM(ctx, client, config, http.MethodGet, "/v1/models?execution_status=ready", nil, 2<<20)
	if err != nil {
		return nil, err
	}
	var reply struct {
		Data []struct {
			ID string `json:"id"`
		} `json:"data"`
	}
	if json.Unmarshal(data, &reply) != nil || reply.Data == nil {
		return nil, errors.New("O FreeLLMAPI retornou uma lista de modelos inválida")
	}
	models := []string{}
	for _, row := range reply.Data {
		// Fusion usaria vários provedores para uma única observação da Guardian.
		if guardianModelName.MatchString(row.ID) && row.ID != "fusion" {
			models = append(models, row.ID)
		}
	}
	slices.Sort(models)
	models = slices.Compact(models)
	if index := slices.Index(models, "auto"); index > 0 {
		copy(models[1:index+1], models[:index])
		models[0] = "auto"
	}
	return models, nil
}

func guardianFreeLLMSuggest(ctx context.Context, client *http.Client, config guardianFreeLLMConfig, model string, evidence guardianAIEvidence) (guardianAISuggestion, error) {
	messages, err := guardianAIMessages(evidence)
	if err != nil {
		return guardianAISuggestion{}, err
	}
	// Nem todo modelo do catálogo oferece JSON Schema na API. A mesma validação
	// do Ollama confere o conteúdo, as referências e a lista vazia de ações.
	messages[0]["content"] += ` Use este formato: {"hypotheses":["hipótese em português"],"evidenceRefs":["E1"],"recommendedRunbookIDs":[],"insufficientEvidence":false}.`
	body, err := json.Marshal(map[string]any{
		"model": model, "stream": false, "max_tokens": 1000, "messages": messages,
	})
	if err != nil {
		return guardianAISuggestion{}, err
	}
	response, err := queryGuardianFreeLLM(ctx, client, config, http.MethodPost, "/v1/chat/completions", body, 128<<10)
	if err != nil {
		return guardianAISuggestion{}, err
	}
	return guardianFreeLLMReply(response, len(evidence.Evidence))
}

func guardianFreeLLMReply(response []byte, evidenceCount int) (guardianAISuggestion, error) {
	invalid := errors.New("O FreeLLMAPI não retornou um diagnóstico válido")
	envelope, err := guardianAIObject(response, "error", "choices")
	if err != nil || (envelope["error"] != nil && string(bytes.TrimSpace(envelope["error"])) != "null") {
		return guardianAISuggestion{}, invalid
	}
	var choices []json.RawMessage
	if json.Unmarshal(envelope["choices"], &choices) != nil || len(choices) != 1 {
		return guardianAISuggestion{}, invalid
	}
	choice, err := guardianAIObject(choices[0], "message", "finish_reason")
	if err != nil {
		return guardianAISuggestion{}, invalid
	}
	var finish string
	if json.Unmarshal(choice["finish_reason"], &finish) != nil || finish != "stop" {
		return guardianAISuggestion{}, invalid
	}
	message, err := guardianAIObject(choice["message"], "content", "tool_calls", "function_call")
	if err != nil {
		return guardianAISuggestion{}, invalid
	}
	for _, key := range []string{"tool_calls", "function_call"} {
		if value := string(bytes.TrimSpace(message[key])); value != "" && value != "null" && value != "[]" {
			return guardianAISuggestion{}, invalid
		}
	}
	var content string
	if json.Unmarshal(message["content"], &content) != nil {
		return guardianAISuggestion{}, invalid
	}
	return guardianAIContent(content, evidenceCount)
}
