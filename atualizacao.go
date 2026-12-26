package main

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
	"time"
)

const (
	updateRepo     = "weskleydosumare-bot/kyara-studio-3"
	updateReleases = "https://github.com/" + updateRepo + "/releases"
	updateAPI      = "https://api.github.com/repos/" + updateRepo + "/releases/latest"
)

type updateInfo struct {
	Installed, Latest, Page string
	State                   string
}

func versionParts(tag string) ([3]int, bool) {
	var version [3]int
	parts := strings.Split(strings.TrimPrefix(tag, "v"), ".")
	if len(parts) != len(version) {
		return version, false
	}
	for i, part := range parts {
		number, err := strconv.Atoi(part)
		if err != nil || number < 0 || strconv.Itoa(number) != part {
			return version, false
		}
		version[i] = number
	}
	return version, true
}

func readLimited(reader io.Reader, limit int64) ([]byte, error) {
	data, err := io.ReadAll(io.LimitReader(reader, limit+1))
	if err == nil && int64(len(data)) > limit {
		return nil, errors.New("tamanho acima do limite")
	}
	return data, err
}

type updateHTTP interface {
	Do(*http.Request) (*http.Response, error)
}

func checkRelease(ctx context.Context, client updateHTTP, installed string) (updateInfo, error) {
	info := updateInfo{Installed: installed, Page: updateReleases}
	request, err := http.NewRequestWithContext(ctx, http.MethodGet, updateAPI, nil)
	if err != nil {
		return info, err
	}
	request.Header.Set("Accept", "application/vnd.github+json")
	request.Header.Set("User-Agent", "Kyara-Studio")
	r, err := client.Do(request)
	if err != nil {
		return info, err
	}
	defer r.Body.Close()
	if r.StatusCode == http.StatusNotFound {
		info.State = "sem-publicacao"
		return info, nil
	}
	if r.StatusCode != http.StatusOK {
		return info, fmt.Errorf("GitHub HTTP %d", r.StatusCode)
	}
	var release struct {
		Tag        string `json:"tag_name"`
		Draft      bool   `json:"draft"`
		Prerelease bool   `json:"prerelease"`
	}
	data, err := readLimited(r.Body, 1<<20)
	if err != nil {
		return info, err
	}
	if err := json.Unmarshal(data, &release); err != nil {
		return info, err
	}
	base, baseOK := versionParts(installed)
	latest, latestOK := versionParts(release.Tag)
	if !baseOK || !latestOK || release.Draft || release.Prerelease {
		return info, errors.New("versão de atualização inválida")
	}
	info.Latest = strings.TrimPrefix(release.Tag, "v")
	info.Page = updateReleases + "/tag/" + release.Tag
	info.State = "em-dia"
	for i := range base {
		if latest[i] > base[i] {
			info.State = "disponivel"
			break
		}
		if latest[i] < base[i] {
			info.State = "instalada-mais-recente"
			break
		}
	}
	return info, nil
}

func updateStatus(w http.ResponseWriter, r *http.Request) {
	client := &http.Client{
		Timeout: 8 * time.Second,
		CheckRedirect: func(*http.Request, []*http.Request) error {
			return http.ErrUseLastResponse
		},
	}
	info, err := checkRelease(r.Context(), client, version)
	if err != nil {
		http.Error(w, "Não foi possível consultar as atualizações oficiais agora.", http.StatusBadGateway)
		return
	}
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	json.NewEncoder(w).Encode(info)
}

// Usa o Explorador nativo, como na atualização da edição pessoal.
func (s *Studio) openDownloads(w http.ResponseWriter, r *http.Request) {
	if !s.guardianOrigin(w, r) {
		return
	}
	var pedido struct {
		Abrir bool `json:"abrir"`
	}
	if r.URL.RawQuery != "" || r.URL.ForceQuery ||
		json.NewDecoder(http.MaxBytesReader(w, r.Body, 128)).Decode(&pedido) != nil || !pedido.Abrir {
		http.Error(w, "Pedido inválido para abrir Downloads.", http.StatusBadRequest)
		return
	}
	system := os.Getenv("SystemRoot")
	if runtime.GOOS != "windows" || !filepath.IsAbs(system) {
		http.Error(w, "Abra sua pasta Downloads na área de trabalho.", http.StatusConflict)
		return
	}
	cmd := exec.Command(filepath.Join(system, "explorer.exe"), "shell:Downloads")
	if err := cmd.Start(); err != nil {
		http.Error(w, "Não foi possível abrir Downloads.", http.StatusServiceUnavailable)
		return
	}
	go cmd.Wait()
	w.WriteHeader(http.StatusNoContent)
}

func (s *Studio) guardianOrigin(w http.ResponseWriter, r *http.Request) bool {
	if r.Header.Get("Origin") != "http://"+s.address {
		http.Error(w, "Origem inválida.", http.StatusForbidden)
		return false
	}
	return true
}
