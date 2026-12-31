package main

import (
	"bytes"
	"crypto/tls"
	"crypto/x509"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"net/netip"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestMobileDesativarComPareamentosIlegiveis(t *testing.T) {
	s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863", manual: true}
	s.MobileEnabled = true
	if err := s.save(); err != nil {
		t.Fatal(err)
	}
	file := filepath.Join(s.dir, "mobile-pareamentos.json")
	corrupt := []byte("{")
	if err := os.WriteFile(file, corrupt, 0600); err != nil {
		t.Fatal(err)
	}
	routes := s.routes()
	request := func(method, body string, status int) *httptest.ResponseRecorder {
		t.Helper()
		origin := "http://" + s.address
		req := httptest.NewRequest(method, origin+"/api/mobile", strings.NewReader(body))
		req.Header.Set("Origin", origin)
		req.Header.Set("Content-Type", "application/json")
		w := httptest.NewRecorder()
		routes.ServeHTTP(w, req)
		if w.Code != status {
			t.Fatalf("HTTP %d, esperado %d: %s", w.Code, status, w.Body)
		}
		return w
	}
	assertState := func(response *httptest.ResponseRecorder, configured bool) {
		t.Helper()
		var state struct {
			Enabled, Configured bool
			Problem             string
		}
		if err := json.NewDecoder(response.Body).Decode(&state); err != nil {
			t.Fatal(err)
		}
		if state.Enabled || state.Configured != configured || state.Problem != mobileDevicesUnavailable {
			t.Fatalf("Estado inesperado: %+v", state)
		}
	}
	assertState(request(http.MethodGet, "", http.StatusOK), true)
	request(http.MethodPost, `{"Op":"revoke","ID":"aparelho"}`, http.StatusInternalServerError)
	assertState(request(http.MethodPost, `{"Op":"disable"}`, http.StatusOK), false)
	restarted := &Studio{dir: s.dir}
	if err := restarted.load(); err != nil || restarted.MobileEnabled {
		t.Fatal("A desativação precisa persistir depois de reiniciar", err)
	}
	if data, err := os.ReadFile(file); err != nil || !bytes.Equal(data, corrupt) {
		t.Fatal("O arquivo ilegível precisa ser preservado", err)
	}
}

func TestMobilePareamentosComCentralReiniciada(t *testing.T) {
	dir := t.TempDir()
	initial := &Studio{Data: defaults(), dir: dir}
	initial.Results = []Result{{Slot: Slot{Name: "PT", Time: "14:20", Day: day(time.Now().Add(-24 * time.Hour))},
		Prize: 1, Number: "0784", Group: 21, Origin: "OCR"}}
	if err := initial.save(); err != nil {
		t.Fatal(err)
	}
	studio := func() (*Studio, *httptest.Server) {
		t.Helper()
		s := &Studio{dir: dir, mode: "auto", manual: true,
			mobile: mobileService{bind: netip.MustParseAddrPort("127.0.0.1:0")}}
		if err := s.load(); err != nil {
			t.Fatal(err)
		}
		server := httptest.NewUnstartedServer(s.routes())
		s.address = server.Listener.Addr().String()
		server.Start()
		t.Cleanup(s.stopMobile)
		t.Cleanup(server.Close)
		return s, server
	}
	s, panel := studio()
	certificate, fingerprint, err := mobileIdentity(dir)
	if err != nil {
		t.Fatal(err)
	}
	roots := x509.NewCertPool()
	roots.AddCert(certificate.Leaf)
	client := &http.Client{Timeout: 5 * time.Second, Transport: &http.Transport{
		TLSClientConfig: &tls.Config{RootCAs: roots, MinVersion: tls.VersionTLS12}}}
	defer client.CloseIdleConnections()

	call := func(url, token string, data map[string]string, status int, result any) {
		t.Helper()
		method := http.MethodGet
		var body bytes.Buffer
		if data != nil {
			method = http.MethodPost
			if err := json.NewEncoder(&body).Encode(data); err != nil {
				t.Fatal(err)
			}
		}
		request, err := http.NewRequest(method, url, &body)
		if err != nil {
			t.Fatal(err)
		}
		request.Header.Set("Content-Type", "application/json")
		if request.URL.Scheme == "http" {
			request.Header.Set("Origin", panel.URL)
		}
		if token != "" {
			request.Header.Set("Authorization", "Bearer "+token)
		}
		response, err := client.Do(request)
		if err != nil {
			t.Fatal(err)
		}
		defer response.Body.Close()
		if response.StatusCode != status {
			t.Fatalf("%s respondeu HTTP %d, esperado %d", request.URL.Path, response.StatusCode, status)
		}
		if result != nil {
			if err := json.NewDecoder(response.Body).Decode(result); err != nil {
				t.Fatal(err)
			}
		}
	}
	type connection struct {
		Enabled bool
		Code    string
		Devices []mobileDevice
	}
	local := func(data map[string]string) connection {
		t.Helper()
		var reply connection
		call(panel.URL+"/api/mobile", "", data, http.StatusOK, &reply)
		return reply
	}
	type device struct{ Token, Device string }
	pair := func(name string) device {
		t.Helper()
		reply := local(map[string]string{"Op": "pair", "Address": "127.0.0.1"})
		parts := strings.Split(reply.Code, "|")
		if len(parts) != 5 || parts[0] != "KIARA2" || parts[1] != "127.0.0.1" || parts[3] != fingerprint {
			t.Fatal("Endereço ou identidade de pareamento inválido")
		}
		var paired device
		call("https://127.0.0.1:"+parts[2]+"/operacao/parear", "",
			map[string]string{"name": name, "pairing": parts[4]}, http.StatusOK, &paired)
		if paired.Token == "" || paired.Device == "" {
			t.Fatal("Aparelho não pareado")
		}
		return paired
	}
	local(map[string]string{"Op": "enable"})
	first := pair("Celular")
	second := pair("Tablet")
	local(map[string]string{"Op": "disable"})
	panel.Close()

	// É preciso poder revogar um único aparelho antes de reabrir o serviço Android.
	s, panel = studio()
	if state := local(nil); state.Enabled || len(state.Devices) != 2 {
		t.Error("A central desativada não exibiu os dois pareamentos salvos")
	}
	if state := local(map[string]string{"Op": "revoke", "ID": first.Device}); len(state.Devices) != 1 || state.Devices[0].ID != second.Device {
		t.Error("A revogação do celular afetou o tablet")
	}
	local(map[string]string{"Op": "enable"})
	s.mobile.Lock()
	history := fmt.Sprintf("https://127.0.0.1:%d/operacao/historico", s.mobile.port)
	s.mobile.Unlock()
	call(history, first.Token, nil, http.StatusUnauthorized, nil)
	var received struct{ Results []mobileResult }
	call(history, second.Token, nil, http.StatusOK, &received)
	if len(received.Results) != 1 || received.Results[0].Number != "0784" {
		t.Fatal("O tablet reconectado não recebeu o histórico do perfil")
	}
}
