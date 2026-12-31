package main

import (
	"encoding/json"
	"errors"
	"net/http/httptest"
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

func TestCorrecaoPreservaCorteDeResultadoSemTimestamp(t *testing.T) {
	s := &Studio{Data: defaults(), dir: t.TempDir()}
	slot := Slot{"PT", "14:20", "2026-12-29", "Manual", ""}
	start := slot.start()
	// Perfis antigos podem ter a posição publicada sem At nem FirstAt.
	s.Results = []Result{{Slot: slot, Prize: 1, Number: "0001", Group: 1}}
	if err := s.guess(Guess{Kind: "Dezena", Value: "02"}, start.Add(-time.Minute)); err != nil {
		t.Fatal(err)
	}
	if err := s.guess(Guess{Kind: "Milhar", Value: "0002"}, start); err != nil {
		t.Fatal(err)
	}
	if err := s.guess(Guess{Kind: "Dupla de dezenas", Value: "02-04"}, start.Add(time.Minute)); err != nil {
		t.Fatal(err)
	}
	updated := slot
	updated.Time = "14:22"
	if _, err := s.record(Result{Slot: updated, Prize: 1, Number: "0002"}, start.Add(3*time.Minute), true); err != nil {
		t.Fatal(err)
	}
	if _, err := s.record(Result{Slot: updated, Prize: 2, Number: "0004"}, start.Add(4*time.Minute), false); err != nil {
		t.Fatal(err)
	}
	z := s.state(start.Add(5 * time.Minute))
	if len(z.Hits) != 1 || !z.Hits[0].Bingo || z.Hits[0].Guess.Kind != "Dezena" ||
		len(z.LateHits) != 2 || z.LateHits[0].Bingo || z.LateHits[1].Bingo ||
		s.Results[0].FirstAt != start.UnixMilli() {
		t.Fatal("a correção mudou o horário limite dos palpites", z.Hits, z.LateHits)
	}
}

func TestNovaPublicacaoUsaRelogioDaCentral(t *testing.T) {
	s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863"}
	slot := Slot{"PT", "14:20", "2026-12-29", "Manual", ""}
	start := slot.start()
	postAt(t, s, start, "action", Action{Op: "result", Focus: slot.key(),
		Result: Result{Prize: 1, Number: "0001", FirstAt: start.Add(time.Hour).UnixMilli()}}, 200)
	if err := s.guess(Guess{Kind: "Milhar", Value: "0001"}, start.Add(time.Minute)); err != nil {
		t.Fatal(err)
	}
	z := s.state(start.Add(2 * time.Minute))
	if len(z.Hits) != 0 || len(z.LateHits) != 1 || z.LateHits[0].Bingo {
		t.Fatal("um horário do formulário adiou a primeira publicação", z.Hits, z.LateHits)
	}
}

func TestConferenciaDeArquivoLookNaoGeraBingoRetroativo(t *testing.T) {
	s := &Studio{Data: defaults(), dir: t.TempDir()}
	now := time.Date(2026, 12, 31, 4, 0, 0, 0, zone)
	batch := lookArchiveFixture(now)
	start := batch[0].start()
	if err := s.saveGuessSheet(day(start), "1234\nDupla 34-45", guessRevision(day(start), nil), start.Add(-time.Hour)); err != nil {
		t.Fatal(err)
	}
	if _, err := s.archiveLook(batch, now); err != nil {
		t.Fatal(err)
	}
	z := s.state(start.Add(time.Minute))
	if len(z.Hits) != 2 || z.Hits[0].Bingo || z.Hits[1].Bingo || len(z.LateHits) != 0 {
		t.Fatal("a conferência do arquivo deve mostrar apenas os acertos", z.Hits, z.LateHits)
	}
}

func TestCombinacaoIndicaMenorPosicaoPorDezena(t *testing.T) {
	s := &Studio{Data: defaults(), dir: t.TempDir()}
	slot := Slot{"PT", "14:20", "2026-12-29", "Manual", ""}
	start := slot.start()
	if err := s.saveGuessSheet(slot.Day, "2702\nTerno 01-02-03", guessRevision(slot.Day, nil), start.Add(-time.Minute)); err != nil {
		t.Fatal(err)
	}
	// As dezenas 01 e 03 aparecem primeiro no 4º e 5º prêmios.
	numbers := []string{"2702", "0001", "0003", "9901", "9803"}
	for _, prize := range []int{4, 5, 2, 3, 1} {
		if _, err := s.record(Result{Slot: slot, Prize: prize, Number: numbers[prize-1]}, start, false); err != nil {
			t.Fatal(err)
		}
	}
	if err := s.guess(Guess{Kind: "Dupla de dezenas", Value: "01-03"}, start.Add(time.Minute)); err != nil {
		t.Fatal(err)
	}
	z := s.state(start.Add(2 * time.Minute))
	if len(z.Hits) != 2 || z.Hits[0].Prizes != nil || !z.Hits[1].Bingo || z.Hits[1].Result.Prize != 1 ||
		!slices.Equal(z.Hits[1].Prizes, []int{1, 2, 3}) || len(z.LateHits) != 1 || z.LateHits[0].Bingo ||
		z.LateHits[0].Result.Prize != 2 || !slices.Equal(z.LateHits[0].Prizes, []int{2, 3}) {
		t.Fatal("posições escolhidas para os acertos", z.Hits, z.LateHits)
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
