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

func TestPreviewValidatesChangedAndExpiredFrames(t *testing.T) {
	s := &Studio{dir: t.TempDir(), address: "127.0.0.1:18863", captureID: "ensaio"}
	path := s.previewPath()
	if err := os.MkdirAll(filepath.Dir(path), 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, []byte("quadro"), 0600); err != nil {
		t.Fatal(err)
	}
	router := s.routes()
	frame := func(tag string) *httptest.ResponseRecorder {
		request := httptest.NewRequest("GET", "http://"+s.address+"/frame.jpg?captura="+s.captureID, nil)
		request.Header.Set("If-None-Match", tag)
		w := httptest.NewRecorder()
		router.ServeHTTP(w, request)
		return w
	}
	initial := frame("")
	tag := initial.Header().Get("ETag")
	if initial.Code != 200 || tag == "" || initial.Body.String() != "quadro" {
		t.Fatal("quadro atual sem validação", initial.Code, tag, initial.Body)
	}
	if same := frame(tag); same.Code != 304 || same.Body.Len() != 0 {
		t.Fatal("quadro inalterado foi transferido novamente", same.Code, same.Body)
	}
	if err := os.WriteFile(path, []byte("outro quadro"), 0600); err != nil {
		t.Fatal(err)
	}
	if next := frame(tag); next.Code != 200 || next.Body.String() != "outro quadro" {
		t.Fatal("quadro atualizado não foi servido", next.Code, next.Body)
	}
	old := time.Now().Add(-11 * time.Second)
	if err := os.Chtimes(path, old, old); err != nil {
		t.Fatal(err)
	}
	if expired := frame(tag); expired.Code != 404 {
		t.Fatal("quadro vencido continua disponível", expired.Code)
	}
}

func TestLiveLabelTracksTheCurrentPreview(t *testing.T) {
	const label = "Ao vivo · PPT · " + handle + " · vídeo anunciado"
	const unavailable = "Prévia indisponível · aguardando novo quadro"
	// O relógio da reprise é histórico. A idade do arquivo segue o computador.
	now := time.Date(2026, 12, 23, 9, 20, 0, 0, zone)
	s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863",
		captureID: "captura", previewID: strings.Repeat("a", 32), mode: "auto",
		checked: now.Add(-5 * time.Minute).UnixMilli(),
		status:  map[string]string{"youtube": label, "reader": handle, "ocr": "PPT · 1/7"}}
	slot := Slot{"PPT", "09:20", day(now), "Canal · " + handle, "video"}
	s.liveRounds = []Slot{slot}
	s.Results = []Result{{Slot: slot, Prize: 1, Number: "0123", Origin: "OCR"}}
	router := s.routes()
	check := func(want string, code int, guardian string) {
		t.Helper()
		url := "http://" + s.address + "/frame.jpg?captura=" + s.captureID + "&previa=" + s.previewID
		w := httptest.NewRecorder()
		router.ServeHTTP(w, httptest.NewRequest("HEAD", url, nil))
		z := s.state(now)
		if got := z.Status["youtube"]; got != want || w.Code != code {
			t.Fatalf("canal %q (esperado %q), prévia HTTP %d (esperado %d)", got, want, w.Code, code)
		}
		if s.status["youtube"] != label || s.canUpdate() || z.Status["reader"] != handle ||
			z.PreviewID != s.previewID || z.Status["ocr"] != "PPT · 1/7" ||
			z.Focus == nil || *z.Focus != slot || !slices.Equal(z.Results, s.Results) {
			t.Fatal("a exibição da prévia alterou a sessão, o placar ou a proteção contra atualizações")
		}
		for _, c := range s.guardianSnapshot(now).Components {
			if c.Label == "YouTube" {
				if c.Detail != want || c.State != guardian {
					t.Fatal("Guardian divergente", c)
				}
				return
			}
		}
		t.Fatal("YouTube ausente do Guardian")
	}
	write := func(data string) {
		t.Helper()
		if err := os.WriteFile(s.previewPath(), []byte(data), 0600); err != nil {
			t.Fatal(err)
		}
	}
	if err := os.MkdirAll(filepath.Dir(s.previewPath()), 0700); err != nil {
		t.Fatal(err)
	}
	check(unavailable, 404, "Atenção")
	write("")
	check(unavailable, 404, "Atenção")
	write("primeiro quadro")
	check(label, 200, "Ativo")
	old := time.Now().Add(-11 * time.Second)
	if err := os.Chtimes(s.previewPath(), old, old); err != nil {
		t.Fatal(err)
	}
	check(unavailable, 404, "Atenção")
	write("quadro recuperado")
	check(label, 200, "Ativo")
	s.previewID = strings.Repeat("b", 32)
	check(unavailable, 404, "Atenção")
	write("nova sessão")
	check(label, 200, "Ativo")
	if err := os.Remove(s.previewPath()); err != nil {
		t.Fatal(err)
	}
	check(unavailable, 404, "Atenção")
	s.Settings.Running = false
	if s.state(now).Status["youtube"] != "Pausado" {
		t.Fatal("o aviso de queda ocultou a pausa")
	}
	s.Settings.Running = true
	s.status["youtube"] = "Buscando sinal da live novamente"
	if s.state(now).Status["youtube"] != s.status["youtube"] {
		t.Fatal("o aviso de queda ocultou a reconexão")
	}
}

func TestWorkerKeepsSceneAndResultsWithoutCalculatingDisplay(t *testing.T) {
	s := &Studio{Data: defaults(), mode: "auto", dir: t.TempDir()}
	primary := Slot{"PT", "14:20", "2026-12-23", "Canal", "abc"}
	pair := Slot{"LOOK 14", "14:20", primary.Day, "Canal", "abc"}
	s.liveRounds = []Slot{primary, pair}
	s.Results = []Result{{Slot: primary, Prize: 2, Number: "0194"}, {Slot: pair, Prize: 1, Number: "0100"}}
	now := primary.start().Add(-time.Hour)

	display := s.state(now)
	worker := s.snapshot(now, false)
	if worker.Focus == nil || worker.Pair == nil || display.Focus == nil || display.Pair == nil || worker.Scene != "resultados" ||
		worker.Stage != display.Stage || *worker.Focus != *display.Focus || *worker.Pair != *display.Pair ||
		!slices.Equal(worker.Schedule, display.Schedule) || !slices.Equal(worker.Results, display.Results) {
		t.Fatal("a resposta do motor divergiu da rodada exibida")
	}
	if worker.Delays != nil || len(display.Delays) == 0 {
		t.Fatal("o histórico deve ser calculado nas consultas do painel")
	}
}

func TestGrade(t *testing.T) {
	s := &Studio{Data: defaults(), mode: "auto"}
	a := Slot{"PPT", "09:20", "2026-12-23", "Canal", "abc"}
	s.slot(a)
	for _, tt := range []struct {
		d     time.Duration
		phase string
	}{{-10*time.Minute - time.Second, "Espera"}, {-10 * time.Minute, "Preparação"}, {0, "Apuração"}, {29 * time.Minute, "Apuração"}, {30 * time.Minute, "Espera"}} {
		if x := s.state(a.start().Add(tt.d)); x.Stage != tt.phase {
			t.Fatal(x.Stage, tt)
		}
	}
	s.slot(Slot{"PPT", "09:32", a.Day, "Manual", ""})
	if s.slot(a) {
		t.Fatal("precedência do ajuste")
	}
	found := false
	for _, slot := range s.agenda(a.start()) {
		if slot.Name == "PPT" && slot.Day == a.Day {
			found = slot.Time == "09:32" && slot.Source == "Manual"
		}
	}
	if !found {
		t.Fatal("PPT manual")
	}
	if x := s.state(a.start()); x.Focus == nil || x.Focus.Name != "LOOK 09" || x.Pair != nil {
		t.Fatal("LOOK independente", x.Focus, x.Pair)
	}
}
func TestBingo(t *testing.T) {
	s := &Studio{Data: defaults(), mode: "auto", dir: t.TempDir()}
	a := Slot{"PPT", "09:20", "2026-12-23", "Canal", "abc"}
	for _, g := range []Guess{{Kind: "Grupo", Value: "16"}, {Kind: "Grupo", Value: "25"}, {Kind: "Centena", Value: "100"}, {Kind: "Milhar", Value: "0100"}, {Kind: "Dezena", Value: "00"}} {
		if err := s.guess(g, a.start().Add(-time.Hour)); err != nil {
			t.Fatal(err)
		}
	}
	for i, n := range []string{"1764", "0100"} {
		r := Result{Slot: a, Prize: i + 1, Number: n}
		if ok, e := s.record(r, a.start(), false); e != nil || !ok {
			t.Fatal(e)
		}
		if ok, _ := s.record(r, a.start(), false); ok {
			t.Fatal("duplicado")
		}
	}
	s.guess(Guess{Kind: "Dezena", Value: "64"}, a.start().Add(time.Second))
	if err := s.save(); err != nil {
		t.Fatal(err)
	}
	z := &Studio{dir: s.dir}
	if err := z.load(); err != nil {
		t.Fatal(err)
	}
	st := z.state(a.start())
	if len(st.Results) != 2 || len(st.Hits) != 4 {
		t.Fatal(st.Hits)
	}
	bingos := 0
	for _, h := range st.Hits {
		if h.Bingo {
			bingos++
			if h.Result.Prize != 1 || h.Guess.Value != "16" {
				t.Fatal(h)
			}
		} else if h.Result.Prize != 2 || h.Guess.Kind == "Grupo" {
			t.Fatal(h)
		}
	}
	if bingos != 1 || st.Results[1].Group != 25 || len(z.state(a.start().AddDate(0, 0, 1)).Hits) > 0 {
		t.Fatal("virada")
	}
}
func TestReview(t *testing.T) {
	s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863", token: "t", password: "private", status: map[string]string{}}
	a := Slot{"PT", "00:00", day(time.Now()), "Canal", "vid"}
	req := Action{Note: "Divergência", Result: Result{Slot: a, Prize: 1, Number: "0100"}}
	post := func(path string, v Action) {
		b, _ := json.Marshal(v)
		r := httptest.NewRequest("POST", "http://"+s.address+"/api/"+path, strings.NewReader(string(b)))
		r.Header.Set("Origin", "http://"+s.address)
		r.Header.Set("Content-Type", "application/json")
		r.Header.Set("X-Kyara", "t")
		w := httptest.NewRecorder()
		s.routes().ServeHTTP(w, r)
		if w.Code != 200 || path == "action" && strings.Contains(w.Body.String(), "private") {
			t.Fatal("erro na API", w.Code)
		}
	}
	post("worker", req)
	post("worker", req)
	if len(s.Results) != 0 || len(s.Pending) != 1 {
		t.Fatal("revisão")
	}
	post("action", Action{Op: "accept", Focus: a.key(), Result: Result{Prize: 1}})
	if len(s.Results) != 1 || len(s.Pending) != 0 {
		t.Fatal("aprovação")
	}
	post("worker", Action{Result: Result{Slot: a, Prize: 1, Number: "0194", Origin: "LOOK"}})
	if len(s.Pending) != 1 || s.Results[0].Number != "0100" {
		t.Fatal("conflito", s.Pending)
	}
	post("action", Action{Op: "accept", Focus: a.key(), Result: Result{Prize: 1}})
	if len(s.Pending) != 0 || s.Results[0].Number != "0194" {
		t.Fatal("correção", s.Results)
	}
}

func TestConferenciaAutomaticaResolveApenasComEvidencia(t *testing.T) {
	now := time.Date(2027, 1, 2, 16, 20, 0, 0, zone)
	round := Slot{Day: day(now), Name: "PTM", Time: "11:20"}
	portals := []string{"Certo", "Fácil"}
	for _, test := range []struct {
		name, observed, expected, origin string
		sources                          []string
		live, changedReview, complete    bool
		status                           int
	}{
		{name: "OCR confirma o primeiro prêmio", observed: "3013", expected: "3013", live: true, status: 204},
		{name: "dois portais preservam o primeiro prêmio", observed: "3013", expected: "3013", sources: portals, status: 204},
		{name: "dois portais confirmam a correção", observed: "0036", expected: "0036", sources: portals, status: 204},
		{name: "um portal", observed: "3013", sources: []string{"Certo"}, status: 409},
		{name: "portal repetido", observed: "3013", sources: []string{"Certo", "Certo"}, status: 409},
		{name: "pendência mudou", observed: "3013", sources: portals, changedReview: true, status: 204},
		{name: "centena incompatível", observed: "0036", sources: portals, complete: true, status: 204},
		{name: "preserva decisão do operador", observed: "0036", sources: portals, origin: "Operador", status: 204},
	} {
		t.Run(test.name, func(t *testing.T) {
			s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863", token: "teste", status: map[string]string{}}
			saved := Result{Slot: round, Prize: 1, Number: "3013", Origin: "Rio · Certo", At: round.start().UnixMilli()}
			if test.origin != "" {
				saved.Origin = test.origin
			}
			s.Results = []Result{saved, {Slot: round, Prize: 2, Number: "0036"}}
			if test.complete {
				s.Results = append(s.Results, Result{Slot: round, Prize: 7, Number: "108"})
			}
			proposed := "0036"
			s.Pending = []Review{{Result: Result{Slot: round, Prize: 1, Number: proposed, Origin: "OCR"}}}
			if test.changedReview {
				proposed = "0001"
			}
			a := Action{Op: "reconcile-result", ExpectedNumber: &saved.Number, ExpectedPending: &proposed,
				ReviewSources: test.sources, Ack: true, Result: Result{Slot: round, Prize: 1, Number: test.observed}}
			if test.live {
				s.captureID, s.previewID = "captura", "previa"
				a.Channel, a.CaptureID, a.PreviewID = s.Settings.Channel, s.captureID, s.previewID
				a.Result.Origin = "OCR em 3 quadros"
			}
			b, _ := json.Marshal(a)
			req := httptest.NewRequest("POST", "http://"+s.address+"/api/worker", strings.NewReader(string(b)))
			req.Header.Set("Content-Type", "application/json")
			req.Header.Set("X-Kyara", s.token)
			w := httptest.NewRecorder()
			s.handleWithClock(w, req, func() time.Time { return now })
			if w.Code != test.status {
				t.Fatalf("HTTP %d: %s", w.Code, w.Body.String())
			}
			if test.expected == "" {
				if len(s.Pending) != 1 || s.Results[0] != saved {
					t.Fatalf("dados alterados sem confirmação: %+v, %+v", s.Pending, s.Results)
				}
				return
			}
			if len(s.Pending) != 0 || s.Results[0].Number != test.expected {
				t.Fatalf("conferência incompleta: %+v, %+v", s.Pending, s.Results)
			}
			if test.expected == saved.Number && s.Results[0] != saved ||
				test.expected != saved.Number && (s.Results[0].FirstAt != saved.At || s.Results[0].Origin != "Rio · Certo + Fácil") {
				t.Fatalf("origem ou horário incorreto: %+v", s.Results[0])
			}
			reopened := &Studio{dir: s.dir}
			if err := reopened.load(); err != nil || len(reopened.Pending) != 0 || reopened.Results[0] != s.Results[0] {
				t.Fatalf("conferência não persistida: %v, %+v", err, reopened.Data)
			}
		})
	}
}

func TestPendenciaDeOutraJanelaPreservaNovaLeitura(t *testing.T) {
	now := time.Date(2026, 12, 28, 16, 0, 0, 0, zone)
	round := Slot{Day: day(now), Name: "PT", Time: "14:20"}
	for _, op := range []string{"accept", "discard"} {
		t.Run(op, func(t *testing.T) {
			s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863", token: "ensaio", status: map[string]string{}}
			s.Results = []Result{{Slot: round, Prize: 1, Number: "0123"}}
			post := func(path string, a Action, want int) {
				t.Helper()
				b, err := json.Marshal(a)
				if err != nil {
					t.Fatal(err)
				}
				r := httptest.NewRequest("POST", "http://"+s.address+"/api/"+path, strings.NewReader(string(b)))
				r.Header.Set("Origin", "http://"+s.address)
				r.Header.Set("Content-Type", "application/json")
				r.Header.Set("X-Kyara", s.token)
				w := httptest.NewRecorder()
				s.handleWithClock(w, r, func() time.Time { return now })
				if w.Code != want {
					t.Errorf("%s %s: HTTP %d, esperado %d", a.Op, a.Result.Number, w.Code, want)
				}
			}
			// Outra janela descartou a primeira leitura antes de chegar a segunda.
			post("worker", Action{Result: Result{Slot: round, Prize: 1, Number: "0042"}}, 200)
			post("action", Action{Op: "discard", Focus: round.key(), Result: Result{Prize: 1, Number: "0042"}}, 200)
			post("worker", Action{Result: Result{Slot: round, Prize: 1, Number: "5678"}}, 200)
			action := Action{Op: op, Focus: round.key(), Result: Result{Prize: 1, Number: "0042"}}
			post("action", action, 409)
			if len(s.Pending) != 1 || s.Pending[0].Result.Number != "5678" || len(s.Results) != 1 || s.Results[0].Number != "0123" {
				t.Fatal("a ação antiga alterou a nova leitura ou a publicação", s.Pending, s.Results)
			}
			action.Result.Number = "5678"
			post("action", action, 200)
			post("action", action, 409)
			want := "0123"
			if op == "accept" {
				want = "5678"
			}
			if len(s.Pending) != 0 || len(s.Results) != 1 || s.Results[0].Number != want {
				t.Fatal(s.Pending, s.Results)
			}
		})
	}
}

func TestOCRWorkerPublishesSevenPrizesAndReturnsOBSReceipt(t *testing.T) {
	s := &Studio{
		Data: defaults(), mode: "espera", dir: t.TempDir(),
		address: "127.0.0.1:18863", token: "ensaio",
	}
	a := Slot{"FEDERAL", "00:00", day(time.Now()), "Canal", ""}
	numbers := []string{"05412", "81234", "00001", "15934", "55492", "8013", "982"}
	for i, number := range numbers {
		payload, err := json.Marshal(Action{
			Channel: handle,
			Result:  Result{Slot: a, Prize: i + 1, Number: number, Origin: "OCR"},
		})
		if err != nil {
			t.Fatal(err)
		}
		r := httptest.NewRequest("POST", "http://"+s.address+"/api/worker", strings.NewReader(string(payload)))
		r.Header.Set("Content-Type", "application/json")
		r.Header.Set("X-Kyara", s.token)
		w := httptest.NewRecorder()
		s.routes().ServeHTTP(w, r)
		var receipt struct {
			Text string `json:"text"`
		}
		if w.Code != 200 || json.Unmarshal(w.Body.Bytes(), &receipt) != nil ||
			!strings.HasSuffix(receipt.Text, number) {
			t.Fatalf("posição %d ausente da saída do OBS: HTTP %d, texto %q", i+1, w.Code, receipt.Text)
		}
	}
	saved := &Studio{dir: s.dir}
	if err := saved.load(); err != nil {
		t.Fatal(err)
	}
	if len(saved.Results) != 7 || len(saved.Pending) != 0 {
		t.Fatal(saved.Results, saved.Pending)
	}
	for i, result := range saved.Results {
		if result.Prize != i+1 || result.Number != numbers[i] || result.Origin != "OCR" {
			t.Fatalf("resultado OCR diferente do original: %#v", result)
		}
	}
}

func TestChannelSwitchKeepsDataAndRejectsRetiredCapture(t *testing.T) {
	s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863", token: "ensaio",
		captureID: "primeira-captura", password: "local", status: map[string]string{"reader": handle, "youtube": "Ao vivo", "archive": "PT · 7/7"}}
	s.Settings.Port = 4457
	s.Settings.Crop = [4]float64{.1, .1, .8, .8}
	day := day(time.Now())
	announced := Slot{"PT", "14:20", day, "Canal · " + handle, "anuncio"}
	manual := Slot{"PTV", "16:20", day, "Manual", ""}
	s.Schedule = []Slot{announced, manual}
	s.Results = []Result{{Slot: announced, Prize: 7, Number: "356", Origin: "OCR"}}
	if err := os.MkdirAll(filepath.Dir(s.previewPath()), 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(s.previewPath(), []byte("quadro anterior"), 0600); err != nil {
		t.Fatal(err)
	}
	original := s.Settings
	firstID := s.captureID
	router := s.routes()
	post := func(path string, a Action) *httptest.ResponseRecorder {
		t.Helper()
		body, err := json.Marshal(a)
		if err != nil {
			t.Fatal(err)
		}
		r := httptest.NewRequest("POST", "http://"+s.address+path, strings.NewReader(string(body)))
		r.Header.Set("Origin", "http://"+s.address)
		r.Header.Set("Content-Type", "application/json")
		r.Header.Set("X-Kyara", s.token)
		w := httptest.NewRecorder()
		router.ServeHTTP(w, r)
		return w
	}
	frame := func(id string) *httptest.ResponseRecorder {
		w := httptest.NewRecorder()
		router.ServeHTTP(w, httptest.NewRequest("GET", "http://"+s.address+"/frame.jpg?captura="+id, nil))
		return w
	}
	other := channels[1]
	invalid := original
	invalid.Port, invalid.Channel = 4458, other
	if w := post("/api/action", Action{Op: "settings", Settings: invalid}); w.Code != 409 ||
		s.Settings != original || s.captureID != firstID || len(s.Schedule) != 2 || s.status["youtube"] != "Ao vivo" {
		t.Fatalf("ajuste recusado afetou a captura ou a agenda: %d, %s", w.Code, w.Body)
	}
	if w := post("/api/action", Action{Op: "channel", Channel: other}); w.Code != 200 {
		t.Fatalf("troca recusada: %d, %s", w.Code, w.Body)
	}
	updated := original
	updated.Channel, updated.Crop = other, [4]float64{}
	if s.Settings != updated || s.captureID == firstID || s.password != "local" ||
		len(s.Schedule) != 2 || s.Schedule[0] != announced || s.Schedule[1] != manual ||
		len(s.Results) != 1 || s.Results[0].Number != "356" || s.status["reader"] != "" || s.status["archive"] != "Em espera" {
		t.Fatal("a troca não preservou a agenda, os resultados e as preferências independentes")
	}
	if frame(firstID).Code != 404 || frame(s.captureID).Code != 404 {
		t.Fatal("quadro antigo disponível após a troca")
	}
	if err := os.WriteFile(s.previewPath(), []byte("quadro novo"), 0600); err != nil {
		t.Fatal(err)
	}
	if w := frame(s.captureID); w.Code != 200 || w.Body.String() != "quadro novo" {
		t.Fatal("quadro da captura nova ausente", w.Code, w.Body)
	}
	if w := post("/api/action", Action{Op: "crop", CaptureID: firstID, Settings: original}); w.Code != 409 {
		t.Fatal("aceitou recorte de quadro anterior", w.Code)
	}
	fallback := Action{Channel: other, CaptureID: s.captureID, PreviewID: strings.Repeat("a", 32), Key: "youtube", Value: "Ao vivo", Reader: handle}
	if w := post("/api/worker", fallback); w.Code != 200 {
		t.Fatal("canal alternativo recusado", w.Code, w.Body)
	}
	if w := post("/api/action", Action{Op: "crop", CaptureID: s.captureID, PreviewID: fallback.PreviewID, Settings: original}); w.Code != 409 {
		t.Fatal("aceitou aplicar o recorte do preferencial sobre o alternativo", w.Code)
	}
	if err := os.WriteFile(s.previewPath(), []byte("quadro do canal alternativo"), 0600); err != nil {
		t.Fatal(err)
	}
	preferred := fallback
	preferred.Reader, preferred.PreviewID = other, strings.Repeat("b", 32)
	if w := post("/api/worker", preferred); w.Code != 200 {
		t.Fatal("retorno ao preferencial recusado", w.Code, w.Body)
	}
	if w := frame(s.captureID); w.Code != 404 {
		t.Fatal("prévia continuou no canal alternativo após o retorno ao preferencial", w.Code, w.Body)
	}
	stalePreview := fallback
	stalePreview.Key, stalePreview.Reader, stalePreview.Value = "voice", "", "Voz do alternativo"
	if w := post("/api/worker", stalePreview); w.Code != 409 || s.status["reader"] != other {
		t.Fatal("resposta atrasada do alternativo afetou a leitura atual", w.Code)
	}
	updated.Crop = [4]float64{.2, .2, .5, .5}
	if w := post("/api/action", Action{Op: "crop", CaptureID: s.captureID, PreviewID: fallback.PreviewID, Settings: updated}); w.Code != 409 {
		t.Fatal("recorte atrasado do alternativo aceito", w.Code)
	}
	if w := post("/api/action", Action{Op: "crop", CaptureID: s.captureID, PreviewID: preferred.PreviewID, Settings: updated}); w.Code != 200 {
		t.Fatal("recorte do próprio canal recusado", w.Code, w.Body)
	}
	if err := os.WriteFile(s.previewPath(), []byte("quadro do preferencial"), 0600); err != nil {
		t.Fatal(err)
	}
	w := httptest.NewRecorder()
	router.ServeHTTP(w, httptest.NewRequest("GET", "http://"+s.address+"/frame.jpg?captura="+s.captureID+"&previa="+fallback.PreviewID, nil))
	if w.Code != 404 || frame(s.captureID).Body.String() != "quadro do preferencial" {
		t.Fatal("a antiga prévia recebeu o quadro da transmissão atual", w.Code)
	}
	saved := &Studio{dir: s.dir}
	if err := saved.load(); err != nil || saved.Settings != updated || saved.Crops[handle] != original.Crop || len(saved.Schedule) != 2 {
		t.Fatal("preferência ou agenda não persistiu", err)
	}
	if w := post("/api/action", Action{Op: "channel", Channel: handle}); w.Code != 200 {
		t.Fatalf("retorno ao canal original falhou: %d, %s", w.Code, w.Body)
	}
	if s.Settings.Crop != original.Crop || s.Crops[other] != updated.Crop {
		t.Fatal("recortes dos canais não foram preservados")
	}
	stale := Action{Channel: handle, CaptureID: firstID, Key: "youtube", Value: "Ao vivo antigo", Reader: handle}
	if w := post("/api/worker", stale); w.Code != 409 || s.status["youtube"] != "Atualizando canal" {
		t.Fatal("resposta de captura anterior venceu a troca A-B-A", w.Code, s.status)
	}
	stale.CaptureID, stale.Value = s.captureID, "Ao vivo novo"
	if w := post("/api/worker", stale); w.Code != 200 || s.status["reader"] != handle {
		t.Fatal("captura atual não atualizou o canal em uso", w.Code, s.status)
	}
	s.Settings.Running = false
	if w := post("/api/action", Action{Op: "channel", Channel: other}); w.Code != 200 ||
		s.Settings.Running || s.status["youtube"] != "Pausado" || len(s.Schedule) != 2 {
		t.Fatal("troca de canal alterou a pausa ou a agenda", w.Code, s.status)
	}
}
func TestLookPairAndBingo(t *testing.T) {
	s := &Studio{Data: defaults(), mode: "auto"}
	rio := Slot{"PTM", "11:20", "2026-12-23", "Canal", ""}
	look := Slot{"LOOK 11", "11:20", rio.Day, "Estimativa · grade LOOK", ""}
	s.slot(rio)
	s.slot(look)
	if before := s.state(look.start().Add(-10*time.Minute - time.Second)); before.Focus != nil || before.Scene != "espera" {
		t.Fatal("LOOK cedo", before.Focus)
	}
	if start := s.state(look.start().Add(-10 * time.Minute)); start.Focus == nil || start.Pair == nil || start.Stage != "Preparação" {
		t.Fatal("LOOK T-10", start.Focus, start.Pair, start.Stage)
	}
	now := rio.start().Add(-time.Minute)
	if err := s.guess(Guess{Kind: "Grupo", Value: "14", Slot: "LOOK 11"}, now); err != nil {
		t.Fatal(err)
	}
	s.record(Result{Slot: look, Prize: 1, Number: "7953"}, rio.start(), false)
	s.record(Result{Slot: rio, Prize: 1, Number: "0119"}, rio.start(), false)
	z := s.state(rio.start())
	if z.Focus == nil || z.Pair == nil || z.Focus.Name != "PTM" || z.Pair.Name != "LOOK 11" || len(z.Hits) != 1 || !z.Hits[0].Bingo {
		t.Fatal(z.Focus, z.Pair, z.Hits)
	}
	if z.Results[0].Name == z.Results[1].Name {
		t.Fatal("misturou resultados")
	}
}

func TestLiveKeepsRioAndLookTogetherWhenOnlyOneIsConfirmed(t *testing.T) {
	s := &Studio{Data: defaults(), mode: "auto"}
	pt := Slot{"PT", "14:20", "2026-12-28", "Canal", "live"}
	look := Slot{"LOOK 14", "14:23", pt.Day, "Portal", ""}
	s.slot(pt)
	s.slot(look)
	now := look.start().Add(2 * time.Minute)
	add := func(slot Slot, origin string, numbers []string) {
		t.Helper()
		for i, number := range numbers {
			if ok, err := s.record(Result{Slot: slot, Prize: i + 1, Number: number, Origin: origin}, now, false); err != nil || !ok {
				t.Fatalf("%s, prêmio %d: %v", slot.Name, i+1, err)
			}
		}
	}
	check := func(focus, pair Slot, stage string) {
		t.Helper()
		z := s.state(now)
		if z.Focus == nil || *z.Focus != focus || z.Pair == nil || *z.Pair != pair ||
			z.Scene != "resultados" || z.Stage != stage {
			t.Fatalf("foco=%+v dupla=%+v cena=%s etapa=%s", z.Focus, z.Pair, z.Scene, z.Stage)
		}
	}

	s.liveRounds = []Slot{pt}
	add(pt, "OCR", []string{"2150", "1602", "2118", "7425", "2362", "5657", "444"})
	check(pt, look, "Apuração")
	add(look, "LOOK · Fácil", []string{"2887", "4775", "7723", "6004", "9776", "1165", "785"})
	check(pt, look, "Concluída")
	s.liveRounds = []Slot{look}
	check(look, pt, "Concluída")
}

func TestLiveDoesNotInferAnUnrelatedPartner(t *testing.T) {
	s := &Studio{Data: defaults(), mode: "auto"}
	federal := Slot{"FEDERAL", "21:30", "2026-12-28", "Canal", "live"}
	s.liveRounds = []Slot{federal}
	if z := s.state(federal.start()); z.Focus == nil || *z.Focus != federal || z.Pair != nil {
		t.Fatalf("apuração da Federal: foco=%+v dupla=%+v", z.Focus, z.Pair)
	}
	pt := Slot{"PT", "14:02", federal.Day, "Canal", "live"}
	s.liveRounds = []Slot{pt}
	if z := s.state(pt.start().Add(25 * time.Minute)); z.Focus == nil || *z.Focus != pt || z.Pair != nil {
		t.Fatalf("rodadas distantes: foco=%+v dupla=%+v", z.Focus, z.Pair)
	}
}

func TestAutomaticSceneReleasesCompletedLiveOnTime(t *testing.T) {
	pt := Slot{"PT", "14:20", "2026-12-28", "Canal", "live"}
	look := Slot{"LOOK 14", "14:20", pt.Day, "Canal", "live"}
	publish := func(s *Studio, slot Slot, positions int, now time.Time) {
		t.Helper()
		for prize := 1; prize <= positions; prize++ {
			if ok, err := s.record(Result{Slot: slot, Prize: prize, Number: "2150", Origin: "OCR"}, now, false); err != nil || !ok {
				t.Fatalf("publicar %s, prêmio %d: %v", slot.Name, prize, err)
			}
		}
	}
	closing := pt.start().Add(30 * time.Minute)
	s := &Studio{Data: defaults(), mode: "auto", liveRounds: []Slot{pt, look}}
	publish(s, pt, 7, pt.start().Add(time.Minute))
	publish(s, look, 7, pt.start().Add(2*time.Minute))
	if z := s.state(closing.Add(-time.Second)); z.Stage != "Concluída" || z.Pair == nil {
		t.Fatalf("placar completo sumiu antes do prazo: %+v", z)
	}
	if z := s.state(closing); z.Scene != "espera" || z.Focus != nil || z.Pair != nil {
		t.Fatalf("a live já concluída prendeu o placar: %s, %v, %v", z.Scene, z.Focus, z.Pair)
	}
	next := pt
	next.Name, next.Time = "PTV", "16:20"
	if z := s.state(next.start().Add(-10 * time.Minute)); z.Focus == nil || z.Focus.Name != next.Name ||
		z.Pair == nil || z.Pair.Name != "LOOK 16" || z.Stage != "Preparação" {
		t.Fatalf("a live anterior bloqueou a próxima preparação: %s, %v, %v", z.Stage, z.Focus, z.Pair)
	}

	s = &Studio{Data: defaults(), mode: "auto", liveRounds: []Slot{pt}}
	publish(s, pt, 7, pt.start().Add(time.Minute))
	late := closing.Add(5 * time.Minute)
	if z := s.state(late); z.Stage != "Apuração" || z.Pair == nil {
		t.Fatalf("a dupla incompleta saiu da tela: %s, %v", z.Stage, z.Pair)
	}
	publish(s, look, 7, late)
	if z := s.state(late.Add(29 * time.Second)); z.Stage != "Concluída" || z.Pair == nil {
		t.Fatalf("o último prêmio atrasado saiu antes de poder ser visto: %s, %v", z.Stage, z.Pair)
	}
	if z := s.state(late.Add(30 * time.Second)); z.Scene != "espera" {
		t.Fatalf("o resultado atrasado continuou depois da exibição: %s", z.Scene)
	}
	s.setScene("resultados", late)
	if z := s.state(late.Add(time.Minute)); z.Stage != "Concluída" || z.Pair == nil {
		t.Fatalf("o atalho de consulta deixou de exibir o resultado: %s, %v", z.Stage, z.Pair)
	}
}

func TestScheduledPairStartsDrawingWhenItsFirstRoundStarts(t *testing.T) {
	s := &Studio{Data: defaults(), mode: "auto"}
	pt := Slot{"PT", "14:20", "2026-12-28", "Canal", ""}
	look := Slot{"LOOK 14", "14:23", pt.Day, "Canal", ""}
	s.slot(pt)
	s.slot(look)
	if z := s.state(pt.start().Add(-time.Second)); z.Stage != "Preparação" || z.Pair == nil {
		t.Fatalf("dupla não entrou em preparação: %s, %v", z.Stage, z.Pair)
	}
	if z := s.state(pt.start()); z.Stage != "Apuração" || z.Pair == nil {
		t.Fatalf("a LOOK manteve a preparação depois que a PT começou: %s, %v", z.Stage, z.Pair)
	}
}

func TestLiveOCRPublishesBeforeTheAgendaAndFollowsTheBoard(t *testing.T) {
	s := &Studio{Data: defaults(), mode: "auto", dir: t.TempDir(),
		address: "127.0.0.1:18863", token: "ensaio", captureID: "captura", status: map[string]string{}}
	now := time.Now().In(zone)
	rio := Slot{"PTN", "23:59", day(now), "Canal", "live"}
	look := Slot{"LOOK 21", "21:30", day(now), "Canal", "live"}
	preview := strings.Repeat("a", 32)
	post := func(a Action, want int) []byte {
		t.Helper()
		a.Channel, a.CaptureID = handle, s.captureID
		b, err := json.Marshal(a)
		if err != nil {
			t.Fatal(err)
		}
		r := httptest.NewRequest("POST", "http://"+s.address+"/api/worker", strings.NewReader(string(b)))
		r.Header.Set("X-Kyara", s.token)
		r.Header.Set("Content-Type", "application/json")
		w := httptest.NewRecorder()
		s.routes().ServeHTTP(w, r)
		if w.Code != want {
			t.Fatalf("status %d, esperado %d: %s", w.Code, want, w.Body.String())
		}
		return w.Body.Bytes()
	}
	prize := Result{Slot: rio, Prize: 7, Number: "356", Origin: "OCR"}
	if ok, err := s.record(prize, rio.start().Add(-time.Hour), false); ok || err == nil {
		t.Fatal("publicação fora da apuração antecipou um prêmio")
	}
	if body := post(Action{Key: "youtube", Value: "Ao vivo", Reader: handle, PreviewID: preview, Ack: true}, 204); len(body) != 0 {
		t.Fatal("confirmação do leitor retornou um estado inteiro")
	}
	if s.previewID != preview || s.status["reader"] != handle {
		t.Fatal("sessão da prévia não foi registrada")
	}
	post(Action{Key: "ocr", LiveRounds: []Slot{rio, look}}, 409)
	post(Action{PreviewID: preview, Result: prize}, 409)
	for i, n := range []string{"4034", "8021"} {
		result := Action{PreviewID: preview, Ack: true, Result: Result{Slot: rio, Prize: i + 1, Number: n, Origin: "OCR"}}
		if i == 0 {
			result.LiveRounds = []Slot{rio, look}
		}
		if body := post(result, 204); len(body) != 0 {
			t.Fatal("a confirmação de publicação retornou um estado inteiro")
		}
		partial := s.state(rio.start().Add(-time.Hour))
		if len(partial.Results) != i+1 || partial.Scene != "resultados" || partial.Stage != "Apuração" {
			t.Fatal("cada colocação deve aparecer antes do horário e sem aguardar o placar completo", partial)
		}
	}
	body := post(Action{PreviewID: preview, Result: prize}, 200)
	post(Action{PreviewID: preview, Result: prize}, 200)
	var receipt struct{ Text, Scene string }
	if err := json.Unmarshal(body, &receipt); err != nil ||
		receipt.Scene != "resultados" || !strings.HasSuffix(receipt.Text, "7º prêmio • 356") {
		t.Fatal("resposta do OBS", receipt, err)
	}
	z := s.state(rio.start().Add(-time.Hour))
	if z.Stage != "Apuração" || z.Focus == nil || z.Focus.Name != rio.Name ||
		z.Pair == nil || z.Pair.Name != look.Name || len(z.Results) != 3 || z.Results[2].Prize != 7 {
		t.Fatal("placar ao vivo", z.Focus, z.Pair, z.Stage, z.Results)
	}
	post(Action{Key: "youtube", Reader: channels[1], PreviewID: strings.Repeat("b", 32)}, 200)
	post(Action{PreviewID: preview, Ack: true, Result: Result{Slot: rio, Prize: 6, Number: "4355", Origin: "OCR"}}, 409)
	if len(s.liveRounds) != 0 || len(s.Results) != 3 {
		t.Fatal("a prévia anterior alterou a apuração")
	}
}

func TestTransferencia(t *testing.T) {
	s := &Studio{Data: defaults(), dir: t.TempDir(), mode: "auto"}
	s.Settings.Channel = "@anterior"
	s.Settings.Crop = [4]float64{.1, .2, .3, .4}
	s.Settings.Remember = true
	s.Settings.Port = 4456
	a := Slot{"PT", "14:20", "2026-12-23", "Canal", "v"}
	s.slot(a)
	s.slot(Slot{"EXTRA", "16:21", a.Day, "Manual", ""})
	s.guess(Guess{Kind: "Dezena", Value: "93"}, a.start().Add(-time.Hour))
	if err := s.save(); err != nil {
		t.Fatal(err)
	}
	if err := s.load(); err != nil {
		t.Fatal(err)
	}
	if s.Settings.Channel != handle || s.Settings.Port != 4456 || !s.Settings.Remember || len(s.Guesses) != 1 || s.Settings.Crop != [4]float64{} || len(s.Schedule) != 1 || s.Schedule[0].Source != "Manual" {
		t.Fatal("perfil")
	}
	for _, name := range []string{"PT", "LOOK 14"} {
		nums := "8826 0649 2892 0166 0856 3389 728"
		if name == "LOOK 14" {
			nums = "1711 5928 8995 7867 5792 0293 142"
		}
		for i, n := range strings.Fields(nums) {
			a.Name = name
			if ok, e := s.record(Result{Slot: a, Prize: i + 1, Number: n}, a.start(), false); e != nil || !ok {
				t.Fatal(e)
			}
		}
	}
	z := s.state(a.start().Add(2 * time.Minute))
	if len(z.Results) != 14 || z.Stage != "Concluída" || len(z.Channels) != 6 || z.Channels[5] != "@palpitesdoxerifaojb" {
		t.Fatal("placar")
	}
	if len(z.Hits) != 1 || z.Hits[0].Bingo || z.Hits[0].Result.Name != "LOOK 14" || z.Hits[0].Result.Prize != 6 {
		t.Fatal(z.Hits)
	}
	if len(s.state(a.start().Add(45*time.Minute)).Results) != 14 {
		t.Fatal("espera")
	}
}

func TestCorrecaoDeOutraJanelaPreservaUltimaPublicacao(t *testing.T) {
	s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863", status: map[string]string{}}
	now := time.Date(2026, 12, 28, 16, 0, 0, 0, zone)
	round := Slot{Day: day(now), Name: "PT", Time: "14:20"}
	s.Results = []Result{{Slot: round, Prize: 1, Number: "0123", At: now.Add(-time.Minute).UnixMilli()}}
	change := func(expected, number string, want int) {
		t.Helper()
		data, err := json.Marshal(Action{Op: "result", Focus: round.key(), Result: Result{Prize: 1, Number: number}, Replace: true, ExpectedNumber: &expected})
		if err != nil {
			t.Fatal(err)
		}
		request := httptest.NewRequest("POST", "http://"+s.address+"/api/action", strings.NewReader(string(data)))
		request.Header.Set("Origin", "http://"+s.address)
		request.Header.Set("Content-Type", "application/json")
		w := httptest.NewRecorder()
		s.handleWithClock(w, request, func() time.Time { return now })
		if w.Code != want {
			t.Fatalf("corrigir %s para %s: HTTP %d, esperado %d", expected, number, w.Code, want)
		}
	}
	change("0123", "0042", 200)
	change("0123", "5678", 409)
	if len(s.Results) != 1 || s.Results[0].Number != "0042" {
		t.Fatal(s.Results)
	}
	change("0042", "5678", 200)
	if s.Results[0].Number != "5678" {
		t.Fatal(s.Results)
	}
}
