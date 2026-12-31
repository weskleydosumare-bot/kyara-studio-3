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

func TestMobileBingoFollowsActivePairAndCorrections(t *testing.T) {
	s := &Studio{Data: defaults(), dir: t.TempDir(), mode: "auto"}
	rio := Slot{Name: "PTM", Time: "11:20", Day: "2026-12-23"}
	look := Slot{Name: "LOOK 11", Time: "11:20", Day: rio.Day}
	earlier := Slot{Name: "PPT", Time: "09:20", Day: rio.Day}
	for _, guess := range []Guess{{Kind: "Dezena", Value: "53"}, {Kind: "Milhar", Value: "7953"}} {
		if err := s.guess(guess, earlier.start().Add(-time.Minute)); err != nil {
			t.Fatal(err)
		}
	}
	publish := func(slot Slot, number string, correction bool) {
		t.Helper()
		at := slot.start()
		if correction {
			at = at.Add(time.Minute)
		}
		if changed, err := s.record(Result{Slot: slot, Prize: 1, Number: number}, at, correction); err != nil || !changed {
			t.Fatal("falha ao publicar", slot, number, err)
		}
	}
	publish(earlier, "0053", false)
	publish(rio, "7953", false)
	publish(look, "0153", false)
	now := rio.start().Add(time.Minute)
	bingo := func() []mobileResult { return s.mobileState(now)["Bingo"].([]mobileResult) }
	if got := bingo(); len(got) != 2 || got[0].Name != rio.Name || got[1].Name != look.Name {
		t.Error("esperado um BINGO por rodada da dupla", got)
	}
	if err := s.guess(Guess{Kind: "Dezena", Value: "22"}, rio.start().Add(time.Second)); err != nil {
		t.Fatal(err)
	}
	publish(rio, "0022", true)
	if got := bingo(); len(got) != 1 || got[0].Name != look.Name {
		t.Error("após a correção só a LOOK continua com BINGO", got)
	}
	publish(look, "0099", true)
	if got := bingo(); len(got) != 0 {
		t.Error("a rodada anterior reapareceu na apuração da dupla", got)
	}
	s.mode = "espera"
	if got := bingo(); len(got) != 1 || got[0].Name != earlier.Name {
		t.Error("a espera perdeu o BINGO válido da rodada anterior", got)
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

	s.status["obs"] = "Conectado"
	s.obsStatusAt = now.Add(-guardianStale).UnixMilli()
	response = request("GET", "/operacao/obs", paired.Token, nil)
	var reply struct{ OBS, Status string }
	if response.Code != http.StatusOK || json.Unmarshal(response.Body.Bytes(), &reply) != nil ||
		reply.OBS != "incerto" || reply.Status != s.state(now).Status["obs"] {
		t.Fatal("o Android manteve uma conexão vencida", response.Body.String())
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
