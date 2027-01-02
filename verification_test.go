package main

import (
	"encoding/json"
	"net/http/httptest"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"time"
)

func verificationFixture(a Slot) []Result {
	out := []Result{}
	for i, n := range []string{"1234", "2345", "3456", "4567", "5678", "7280", "893"} {
		out = append(out, Result{Slot: a, Prize: i + 1, Number: n, Group: group(n), Origin: "OCR"})
	}
	return out
}

func TestVerificacaoAusentesPrazoEDuplas(t *testing.T) {
	now := time.Date(2026, 12, 26, 14, 34, 0, 0, zone)
	rio := Slot{"PT", "14:20", day(now), "Canal", ""}
	look := Slot{"LOOK 14", "14:25", day(now), "Canal", ""}
	future := Slot{"PTV", "16:20", day(now), "Canal", ""}
	federal := Slot{"FEDERAL", "14:20", day(now), "Canal", ""}
	rows := verificationFixture(rio)
	d := verifyResultDay(now, day(now), []Slot{rio, look, future, federal}, rows)
	if d.Missing != 0 || d.Due != 0 || len(d.Pairs) != 1 || d.Pairs[0].Rio != "PT" {
		t.Fatal("antes da tolerância", d)
	}
	d = verifyResultDay(now.Add(6*time.Minute), day(now), []Slot{rio, look, future}, rows)
	if d.Due != 2 || d.Complete != 1 || d.Missing != 7 || d.State != "Atenção" || d.Pairs[0].State != "Incompleta" {
		t.Fatal("dupla incompleta", d)
	}
	lookRows := verificationFixture(look)
	lookRows[4].Origin = "LOOK · Fácil"
	lookRows[5].Origin = "LOOK · Fácil"
	rows = append(rows, lookRows...)
	d = verifyResultDay(now.Add(6*time.Minute), day(now), []Slot{rio, look, future}, rows)
	if d.Complete != 2 || d.Missing != 0 || d.Pairs[0].State != "Completa" || len(d.Issues) != 0 {
		t.Fatal("dupla completa", d)
	}
	if d.OCRCount != 12 || d.Pairs[0].RioOCR != 7 || d.Pairs[0].LookOCR != 5 {
		t.Fatal("publicações de portal contadas como OCR", d)
	}
}

func TestVerificacaoEstimativaEPosicoes(t *testing.T) {
	now := time.Date(2026, 12, 26, 15, 0, 0, 0, zone)
	slot := Slot{"LOOK 14", "14:20", day(now), "Estimativa · grade LOOK", ""}
	rows := verificationFixture(slot)
	rows = append(rows[:5], rows[6:]...)
	d := verifyResultDay(now, day(now), []Slot{slot}, rows)
	if d.Missing != 0 || d.EstimatedMissing != 1 || d.State != "Conferir estimativas" || !slices.Equal(d.Slots[0].Missing, []int{6}) || len(d.Issues) != 0 {
		t.Fatal(d)
	}
	rows = append(rows, rows[0])
	rows[1].Group = 25
	d = verifyResultDay(now, day(now), []Slot{slot}, rows)
	if len(d.Issues) != 2 || d.Slots[0].Count != 6 || d.State != "Atenção" {
		t.Fatal("duplicata não completa posição ausente", d)
	}
}

func TestVerificacaoDistingueEstimativaNaDupla(t *testing.T) {
	now := time.Date(2027, 1, 2, 8, 15, 0, 0, zone)
	yesterday := day(now.AddDate(0, 0, -1))
	rio := Slot{"PT", "14:20", yesterday, "Estimativa · histórico", ""}
	look := Slot{"LOOK 14", "14:23", yesterday, "Canal", ""}
	schedule := []Slot{rio, look}
	rows := verificationFixture(look)
	d := verifyResultDay(now, yesterday, schedule, rows)
	if len(d.Pairs) != 1 || d.Pairs[0].State != "Conferir estimativas" || d.Missing != 0 || d.EstimatedMissing != 7 {
		t.Fatal("faltas apenas na rodada estimada", d)
	}
	d = verifyResultDay(now, yesterday, schedule, rows[:6])
	if len(d.Pairs) != 1 || d.Pairs[0].State != "Incompleta" || d.Missing != 1 || d.EstimatedMissing != 7 {
		t.Fatal("falta em rodada confirmada", d)
	}
	d = verifyResultDay(now, yesterday, schedule, append(rows, verificationFixture(rio)...))
	if len(d.Pairs) != 1 || d.Pairs[0].State != "Completa" || d.Missing != 0 || d.EstimatedMissing != 0 {
		t.Fatal("duas rodadas completas", d)
	}
}

func TestVerificacaoSextoNaoInventaResultado(t *testing.T) {
	now := time.Date(2026, 12, 26, 15, 0, 0, 0, zone)
	slot := Slot{"PPT", "09:20", day(now), "Canal", ""}
	rows := verificationFixture(slot)
	rows[5].Number = "1234"
	rows[5].Group = group("1234")
	d := verifyResultDay(now, day(now), []Slot{slot}, rows)
	if len(d.Issues) != 1 || d.Issues[0].Kind != "sexto" || rows[5].Number != "1234" {
		t.Fatal(d)
	}
}

func TestVerificacaoSetimoApenasConfereOQueFoiLido(t *testing.T) {
	now := time.Date(2026, 12, 28, 12, 0, 0, 0, zone)
	for _, name := range []string{"PTM", "LOOK 11", "FEDERAL"} {
		slot := Slot{name, "11:20", day(now), "Canal", ""}
		rows := verificationFixture(slot)
		rows[6].Number = "115"
		rows[6].Group = group("115")
		d := verifyResultDay(now, day(now), []Slot{slot}, rows)
		if name == "FEDERAL" {
			if len(d.Issues) != 0 {
				t.Fatal("regra aplicada na Federal", d.Issues)
			}
		} else if len(d.Issues) != 1 || d.Issues[0].Kind != "setimo" || rows[6].Number != "115" {
			t.Fatal(d.Issues)
		}
		for _, partial := range [][]Result{rows[:6], {rows[0], rows[6]}} {
			d = verifyResultDay(now, day(now), []Slot{slot}, partial)
			if len(d.Issues) != 0 || d.Slots[0].Count != len(partial) {
				t.Fatal("posição inferida ou divergência sem leitura completa", d)
			}
		}
	}
}

func TestVerificacaoPersistenciaViradaERegressoes(t *testing.T) {
	now := time.Date(2026, 12, 26, 15, 0, 0, 0, zone)
	slot := Slot{"PT", "14:20", day(now), "Canal", ""}
	s := &Studio{dir: t.TempDir(), Data: Data{Schedule: []Slot{slot}, Results: verificationFixture(slot)}}
	path := filepath.Join(s.dir, "guardian-resultados.json")
	s.verification.load(path)
	before, _ := json.Marshal(s.Data)
	s.verifyResults(now)
	after, _ := json.Marshal(s.Data)
	if string(before) != string(after) {
		t.Fatal("a conferência alterou o perfil")
	}
	restarted := &Studio{dir: s.dir, Data: s.Data, address: "127.0.0.1:18863"}
	restarted.verification.load(path)
	restarted.Results = slices.Clone(s.Results)
	restarted.Results[0].Number = "9999"
	restarted.Results[0].Group = group("9999")
	restarted.Results[2].Origin = "Rio · Certo"
	restarted.Results = restarted.Results[:6]
	report := restarted.verifyResults(now.AddDate(0, 0, 1))
	yesterday := report.Days[1]
	if yesterday.Day != day(now) || yesterday.OCRCount != 5 || len(yesterday.Changes) != 3 ||
		!slices.ContainsFunc(yesterday.Changes, func(issue verificationIssue) bool {
			return issue.Kind == "origem" && issue.Prize == 3
		}) {
		t.Fatal("virada/reabertura", yesterday)
	}
	report = restarted.verifyResults(now.AddDate(0, 0, 1).Add(time.Minute))
	if len(report.Days[1].Changes) != 3 {
		t.Fatal("eventos repetidos", report)
	}
	body, _ := os.ReadFile(path)
	if strings.Contains(string(body), "Settings") || strings.Contains(string(body), "Guesses") || strings.Contains(string(body), "password") {
		t.Fatal("dados desnecessários no relatório")
	}
	request := httptest.NewRequest("GET", "http://"+restarted.address+"/api/guardian/resultados", nil)
	response := httptest.NewRecorder()
	restarted.routes().ServeHTTP(response, request)
	if response.Code != 200 || !strings.Contains(response.Body.String(), "removido") {
		t.Fatal(response.Body.String())
	}
}

func TestVerificacaoRegistraCorrecaoEPerdaDeOrigemOCR(t *testing.T) {
	now := time.Date(2026, 12, 31, 8, 0, 0, 0, zone)
	slot := Slot{"LOOK 07", "07:20", day(now), "Canal", ""}
	rows := verificationFixture(slot)
	rows[5].Number = "7281"
	rows[5].Group = group(rows[5].Number)
	s := &Studio{dir: t.TempDir(), Data: Data{Schedule: []Slot{slot}, Results: rows}}
	s.verifyResults(now)
	later := now.Add(time.Minute)
	corrected := Result{Slot: slot, Prize: 6, Number: "7280", Origin: "Conferência manual"}
	if changed, err := s.record(corrected, later, true); err != nil || !changed {
		t.Fatal("correção não registrada", err)
	}
	report := s.verifyResults(later).Days[0]
	if report.State != "Atenção" || len(report.Issues) != 0 || report.Missing != 0 || report.OCRCount != 6 {
		t.Fatal("a conferência precisa sinalizar a mudança mesmo com a rodada completa", report)
	}
	changes := report.Changes
	if len(changes) != 2 || changes[0].Kind != "alterado" || changes[1].Kind != "origem" ||
		changes[0].Prize != 6 || changes[1].Prize != 6 {
		t.Fatal("a correção e a perda da origem OCR precisam ser registradas", changes)
	}
	restarted := &Studio{dir: s.dir, Data: s.Data}
	restarted.verification.load(filepath.Join(s.dir, "guardian-resultados.json"))
	check := restarted.verifyResults(later.Add(time.Minute)).Days[0]
	if len(check.Changes) != 2 || check.State != "Atenção" {
		t.Fatal("registros perdidos ou repetidos após reiniciar", check)
	}
}

func TestVerificacaoPreservaHistoricoCorrompido(t *testing.T) {
	s := &Studio{dir: t.TempDir()}
	path := filepath.Join(s.dir, "guardian-resultados.json")
	os.WriteFile(path, []byte("arquivo interrompido"), 0600)
	s.verification.load(path)
	r := s.verifyResults(time.Now())
	data, _ := os.ReadFile(path)
	if r.StorageError == "" || string(data) != "arquivo interrompido" {
		t.Fatal(r, string(data))
	}
}
