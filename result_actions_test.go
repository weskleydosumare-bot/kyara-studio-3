package main

import (
	"bytes"
	"encoding/json"
	"net/http/httptest"
	"os"
	"path/filepath"
	"reflect"
	"slices"
	"strings"
	"testing"
	"time"
)

func postAt(t *testing.T, s *Studio, now time.Time, path string, action Action, want int) []byte {
	t.Helper()
	body, err := json.Marshal(action)
	if err != nil {
		t.Fatal(err)
	}
	request := httptest.NewRequest("POST", "http://"+s.address+"/api/"+path, bytes.NewReader(body))
	request.Header.Set("Content-Type", "application/json")
	request.Header.Set("Origin", "http://"+s.address)
	request.Header.Set("X-Kyara", s.token)
	response := httptest.NewRecorder()
	s.handleWithClock(response, request, func() time.Time { return now })
	if response.Code != want {
		t.Fatalf("%s %s: HTTP %d, esperado %d", path, action.Op, response.Code, want)
	}
	return response.Body.Bytes()
}

func TestFailedProfileWriteCanBeRetried(t *testing.T) {
	now := time.Date(2026, 12, 31, 15, 0, 0, 0, zone)
	slot := Slot{"PT", "14:20", day(now), "Manual", ""}
	other := Slot{"PTM", "11:20", day(now), "Manual", ""}
	proposed := Result{Slot: slot, Prize: 1, Number: "5678", Origin: "Rio · Certo"}
	next := Result{Slot: slot, Prize: 2, Number: "0156", Origin: "OCR"}
	preview := strings.Repeat("a", 32)
	for _, test := range []struct {
		name, path string
		action     Action
	}{
		{"aceitar", "action", Action{Op: "accept", Focus: slot.key(), Result: proposed}},
		{"descartar", "action", Action{Op: "discard", Focus: slot.key(), Result: proposed}},
		{"corrigir", "action", Action{Op: "result", Focus: slot.key(), Result: proposed, Replace: true}},
		{"leitura", "worker", Action{Result: next, Channel: handle, PreviewID: preview, LiveRounds: []Slot{slot}}},
		{"divergência", "worker", Action{Result: Result{Slot: slot, Prize: 6, Number: "8000", Origin: "Rio · Certo"}, Note: "Rever"}},
		{"horário", "action", Action{Op: "slot", Slot: Slot{"PT", "14:30", day(now), "", ""}}},
		{"remover horário", "action", Action{Op: "unslot", Focus: slot.key()}},
		{"palpite", "action", Action{Op: "guess", Guess: Guess{Kind: "Dezena", Value: "23"}}},
		{"remover palpite", "action", Action{Op: "remove", ID: 1}},
		{"pausar", "action", Action{Op: "power"}},
	} {
		t.Run(test.name, func(t *testing.T) {
			s := &Studio{dir: t.TempDir(), Data: defaults(), address: "127.0.0.1:18863", token: "teste",
				status: map[string]string{}, last: "anterior", conflict: "em revisão", workerReady: 123,
				previewID: preview, liveRounds: []Slot{other}, liveCapture: liveCapture{Reader: handle, Day: day(now)}}
			s.Schedule = []Slot{slot, other}
			s.Results = []Result{{Slot: slot, Prize: 1, Number: "1234", At: 123}}
			s.Pending = []Review{{Result: proposed}, {Result: Result{Slot: other, Prize: 1, Number: "0912"}}}
			s.Guesses = []Guess{{ID: 1, Day: day(now), Kind: "Dezena", Value: "12"}, {ID: 2, Day: day(now), Kind: "Dezena", Value: "34"}}
			if err := s.save(); err != nil {
				t.Fatal(err)
			}
			readProfile := func() Data {
				t.Helper()
				stored := &Studio{dir: s.dir}
				if err := stored.load(); err != nil {
					t.Fatal(err)
				}
				return stored.Data
			}
			before, capture := readProfile(), s.liveCapture
			// Um diretório no destino temporário impede a escrita inclusive como administrador.
			blocker := filepath.Join(s.dir, "estudio.json.tmp")
			if err := os.Mkdir(blocker, 0700); err != nil {
				t.Fatal(err)
			}
			postAt(t, s, now, test.path, test.action, 409)
			if !reflect.DeepEqual(s.Data, before) || !reflect.DeepEqual(readProfile(), before) ||
				s.last != "anterior" || s.conflict != "em revisão" || s.workerReady != 123 ||
				s.liveCapture != capture || !slices.Equal(s.liveRounds, []Slot{other}) {
				t.Fatal("falha de gravação alterou o perfil ou a transmissão")
			}
			if err := os.Remove(blocker); err != nil {
				t.Fatal(err)
			}
			postAt(t, s, now, test.path, test.action, 200)
			if reflect.DeepEqual(s.Data, before) || !reflect.DeepEqual(readProfile(), s.Data) {
				t.Fatal("a nova tentativa não persistiu a alteração")
			}
		})
	}
}

func TestStaleResultActions(t *testing.T) {
	now := time.Date(2026, 12, 31, 15, 0, 0, 0, zone)
	slot := Slot{"PT", "14:20", day(now), "Manual", ""}
	s := &Studio{dir: t.TempDir(), Data: defaults(), address: "127.0.0.1:18863", status: map[string]string{}}
	saved, old, empty := "0123", "1234", ""
	s.Results = []Result{{Slot: slot, Prize: 1, Number: saved}}
	proposal := Result{Slot: slot, Prize: 1, Number: "0987"}
	s.Pending = []Review{{Result: proposal}}
	for _, op := range []string{"accept", "discard", "result"} {
		action := Action{Op: op, Focus: slot.key(), Result: proposal, Replace: true}
		for _, expected := range []*string{&old, &empty} {
			action.ExpectedNumber = expected
			postAt(t, s, now, "action", action, 409)
		}
		if op != "result" {
			action.ExpectedNumber = &saved
			action.Result.Number = "9780"
			postAt(t, s, now, "action", action, 409)
		}
	}
	correction := Action{Op: "result", Focus: slot.key(), Result: proposal, Replace: true, ExpectedNumber: &saved}
	for _, expected := range []*string{&old, &empty} {
		correction.ExpectedPending = expected
		postAt(t, s, now, "action", correction, 409)
	}
	if s.Results[0].Number != saved || len(s.Pending) != 1 || s.Pending[0].Result != proposal {
		t.Fatal("uma ação antiga mudou o resultado ou a proposta")
	}
	accept := Action{Op: "accept", Focus: slot.key(), Result: proposal, ExpectedNumber: &saved}
	postAt(t, s, now, "action", accept, 200)
	if s.Results[0].Number != proposal.Number || len(s.Pending) != 0 {
		t.Fatal("a proposta atual não foi aceita")
	}
	accept.ExpectedNumber = &proposal.Number
	postAt(t, s, now, "action", accept, 409)
	accept.Op = "discard"
	postAt(t, s, now, "action", accept, 409)
	correction.ExpectedNumber = &proposal.Number
	correction.ExpectedPending = &proposal.Number
	correction.Result.Number = "5678"
	postAt(t, s, now, "action", correction, 409)
	correction.ExpectedPending = &empty
	postAt(t, s, now, "action", correction, 200)
	add := Action{Op: "result", Focus: slot.key(), Result: Result{Prize: 2, Number: "0008"}, ExpectedNumber: &old}
	postAt(t, s, now, "action", add, 409)
	add.ExpectedNumber = &empty
	postAt(t, s, now, "action", add, 200)
}

func TestWorkerSuspendsLookArchiveDuringPreview(t *testing.T) {
	now := time.Date(2026, 12, 31, 15, 0, 0, 0, zone)
	s := &Studio{dir: t.TempDir(), Data: defaults(), address: "127.0.0.1:18863", token: "teste", status: map[string]string{}}
	preview := strings.Repeat("a", 32)
	postAt(t, s, now, "worker", Action{Key: "youtube", Reader: handle, PreviewID: preview, Ack: true}, 204)
	snapshot := postAt(t, s, now, "worker", Action{}, 200)
	var state map[string]json.RawMessage
	if err := json.Unmarshal(snapshot, &state); err != nil || string(state["previewID"]) != `"`+preview+`"` {
		t.Error("o motor não recebeu o ID da prévia atual")
	}
	archive := Action{Key: "archiveLook", Archive: lookArchiveFixture(now), Ack: true}
	postAt(t, s, now, "worker", archive, 409)
	if len(s.Results) != 0 {
		t.Fatal("a recuperação gravou dados durante a live")
	}
	postAt(t, s, now, "worker", Action{Key: "youtube", ReleaseLive: true, Ack: true}, 204)
	postAt(t, s, now, "worker", archive, 204)
	if len(s.Results) != 7 {
		t.Fatal("a recuperação não voltou ao final da live")
	}
}
