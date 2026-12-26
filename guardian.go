package main

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"log"
	"net/http"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"sync"
	"time"
)

var guardianComponents = []struct{ key, label string }{
	{"engine", "Motor de captura"}, {"obs", "OBS Studio"}, {"youtube", "YouTube"},
	{"ocr", "OCR"}, {"voice", "Voz"}, {"agenda", "Agenda dos canais"},
	{"rio", "Resultados do Rio"}, {"look", "Resultados da LOOK"},
}

type guardianComponent struct {
	Label, State, Detail string
}

type guardianEvent struct {
	Label, State string
	At           time.Time
}

type guardianJournal struct {
	mu       sync.Mutex
	events   []guardianEvent
	previous map[string]string
	writable bool
}

type guardianFederal struct {
	Time, Source         string
	Prizes, OCR, Archive int
}

type guardianReport struct {
	At         time.Time
	Version    string
	Mode       string
	Components []guardianComponent
	Channels   []guardianComponent
	Events     []guardianEvent
	JournalOK  bool
	OCRCheck   string
	Pending    int
	Federal    guardianFederal
}

func componentState(key, message string, running bool, checked, now int64) string {
	if !running && key != "engine" {
		return "Pausado"
	}
	if strings.HasPrefix(message, "Falha") || strings.Contains(message, "indisponível") ||
		strings.HasPrefix(message, "Verifique") || strings.HasPrefix(message, "Informe a senha") {
		return "Atenção"
	}
	// O leitor consulta /live a cada 15 s. Dê tempo para respostas lentas de vários canais.
	if key == "youtube" && checked != 0 && now-checked > int64((3*time.Minute)/time.Millisecond) {
		return "Atenção"
	}
	if key == "agenda" || key == "rio" || key == "look" {
		first, _, _ := strings.Cut(message, " ")
		got, expected, valid := strings.Cut(first, "/")
		if valid && got == expected && got != "0" {
			return "Ativo"
		}
	}
	for _, prefix := range []string{"Pronto", "Conectado", "Ao vivo", "Ouvindo"} {
		if strings.HasPrefix(message, prefix) {
			return "Ativo"
		}
	}
	return "Em espera"
}

func (s *Studio) guardianSnapshot(now time.Time) guardianReport {
	s.Lock()
	defer s.Unlock()
	z := s.state(now)
	report := guardianReport{
		At: now, Version: version, Mode: z.Mode, OCRCheck: z.Status["ocrCheck"], Pending: len(z.Pending),
	}
	for _, item := range guardianComponents {
		detail := z.Status[item.key]
		if detail == "" {
			detail = "Aguardando confirmação"
		}
		state := componentState(item.key, detail, z.Settings.Running, z.Checked, z.Now)
		if item.key == "youtube" && state == "Atenção" && z.Checked != 0 && z.Now-z.Checked > 180000 {
			detail = "Sem consulta recente à live"
		}
		report.Components = append(report.Components, guardianComponent{item.label, state, detail})
	}
	for i, name := range z.Channels {
		detail := z.Status[fmt.Sprintf("channel%d", i)]
		state := "Ativo"
		switch {
		case !z.Settings.Running:
			state = "Pausado"
		case detail == "":
			state, detail = "Em espera", "Aguardando consulta"
		case detail == "Sem resposta":
			state = "Atenção"
		}
		report.Channels = append(report.Channels, guardianComponent{name, state, detail})
	}
	for _, item := range z.Schedule {
		if item.Name == "FEDERAL" && item.Day == z.Day {
			report.Federal.Time, report.Federal.Source = item.Time, item.Source
			break
		}
	}
	for _, item := range z.Results {
		if item.Name != "FEDERAL" {
			continue
		}
		report.Federal.Prizes++
		if strings.HasPrefix(item.Origin, "OCR") {
			report.Federal.OCR++
		}
		if item.Origin == "Arquivo do canal" {
			report.Federal.Archive++
		}
	}
	return report
}

func (j *guardianJournal) load(path string) {
	j.previous = make(map[string]string)
	j.writable = true
	info, err := os.Stat(path)
	if os.IsNotExist(err) {
		return
	}
	if err != nil || info.Size() > 1<<20 {
		j.writable = false
		return
	}
	data, err := os.ReadFile(path)
	if err != nil || json.Unmarshal(data, &j.events) != nil {
		j.writable = false
		return
	}
	if len(j.events) > 80 {
		j.events = j.events[len(j.events)-80:]
	}
	for _, event := range j.events {
		j.previous[event.Label] = event.State
	}
}

// O diário de operação guarda só transições de estado, sem palpites, prêmios e senhas.
func (j *guardianJournal) observe(path string, report guardianReport) {
	j.mu.Lock()
	defer j.mu.Unlock()
	if !j.writable {
		return
	}
	candidate := slices.Clone(j.events)
	for _, component := range report.Components {
		if j.previous[component.Label] != component.State {
			candidate = append(candidate, guardianEvent{component.Label, component.State, report.At})
		}
	}
	if len(candidate) == len(j.events) {
		return
	}
	if len(candidate) > 80 {
		candidate = candidate[len(candidate)-80:]
	}
	data, err := json.Marshal(candidate)
	if err == nil {
		err = os.WriteFile(path+".tmp", data, 0600)
	}
	if err == nil {
		err = os.Rename(path+".tmp", path)
	}
	if err != nil {
		log.Print("Diário do Guardian ", err)
		j.writable = false
		return
	}
	j.events = candidate
	for _, component := range report.Components {
		j.previous[component.Label] = component.State
	}
}

func (s *Studio) observeGuardian(ctx context.Context) {
	path := filepath.Join(s.dir, "guardian-estados.json")
	ticker := time.NewTicker(5 * time.Second)
	defer ticker.Stop()
	for {
		s.guardian.observe(path, s.guardianSnapshot(time.Now().In(zone)))
		select {
		case <-ctx.Done():
			return
		case <-ticker.C:
		}
	}
}

func (s *Studio) guardianStatus(w http.ResponseWriter, r *http.Request) {
	report := s.guardianSnapshot(time.Now().In(zone))
	s.guardian.mu.Lock()
	report.Events = slices.Clone(s.guardian.events)
	report.JournalOK = s.guardian.writable
	s.guardian.mu.Unlock()
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	json.NewEncoder(w).Encode(report)
}

type guardianIntegrity struct {
	At                 time.Time
	Checked, Equal     int
	Missing, Different []string
}

func (s *Studio) inspectMotor() guardianIntegrity {
	res := guardianIntegrity{At: time.Now().In(zone)}
	list, _ := resources.ReadDir("motor")
	for _, file := range list {
		name := file.Name()
		if name == "config.py" || file.IsDir() {
			continue
		}
		expected, _ := resources.ReadFile("motor/" + name)
		res.Checked++
		f, err := os.Open(filepath.Join(s.dir, "motor", name))
		if err != nil {
			res.Missing = append(res.Missing, name)
			continue
		}
		// Os recursos são pequenos e a leitura é limitada ao tamanho incorporado.
		info, err := f.Stat()
		if err != nil || info.Size() > int64(len(expected)*2+1) || !info.Mode().IsRegular() {
			f.Close()
			res.Different = append(res.Different, name)
			continue
		}
		got, err := readLimited(f, int64(len(expected)*2+1))
		f.Close()
		if strings.HasSuffix(name, ".bat") {
			got = bytes.ReplaceAll(got, []byte("\r\n"), []byte("\n"))
			expected = bytes.ReplaceAll(expected, []byte("\r\n"), []byte("\n"))
		}
		if err != nil || !bytes.Equal(got, expected) {
			res.Different = append(res.Different, name)
		} else {
			res.Equal++
		}
	}
	return res
}

func (s *Studio) guardianAudit(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	json.NewEncoder(w).Encode(s.inspectMotor())
}
