package main

import (
	"archive/zip"
	"context"
	"crypto/sha256"
	"crypto/sha512"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestPacoteDaPublicacaoOficial(t *testing.T) {
	for _, sample := range []struct {
		name, tag, assetURL string
		want                bool
	}{
		{"publicação atualizável", "v3.1.0", updateReleases + "/download/v3.1.0/" + updatePackage, true},
		{"arquivo de outro projeto", "v3.1.0", "https://github.com/outro/projeto/releases/download/v3.1.0/" + updatePackage, false},
		{"versão igual", "v3.0.0", updateReleases + "/download/v3.0.0/" + updatePackage, false},
	} {
		t.Run(sample.name, func(t *testing.T) {
			body := fmt.Sprintf(`{"tag_name":%q,"assets":[{"name":%q,"browser_download_url":%q,"size":1024,"digest":"sha256:%s"}]}`,
				sample.tag, updatePackage, sample.assetURL, strings.Repeat("a", 64))
			info, err := checkRelease(context.Background(), releaseResponse{200, body}, "3.0.0")
			if err != nil || info.Automatic != sample.want {
				t.Fatal(info, err)
			}
		})
	}
}

type packageResponse string

func (p packageResponse) Do(*http.Request) (*http.Response, error) {
	return &http.Response{StatusCode: http.StatusOK, Body: io.NopCloser(strings.NewReader(string(p)))}, nil
}

func TestDownloadConfereTamanhoEResumoDoGitHub(t *testing.T) {
	const body = "conteúdo do ZIP"
	hash := sha256.Sum256([]byte(body))
	asset := releaseAsset{URL: updateReleases, Size: int64(len(body)), Digest: "sha256:" + hex.EncodeToString(hash[:])}
	if err := downloadUpdate(context.Background(), packageResponse(body), asset, filepath.Join(t.TempDir(), "zip")); err != nil {
		t.Fatal(err)
	}
	for _, invalid := range []packageResponse{"conteúdo do ZIp", body + "extra"} {
		if err := downloadUpdate(context.Background(), invalid, asset, filepath.Join(t.TempDir(), "zip")); err == nil {
			t.Fatal("aceitou download diferente do anunciado")
		}
	}
}

func writeUpdateZIP(t *testing.T, files map[string]string) string {
	t.Helper()
	path := filepath.Join(t.TempDir(), updatePackage)
	f, err := os.Create(path)
	if err != nil {
		t.Fatal(err)
	}
	z := zip.NewWriter(f)
	for name, text := range files {
		entry, err := z.Create(name)
		if err != nil {
			t.Fatal(err)
		}
		if _, err := io.WriteString(entry, text); err != nil {
			t.Fatal(err)
		}
	}
	if err := errors.Join(z.Close(), f.Close()); err != nil {
		t.Fatal(err)
	}
	return path
}

func TestValidacaoSHA512DaEntrega(t *testing.T) {
	const binary = "MZ executável representado neste teste"
	want := fmt.Sprintf("%x", sha512.Sum512([]byte(binary)))
	manifest := want + "  " + updateExe + "\r\n"
	target := filepath.Join(t.TempDir(), updateExe)
	good := writeUpdateZIP(t, map[string]string{updateExe: binary, "SHA512.txt": manifest})
	got, err := extractUpdate(good, target)
	if err != nil || got != want {
		t.Fatal(got, err)
	}
	for _, invalid := range []map[string]string{
		{updateExe: binary + " alterado", "SHA512.txt": manifest},
		{updateExe: binary, "SHA512.txt": want + " Outro.exe"},
		{updateExe: binary, "SHA512.txt": manifest, "residuo.txt": "extra"},
		{"pasta/" + updateExe: binary, "SHA512.txt": manifest},
	} {
		if _, err := extractUpdate(writeUpdateZIP(t, invalid), filepath.Join(t.TempDir(), updateExe)); err == nil {
			t.Fatal("aceitou pacote incompatível")
		}
	}
	if err := stageLocalUpdate(strings.NewReader(binary), filepath.Join(t.TempDir(), updateExe), want); err != nil {
		t.Fatal(err)
	}
	if err := stageLocalUpdate(strings.NewReader(binary+" alterado"), filepath.Join(t.TempDir(), updateExe), want); err == nil {
		t.Fatal("aceitou executável local com SHA-512 divergente")
	}
}

func TestTrocaDeExecutavelRestauraAnteriorEmFalha(t *testing.T) {
	dir := t.TempDir()
	target, candidate, backup := filepath.Join(dir, updateExe), filepath.Join(dir, "novo.exe"), filepath.Join(dir, "anterior.exe")
	for path, data := range map[string]string{target: "anterior", candidate: "nova"} {
		if err := os.WriteFile(path, []byte(data), 0600); err != nil {
			t.Fatal(err)
		}
	}
	failed := errors.New("central nova indisponível")
	err := exchangeUpdate(target, candidate, backup, func() error {
		data, err := os.ReadFile(target)
		if err != nil || string(data) != "nova" {
			t.Fatal(string(data), err)
		}
		return failed
	})
	data, readErr := os.ReadFile(target)
	if !errors.Is(err, failed) || readErr != nil || string(data) != "anterior" {
		t.Fatal(err, readErr, string(data))
	}
}

func TestManifestoAcompanhaSomenteAEntregaVerificada(t *testing.T) {
	dir := t.TempDir()
	file := filepath.Join(dir, updateExe)
	meta := filepath.Join(dir, "SHA512.txt")
	write := func(path, content string) {
		t.Helper()
		if err := os.WriteFile(path, []byte(content), 0600); err != nil {
			t.Fatal(err)
		}
	}
	check := func(want string) {
		t.Helper()
		got, err := os.ReadFile(meta)
		if err != nil || string(got) != want {
			t.Fatal(err, string(got))
		}
	}
	write(file, "MZ nova versão")
	actual, err := executableDigest(file)
	if err != nil {
		t.Fatal(err)
	}
	old := strings.Repeat("0", 128) + "  " + updateExe
	write(meta, old)
	if updateManifest(file, strings.Repeat("a", 128)) == nil {
		t.Fatal("pacote diferente do aprovado")
	}
	check(old)
	if err := updateManifest(file, actual); err != nil {
		t.Fatal(err)
	}
	check(actual + "  " + updateExe + "\r\n")
	write(meta, "outro projeto")
	if updateManifest(file, actual) == nil {
		t.Fatal("substituiu arquivo alheio")
	}
	check("outro projeto")
}
