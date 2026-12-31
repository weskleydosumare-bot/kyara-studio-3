package main

import (
	"bytes"
	"crypto/tls"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"net/netip"
	"os"
	"strings"
	"testing"
	"time"
)

func TestServidorParaHomologarAndroid(t *testing.T) {
	ready := os.Getenv("KYARA_ANDROID_TEST_READY")
	if ready == "" {
		t.Skip("servidor descartável acionado pelo ensaio Android")
	}
	s := &Studio{
		Data: defaults(), dir: t.TempDir(), mode: "auto", manual: true,
		mobile: mobileService{bind: netip.AddrPortFrom(netip.MustParseAddr("127.0.0.1"), mobilePort)},
		status: map[string]string{}, token: mobileSecret(32), captureID: mobileSecret(16),
	}
	server := httptest.NewUnstartedServer(s.routes())
	s.address = server.Listener.Addr().String()
	server.Start()
	defer server.Close()
	defer s.stopMobile()
	if err := mobileWrite(ready, map[string]string{
		"url": server.URL, "token": s.token, "capture": s.captureID, "channel": s.Settings.Channel,
	}); err != nil {
		t.Fatal(err)
	}
	if _, err := io.Copy(io.Discard, os.Stdin); err != nil {
		t.Fatal(err)
	}
}

func TestMobileReceivesEarlyPositionAndRevocation(t *testing.T) {
	s := &Studio{Data: defaults(), dir: t.TempDir(), mode: "auto", address: "127.0.0.1:18863",
		status: map[string]string{}, password: "fixture-only-obs-password"}
	now := time.Now().In(zone)
	future := now.Add(time.Hour)
	round := Slot{Name: "LOOK 21", Time: future.Format("15:04"), Day: day(now), Source: "Live de ensaio"}
	s.Results = []Result{{Slot: round, Prize: 1, Number: "0784", Group: 21, Origin: "OCR", At: now.UnixMilli()}}
	s.liveRounds = []Slot{round}
	s.mobile.devices = map[string]mobileDevice{}
	s.mobile.tickets = map[string]mobileTicket{}
	s.mobile.attempts = map[string]mobileAttempt{}
	s.mobile.code = mobileSecret(32)
	s.mobile.until = now.Add(time.Minute)

	request := func(method, path, token string, payload any) *httptest.ResponseRecorder {
		t.Helper()
		data, err := json.Marshal(payload)
		if err != nil {
			t.Fatal(err)
		}
		r := httptest.NewRequest(method, "https://192.168.1.20"+path, bytes.NewReader(data))
		r.TLS = &tls.ConnectionState{}
		r.RemoteAddr = "192.168.1.21:24000"
		r.Header.Set("Content-Type", "application/json")
		if token != "" {
			r.Header.Set("Authorization", "Bearer "+token)
		}
		w := httptest.NewRecorder()
		s.mobileHandler().ServeHTTP(w, r)
		return w
	}
	if response := request("GET", "/operacao/estado", "", nil); response.Code != http.StatusUnauthorized {
		t.Fatal("estado acessível sem pareamento")
	}
	pairing := map[string]string{"pairing": s.mobile.code}
	response := request("POST", "/operacao/parear", "", pairing)
	var paired struct{ Token, Device string }
	if response.Code != http.StatusOK || json.Unmarshal(response.Body.Bytes(), &paired) != nil || paired.Token == "" {
		t.Fatalf("pareamento falhou: HTTP %d", response.Code)
	}
	if response := request("POST", "/operacao/parear", "", pairing); response.Code != http.StatusUnauthorized {
		t.Fatal("código reutilizável")
	}
	response = request("GET", "/operacao/estado", paired.Token, nil)
	var received struct {
		Studio struct {
			Results []mobileResult
		}
	}
	if response.Code != http.StatusOK || json.Unmarshal(response.Body.Bytes(), &received) != nil ||
		len(received.Studio.Results) != 1 || received.Studio.Results[0].Number != "0784" ||
		strings.Contains(response.Body.String(), s.password) {
		t.Fatal("posição parcial ausente ou vazamento do estado interno")
	}

	action := map[string]string{"action": "ativar_emergencia"}
	ticket := request("POST", "/operacao/preparar", paired.Token, action)
	var prepared struct{ Confirmation string }
	if ticket.Code != http.StatusOK || json.Unmarshal(ticket.Body.Bytes(), &prepared) != nil || prepared.Confirmation == "" {
		t.Fatal("preparação da ação falhou")
	}
	action["confirmation"] = prepared.Confirmation
	if reply := request("POST", "/operacao/confirmar", paired.Token, action); reply.Code != http.StatusOK || !s.Visual.Paused {
		t.Fatal("pausa não confirmada")
	}
	if reply := request("POST", "/operacao/confirmar", paired.Token, action); reply.Code != http.StatusConflict {
		t.Fatal("confirmação reutilizável")
	}
	local := httptest.NewRequest("POST", "http://"+s.address+"/api/mobile",
		strings.NewReader(`{"Op":"revoke","ID":"`+paired.Device+`"}`))
	local.Header.Set("Origin", "http://"+s.address)
	local.Header.Set("Content-Type", "application/json")
	w := httptest.NewRecorder()
	s.routes().ServeHTTP(w, local)
	if w.Code != http.StatusOK || request("GET", "/operacao/estado", paired.Token, nil).Code != http.StatusUnauthorized {
		t.Fatal("aparelho revogado mantém acesso")
	}
}
