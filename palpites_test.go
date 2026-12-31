package main

import (
	"encoding/json"
	"errors"
	"net/http/httptest"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"time"
)

func TestMeusPalpitesSalvaSemDuplicarEDesfaz(t *testing.T) {
	s := &Studio{Data: defaults(), dir: t.TempDir()}
	now := time.Date(2026, 12, 26, 8, 0, 0, 0, zone)
	date := day(now)
	rev := func() string { return s.guessSheet(date, guessesForDay(s.Guesses, date)).Revision }
	text := "0784\n087\nGrupo 22\n02 + 22\nLook 09:20 6307\n0784"
	if err := s.saveGuessSheet(date, text, rev(), now); err != nil {
		t.Fatal(err)
	}
	before := slices.Clone(s.Guesses)
	if len(before) != 5 || before[2].Kind != "Grupo" || before[3].Kind != "Dupla de dezenas" || before[3].Value != "02-22" ||
		before[4].Slot != "LOOK 09" || before[4].Value != "6307" {
		t.Fatal(before)
	}
	known := rev()
	if err := s.saveGuessSheet(date, "Linha parcial\n", known, now); err == nil || !slices.Equal(before, s.Guesses) {
		t.Fatal("um erro de digitação apagou palpites", err)
	}
	if err := s.saveGuessSheet(date, "0784\nGrupo 1\n", known, now.Add(time.Minute)); err != nil {
		t.Fatal(err)
	}
	if len(s.Guesses) != 2 || s.Guesses[0] != before[0] || s.Guesses[1].Value != "01" {
		t.Fatal(s.Guesses)
	}
	if err := s.saveGuessSheet(date, text, known, now); !errors.Is(err, errGuessSheetChanged) {
		t.Fatal("uma edição antiga sobrescreveu a lista", err)
	}
	if err := s.undoGuessSheet(date, rev(), now.Add(time.Minute)); err != nil || !slices.Equal(s.Guesses, before) {
		t.Fatal("desfazer precisa restaurar a lista e os horários originais", s.Guesses, err)
	}
	if err := s.saveGuessSheet(date, "", rev(), now.Add(time.Minute)); err != nil || len(s.Guesses) != 0 {
		t.Fatal("a exclusão pelo texto falhou", err)
	}
	if err := s.undoGuessSheet(date, rev(), now.Add(time.Minute)); err != nil || !slices.Equal(s.Guesses, before) {
		t.Fatal("desfazer lista vazia falhou", err)
	}
	reloaded := &Studio{dir: s.dir}
	if err := reloaded.load(); err != nil || !slices.Equal(reloaded.Guesses, before) ||
		!reloaded.guessSheet(date, guessesForDay(reloaded.Guesses, date)).CanUndo {
		t.Fatal("a lista ou seu histórico não sobreviveu à reabertura", err)
	}
}

func TestPalpitesLegadosPreservamListaQuandoGravacaoFalha(t *testing.T) {
	now := time.Date(2026, 12, 26, 8, 0, 0, 0, zone)
	date := day(now)
	for _, op := range []string{"guess", "remove"} {
		t.Run(op, func(t *testing.T) {
			s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863"}
			if err := s.saveGuessSheet(date, "0784\n087\nGrupo 22", guessRevision(date, nil), now); err != nil {
				t.Fatal(err)
			}
			before := slices.Clone(s.Guesses)
			action := Action{Op: op, Guess: Guess{Kind: "Dezena", Value: "02"}, ID: before[1].ID}
			check := func(want []Guess, canUndo bool) {
				t.Helper()
				saved := &Studio{dir: s.dir}
				if err := saved.load(); err != nil {
					t.Fatal(err)
				}
				for _, current := range []*Studio{s, saved} {
					if !slices.Equal(current.Guesses, want) || len(current.GuessEdits) != 1 ||
						current.guessSheet(date, current.Guesses).CanUndo != canUndo {
						t.Fatal("lista ou histórico divergente após a ação", current.Guesses)
					}
				}
			}
			blocked := filepath.Join(s.dir, "estudio.json.tmp")
			if err := os.Mkdir(blocked, 0700); err != nil {
				t.Fatal(err)
			}
			if w := scheduleRequest(s, now.Add(time.Minute), action); w.Code != 409 {
				t.Fatal("gravação bloqueada foi aceita", w.Code)
			}
			check(before, true)
			if err := os.Remove(blocked); err != nil {
				t.Fatal(err)
			}
			retry := now.Add(2 * time.Minute)
			if w := scheduleRequest(s, retry, action); w.Code != 200 {
				t.Fatal("não foi possível repetir a ação", w.Code, w.Body)
			}
			if op == "guess" {
				added := action.Guess
				added.Day, added.ID, added.PlacedAt = date, retry.UnixMilli(), retry.UnixMilli()
				if w := scheduleRequest(s, retry, action); w.Code != 409 {
					t.Fatal("o palpite duplicado foi aceito", w.Code)
				}
				check(append(before, added), false)
			} else {
				if w := scheduleRequest(s, retry, action); w.Code != 200 {
					t.Fatal("a remoção repetida deveria ser inofensiva", w.Code)
				}
				check([]Guess{before[0], before[2]}, false)
			}
		})
	}
}

func TestPalpitesConferemPrimeiraPublicacaoEDistinguemTardios(t *testing.T) {
	s := &Studio{Data: defaults(), dir: t.TempDir()}
	now := time.Date(2026, 12, 26, 14, 0, 0, 0, zone)
	date := day(now)
	round := Slot{"PT", "14:20", date, "Canal", ""}
	rev := func() string { return s.guessSheet(date, guessesForDay(s.Guesses, date)).Revision }
	if err := s.saveGuessSheet(date, "PT 0001", rev(), now); err != nil {
		t.Fatal(err)
	}
	early := Result{Slot: round, Prize: 7, Number: "507", Origin: "OCR"}
	if _, err := s.recordPrize(early, now.Add(time.Minute), false, true); err != nil {
		t.Fatal(err)
	}
	if err := s.saveGuessSheet(date, "PT 0001\nPT 01", rev(), now.Add(2*time.Minute)); err != nil {
		t.Fatal(err)
	}
	if _, err := s.recordPrize(Result{Slot: round, Prize: 1, Number: "0001", Origin: "OCR"}, now.Add(3*time.Minute), false, true); err != nil {
		t.Fatal(err)
	}
	early.Number = "508"
	if _, err := s.recordPrize(early, now.Add(4*time.Minute), true, true); err != nil {
		t.Fatal(err)
	}
	got := s.state(now.Add(4 * time.Minute))
	if len(got.Hits) != 1 || !got.Hits[0].Bingo || got.Hits[0].Guess.Value != "0001" ||
		len(got.LateHits) != 1 || got.LateHits[0].Bingo || got.LateHits[0].Guess.Value != "01" {
		t.Fatal("o primeiro resultado publicado precisa fechar o BINGO da rodada", got.Hits, got.LateHits)
	}
}

func TestArquivoTXTDePalpitesUsaAsMesmasRegrasDaLista(t *testing.T) {
	s := &Studio{Data: defaults(), address: "127.0.0.1:18863"}
	req := httptest.NewRequest("POST", "http://"+s.address+"/api/palpites/ler", strings.NewReader("Minha lista\n0784\nGrupo 22\n0784\n"))
	req.Header.Set("Origin", "http://"+s.address)
	rec := httptest.NewRecorder()
	s.routes().ServeHTTP(rec, req)
	var got struct {
		Text           string
		Count, Ignored int
	}
	if rec.Code != 200 || json.Unmarshal(rec.Body.Bytes(), &got) != nil ||
		got.Text != "0784\nGrupo 22" || got.Count != 2 || got.Ignored != 0 {
		t.Fatalf("importação TXT: %d %s", rec.Code, rec.Body.String())
	}
	if len(s.Guesses) != 0 {
		t.Fatal("a importação precisa passar pela revisão da lista para persistir")
	}
}
