package main

import (
	"bytes"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"net/http/httptest"
	"slices"
	"strings"
	"testing"
	"time"
)

func TestPalpitesDaReferenciaReconheceModalidadesEDestinos(t *testing.T) {
	now := time.Date(2026, 12, 28, 8, 0, 0, 0, zone)
	s := &Studio{Data: defaults()}
	for _, tc := range []struct{ text, kind, value, slot, game, clock string }{
		{"0784", "Milhar", "0784", "", "", ""},
		{"G. 22", "Grupo", "22", "", "", ""},
		{"Jacaré", "Grupo", "15", "", "", ""},
		{"05 + 22", "Dupla de dezenas", "05-22", "", "", ""},
		{"02 × 25 × 04", "Terno de dezenas", "02-04-25", "", "", ""},
		{"Dupla de passe 22-02", "Dupla de passe", "02-22", "", "", ""},
		{"TG 25, 2, 7", "Terno de grupos", "02-07-25", "", "", ""},
		{"LOOK 09:20 6307", "Milhar", "6307", "LOOK 09", "", ""},
		{"PT 0784", "Milhar", "0784", "PT", "", ""},
		{"PT\n0784", "Milhar", "0784", "PT", "", ""},
		{"RIO\nDezenas\n22", "Dezena", "22", "", "RIO", ""},
		{"LOOK 13h\nG22", "Grupo", "22", "", "LOOK", "13:00"},
		{"09:20 087", "Centena", "087", "", "", "09:20"},
		{"FEDERAL grupo 8", "Grupo", "08", "", "FEDERAL", ""},
	} {
		t.Run(tc.text, func(t *testing.T) {
			got, err := interpretGuessText(tc.text, s.agenda(now), day(now))
			if err != nil || len(got.Items) != 1 {
				t.Fatal(got, err)
			}
			g := got.Items[0]
			if g.Kind != tc.kind || g.Value != tc.value || g.Slot != tc.slot || g.Game != tc.game || g.Time != tc.clock {
				t.Fatal(g)
			}
			roundTrip, err := interpretGuessText(formatGuessLines(got.Items), s.agenda(now), day(now))
			if err != nil || !slices.Equal(got.Items, roundTrip.Items) {
				t.Fatal("a lista mudou ao reabrir", got, roundTrip, err)
			}
		})
	}
	text := "Roteiro do dia 28/12/2026\nHoje é dia de transmissão.\nPIX 1234\nTelefone (11) 99999-1234\n\nMilhar e centena 0784\nRIO e LOOK Grupo 22\n\nCentenas\n087 123\n\n22\n0784\nEssa edição tem 9876 espectadores\nDupla 02-02\nTerno de grupos 01-02-26\nLOOK 09:20 11:20 9999"
	got, err := interpretGuessText(text, s.agenda(now), day(now))
	if err != nil || len(got.Items) != 7 || got.Duplicates != 1 || !slices.Equal(got.Ignored, []int{15, 16, 17}) {
		t.Fatal(got, err)
	}
	if got.Items[1].Kind != "Centena" || got.Items[1].Value != "784" || got.Items[2].Game != "RIO" || got.Items[3].Game != "LOOK" || got.Items[6].Kind != "Dezena" {
		t.Fatal(got.Items)
	}
}

func TestPalpitesPreservaListaMesclaJanelasERestauraHistorico(t *testing.T) {
	s := &Studio{Data: defaults(), dir: t.TempDir()}
	now := time.Date(2026, 12, 28, 8, 0, 0, 0, zone)
	date := day(now)
	rev := func() string { return guessRevision(date, guessesForDay(s.Guesses, date)) }
	if err := s.saveGuessSheet(date, "0784\nGrupo 22", rev(), now); err != nil {
		t.Fatal(err)
	}
	base := slices.Clone(s.Guesses)
	first := rev()
	if err := s.saveGuessSheet(date, "0784\nGrupo 22\nDezena 02", rev(), now.Add(time.Minute)); err != nil {
		t.Fatal(err)
	}
	if err := s.saveGuessSheetMerged(date, "0784\nGrupo 22\nLOOK 087", first, base, now.Add(2*time.Minute)); err != nil {
		t.Fatal(err)
	}
	if len(s.Guesses) != 4 || s.Guesses[0] != base[0] || s.Guesses[1] != base[1] || !s.guessNotice.Merged {
		t.Fatal(s.Guesses)
	}
	// An edit typed while the merged response was in flight may remove its own
	// newly added item; it must still preserve the other window's addition.
	sheet := s.guessSheet(date, s.Guesses)
	if err := s.saveGuessSheetMerged(date, "0784\nGrupo 22\nLOOK 999", sheet.MergeRevision, sheet.MergeBase, now.Add(3*time.Minute)); err != nil {
		t.Fatal(err)
	}
	if len(s.Guesses) != 4 || slices.ContainsFunc(s.Guesses, func(g Guess) bool { return g.Value == "087" }) || !slices.ContainsFunc(s.Guesses, func(g Guess) bool { return g.Value == "02" }) {
		t.Fatal(s.Guesses)
	}
	before := slices.Clone(s.Guesses)
	if err := s.saveGuessSheet(date, "Aguardando nova lista", rev(), now); err == nil || !slices.Equal(before, s.Guesses) {
		t.Fatal("texto sem palpites apagou os anteriores", err)
	}
	if err := s.restoreGuessSheet(date, rev(), first, now.Add(4*time.Minute)); err != nil {
		t.Fatal(err)
	}
	if !slices.Equal(s.Guesses, base) {
		t.Fatal("restaurar deve manter os itens que já estavam ativos", s.Guesses)
	}
	if err := s.saveGuessSheet(date, "", rev(), now.Add(5*time.Minute)); err != nil {
		t.Fatal(err)
	}
	if err := s.restoreGuessSheet(date, rev(), first, now.Add(6*time.Minute)); err != nil {
		t.Fatal(err)
	}
	if len(s.Guesses) != 2 || s.Guesses[0].PlacedAt != now.Add(6*time.Minute).UnixMilli() || s.Guesses[0].ID == base[0].ID {
		t.Fatal("restaurar histórico não pode retroagir o cadastro", s.Guesses)
	}
	loaded := &Studio{dir: s.dir}
	if err := loaded.load(); err != nil || !slices.Equal(loaded.Guesses, s.Guesses) || len(loaded.GuessEdits) == 0 {
		t.Fatal("a aba não persistiu no mesmo perfil", err)
	}
}

func TestPalpitesCombinadosConferemSomenteRodadaCompletaDoPalpite(t *testing.T) {
	now := time.Date(2026, 12, 28, 8, 0, 0, 0, zone)
	s := &Studio{Data: defaults(), dir: t.TempDir()}
	date := day(now)
	if err := s.saveGuessSheet(date, "RIO Dupla 01-22\nLOOK Dupla 01-22\nTG 01-06-25\nGrupo 06\nFEDERAL Dupla 01-22", guessRevision(date, nil), now); err != nil {
		t.Fatal(err)
	}
	pt := Slot{"PT", "14:20", date, "", ""}
	for i, number := range []string{"0001", "0022", "0100"} {
		s.Results = append(s.Results, Result{Slot: pt, Prize: i + 1, Number: number, Group: group(number), At: now.Add(time.Minute).UnixMilli()})
	}
	// The same parts in different rounds do not form a combination.
	s.Results = append(s.Results, Result{Slot: Slot{"LOOK 14", "14:20", date, "", ""}, Prize: 1, Number: "0001", Group: 1, At: now.Add(time.Minute).UnixMilli()})
	s.Results = append(s.Results, Result{Slot: Slot{"LOOK 16", "16:20", date, "", ""}, Prize: 2, Number: "0022", Group: 6, At: now.Add(time.Minute).UnixMilli()})
	// Federal positions 6/7 do not count in this tab's 1–5 rule.
	s.Results = append(s.Results, Result{Slot: Slot{"FEDERAL", "20:00", date, "", ""}, Prize: 1, Number: "00001", Group: 1, At: now.Add(time.Minute).UnixMilli()})
	s.Results = append(s.Results, Result{Slot: Slot{"FEDERAL", "20:00", date, "", ""}, Prize: 6, Number: "00022", Group: 6, At: now.Add(time.Minute).UnixMilli()})
	z := s.state(now.Add(2 * time.Minute))
	if len(z.Hits) != 2 || slices.ContainsFunc(z.Hits, func(h Hit) bool { return !h.Bingo || h.Result.Prize != 1 || h.Result.Name != "PT" }) {
		t.Fatal(z.Hits)
	}
	// Late combinations must be identified without BINGO.
	s.Guesses[0].PlacedAt = now.Add(2 * time.Minute).UnixMilli()
	z = s.state(now.Add(3 * time.Minute))
	if len(z.LateHits) != 1 || z.LateHits[0].Bingo || len(z.Hits) != 1 {
		t.Fatal(z.Hits, z.LateHits)
	}
}

func TestPalpitesArquivoLOOKNaoAtribuiBingoRetroativo(t *testing.T) {
	now := time.Date(2027, 1, 1, 1, 0, 0, 0, zone)
	s := &Studio{Data: defaults(), dir: t.TempDir()}
	batch := lookArchiveFixture(now)
	round := batch[0].Slot
	if err := s.saveGuessSheet(round.Day, "1234\nDupla 34-45", guessRevision(round.Day, nil), round.start().Add(-time.Minute)); err != nil {
		t.Fatal(err)
	}
	if changed, err := s.archiveLook(batch, now); !changed || err != nil {
		t.Fatal(err)
	}
	z := s.state(round.start().Add(time.Minute))
	if len(z.Hits) != 2 || len(z.LateHits) != 0 || slices.ContainsFunc(z.Hits, func(h Hit) bool { return h.Bingo }) {
		t.Fatal("a recuperação deve preservar os acertos sem conceder BINGO", z.Hits, z.LateHits)
	}
}

func TestPalpitesArquivoDoCanalNaoCompletaBingo(t *testing.T) {
	round := Slot{"PT", "14:20", "2026-12-28", "Canal", ""}
	s := &Studio{Data: defaults(), dir: t.TempDir()}
	if err := s.saveGuessSheet(round.Day, "0001\nDupla 01-22", guessRevision(round.Day, nil), round.start().Add(-time.Minute)); err != nil {
		t.Fatal(err)
	}
	at := round.start().UnixMilli()
	s.Results = []Result{
		{Slot: round, Prize: 2, Number: "0022", Group: 6, Origin: "Arquivo do canal", At: at},
		{Slot: round, Prize: 1, Number: "0001", Group: 1, Origin: "Arquivo do canal", At: at + 1},
	}
	z := s.state(round.start().Add(time.Minute))
	if len(z.Hits) != 2 || z.Hits[0].Bingo || z.Hits[1].Bingo {
		t.Fatal("o arquivo do canal gerou BINGO", z.Hits)
	}
	s.Results[1].Origin = "OCR"
	z = s.state(round.start().Add(time.Minute))
	if len(z.Hits) != 2 || !z.Hits[0].Bingo || z.Hits[1].Bingo ||
		len(z.Hits[0].Prizes) != 0 || !slices.Equal(z.Hits[1].Prizes, []int{1, 2}) {
		t.Fatal("a dupla depende da gravação, mas a milhar foi publicada na live", z.Hits)
	}
	data, err := json.Marshal(z.Hits)
	if err != nil || bytes.Count(data, []byte(`"Prizes"`)) != 1 || !bytes.Contains(data, []byte(`"Prizes":[1,2]`)) {
		t.Fatal("a API deve incluir as posições somente para a combinação", err, string(data))
	}
	s.Results = append(s.Results, Result{Slot: round, Prize: 3, Number: "1222", Group: 6, Origin: "OCR", At: at + 2})
	for range 2 {
		z = s.state(round.start().Add(time.Minute))
		if len(z.Hits) != 2 || !z.Hits[1].Bingo || !slices.Equal(z.Hits[1].Prizes, []int{1, 3}) {
			t.Fatal("a repetição no arquivo ocultou a publicação da live", z.Hits)
		}
		slices.Reverse(s.Results)
	}
}

func TestPalpitesCombinadosPosicoesEPrimeiraPublicacao(t *testing.T) {
	round := Slot{"LOOK 14", "14:20", "2026-12-28", "Canal", ""}
	at := round.start().UnixMilli()
	s := &Studio{Data: defaults(), dir: t.TempDir()}
	s.Guesses = []Guess{
		{Day: round.Day, ID: at + 1, PlacedAt: at - 1, Kind: "Terno de grupos", Value: "01-06-25"},
		{Day: round.Day, ID: at, Kind: "Dupla de dezenas", Value: "01-22"},
		{Day: round.Day, ID: at - 1, Kind: "Dupla de passe", Value: "01-25"},
	}
	// O primeiro resultado publicado foi corrigido e não participa dos palpites.
	s.Results = []Result{
		{Slot: round, Prize: 2, Number: "0050", Group: 13, At: at + 6, FirstAt: at},
		{Slot: round, Prize: 5, Number: "0201", Group: 1, At: at + 1},
		{Slot: round, Prize: 4, Number: "0100", Group: 25, At: at + 2},
		{Slot: round, Prize: 3, Number: "0001", Group: 1, At: at + 3},
		{Slot: round, Prize: 1, Number: "0022", Group: 6, At: at + 4},
	}
	for range 2 {
		z := s.state(round.start().Add(time.Minute))
		if len(z.Hits) != 2 || len(z.LateHits) != 1 {
			t.Fatal("o cadastro na primeira publicação já é tardio", z.Hits, z.LateHits)
		}
		terno, passe, dupla := z.Hits[0], z.Hits[1], z.LateHits[0]
		if !terno.Bingo || terno.Result.Prize != 1 || !slices.Equal(terno.Prizes, []int{1, 3, 4}) ||
			passe.Bingo || passe.Result.Prize != 3 || !slices.Equal(passe.Prizes, []int{3, 4}) ||
			dupla.Bingo || dupla.Result.Prize != 1 || !slices.Equal(dupla.Prizes, []int{1, 3}) {
			t.Fatal("as posições precisam refletir a combinação independentemente da ordem de leitura", z.Hits, z.LateHits)
		}
		slices.Reverse(s.Results)
	}
}

func TestPalpitesLimitesEImportacaoUTF16(t *testing.T) {
	now := time.Date(2026, 12, 28, 8, 0, 0, 0, zone)
	s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863"}
	lines := []string{}
	for i := 0; i < 500; i++ {
		lines = append(lines, fmt.Sprintf("%04d", i))
	}
	text := strings.Join(lines, "\n")
	if err := s.saveGuessSheet(day(now), text, guessRevision(day(now), nil), now); err != nil {
		t.Fatal(err)
	}
	before := slices.Clone(s.Guesses)
	if err := s.saveGuessSheet(day(now), text+"\n9999", guessRevision(day(now), s.Guesses), now); err == nil || !slices.Equal(before, s.Guesses) {
		t.Fatal("limite de 500 não preservou a lista", err)
	}
	if _, err := interpretGuessText(strings.Repeat("á", 50001), nil, day(now)); err == nil {
		t.Fatal("limite de caracteres não foi aplicado")
	}
	file := []byte{0xff, 0xfe}
	for _, c := range "Dezenas\n02 + 22\n087" {
		file = append(file, byte(c), 0)
	}
	req := httptest.NewRequest("POST", "http://"+s.address+"/api/palpites/ler", bytes.NewReader(file))
	req.Header.Set("Origin", "http://"+s.address)
	rec := httptest.NewRecorder()
	s.routes().ServeHTTP(rec, req)
	var out struct {
		Count int
		Text  string
	}
	if rec.Code != 200 || json.Unmarshal(rec.Body.Bytes(), &out) != nil || out.Count != 2 || out.Text != "02\n22" {
		t.Fatal(rec.Code, rec.Body.String())
	}
	if !slices.Equal(s.Guesses, before) {
		t.Fatal("ler arquivo alterou a lista sem salvamento")
	}
}

func TestImportacaoWebPAceitaFotoValidaSemIniciarOutroMotor(t *testing.T) {
	s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863"}
	photo, err := base64.StdEncoding.DecodeString("UklGRh4AAABXRUJQVlA4TBEAAAAvAkAAAAfQ//73v/+BiOh/AAA=")
	if err != nil {
		t.Fatal(err)
	}
	req := httptest.NewRequest("POST", "http://"+s.address+"/api/palpites/ler", bytes.NewReader(photo))
	req.Header.Set("Origin", "http://"+s.address)
	rec := httptest.NewRecorder()
	s.routes().ServeHTTP(rec, req)
	if rec.Code != 503 || !strings.Contains(rec.Body.String(), "motor de leitura") {
		t.Fatal("WebP válido foi recusado antes do motor local", rec.Code, rec.Body.String())
	}
	if len(s.Guesses) != 0 {
		t.Fatal("a leitura adicionou palpites")
	}
}
