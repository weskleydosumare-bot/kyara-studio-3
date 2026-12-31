package main

import (
	"context"
	"crypto/sha256"
	"crypto/sha512"
	"encoding/json"
	"fmt"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestAtualizacaoDiretaPrefereExecutavelOficial(t *testing.T) {
	const tag = "v3.0.11"
	url := updateReleases + "/download/" + tag + "/"
	executable := releaseAsset{updateExe, url + updateExe, "sha256:" + strings.Repeat("a", 64), 10 << 20}
	legacy := releaseAsset{updatePackage, url + updatePackage, executable.Digest, 7 << 20}
	for _, tc := range []struct {
		name   string
		assets []releaseAsset
		want   string
	}{
		{"executável avulso", []releaseAsset{executable}, updateExe},
		{"executável depois do pacote legado", []releaseAsset{legacy, executable}, updateExe},
		{"executável antes do pacote legado", []releaseAsset{executable, legacy}, updateExe},
		{"pacote legado válido", []releaseAsset{legacy}, updatePackage},
		{"arquivo de outra versão", []releaseAsset{{updateExe, strings.ReplaceAll(executable.URL, tag, "v3.0.10"), executable.Digest, 1024}}, ""},
		{"arquivo de outro repositório", []releaseAsset{{updateExe, "https://github.com/outro/projeto/releases/download/" + tag + "/" + updateExe, executable.Digest, 1024}}, ""},
		{"executável sem digest", []releaseAsset{{updateExe, executable.URL, "", 1024}}, ""},
		{"executável acima do limite", []releaseAsset{{updateExe, executable.URL, executable.Digest, updateLimit + 1}}, ""},
	} {
		t.Run(tc.name, func(t *testing.T) {
			assets, err := json.Marshal(tc.assets)
			if err != nil {
				t.Fatal(err)
			}
			body := fmt.Sprintf(`{"tag_name":%q,"assets":%s}`, tag, assets)
			info, err := checkRelease(context.Background(), releaseResponse{http.StatusOK, body}, "3.0.10")
			if err != nil || info.Latest != "3.0.11" || info.Automatic != (tc.want != "") || info.asset.Name != tc.want {
				t.Fatalf("publicação inesperada: %+v, %v", info, err)
			}
		})
	}
}

func TestAtualizacaoDiretaConfereConteudoERetornaSHA512(t *testing.T) {
	const body = "MZ executável de teste"
	for _, tc := range []struct {
		name    string
		payload string
		digest  string
		size    int64
		valid   bool
	}{
		{"executável válido", body, fmt.Sprintf("sha256:%x", sha256.Sum256([]byte(body))), int64(len(body)), true},
		{"conteúdo alterado", body, "sha256:" + strings.Repeat("0", 64), int64(len(body)), false},
		{"tamanho divergente", body, fmt.Sprintf("sha256:%x", sha256.Sum256([]byte(body))), int64(len(body) - 1), false},
		{"arquivo sem cabeçalho MZ", "texto", fmt.Sprintf("sha256:%x", sha256.Sum256([]byte("texto"))), int64(len("texto")), false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			dir := t.TempDir()
			target := filepath.Join(dir, updateExe)
			asset := releaseAsset{updateExe, updateReleases + "/download/v3.0.11/" + updateExe, tc.digest, tc.size}
			digest, err := stagePublishedUpdate(context.Background(), packageResponse(tc.payload), asset, target)
			if !tc.valid {
				if err == nil || digest != "" {
					t.Fatalf("arquivo divergente aceito: %q", digest)
				}
				return
			}
			prepared, readErr := os.ReadFile(target)
			if err != nil || readErr != nil || string(prepared) != body || digest != fmt.Sprintf("%x", sha512.Sum512([]byte(body))) {
				t.Fatalf("executável ou SHA-512 divergente: %v, %v", err, readErr)
			}
			if _, err := os.Stat(filepath.Join(dir, updatePackage)); !os.IsNotExist(err) {
				t.Fatal("a entrega direta criou um arquivo intermediário")
			}
		})
	}
}
