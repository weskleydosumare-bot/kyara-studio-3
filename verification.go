package main

import (
	"context"
	"encoding/json"
	"fmt"
	"maps"
	"net/http"
	"os"
	"path/filepath"
	"slices"
	"sort"
	"strings"
	"sync"
	"time"
)

const verificationGrace = 15 * time.Minute

const (
	programMatched   = "Captura compatível"
	programMissing   = "Sem captura disponível"
	programOutdated  = "Captura anterior à publicação atual"
	programDivergent = "Captura divergente"
)

type verificationProgram struct {
	State  string
	SHA256 string `json:",omitempty"`
}

type verificationSlot struct {
	Slot
	Count, OCRCount int
	Missing         []int
	State           string
	Estimated       bool
	SoloRio         bool `json:",omitempty"`
	Program         verificationProgram
}

type verificationPair struct {
	Rio, Look           string
	RioTime, LookTime   string
	RioCount, LookCount int
	RioOCR, LookOCR     int
	State               string
	Program             verificationProgram
}

type verificationIssue struct {
	Kind, Round, Detail string
	Prize               int
	At                  time.Time
}

type verificationDay struct {
	Day, State                                         string
	At                                                 time.Time
	ClosedAt                                           *time.Time `json:",omitempty"`
	Due, Complete, Missing, EstimatedMissing, OCRCount int
	ProgramExpected, ProgramMatched, ProgramDivergent  int
	Slots                                              []verificationSlot
	Pairs                                              []verificationPair
	Issues                                             []verificationIssue
	Changes                                            []verificationIssue
}

type verificationReport struct {
	At                            time.Time
	IntervalSeconds, GraceMinutes int
	Days                          []verificationDay
	StorageError                  string
	ProgramError                  string `json:",omitempty"`
}

type verificationDisk struct {
	Schema   int
	Baseline map[string]Result
	Days     map[string]verificationDay
}

type resultVerification struct {
	sync.Mutex
	verificationDisk
	report       verificationReport
	storageError string
}

func verificationKey(r Result) string { return fmt.Sprintf("%s/%d", r.key(), r.Prize) }

func (v *resultVerification) load(path string) {
	v.verificationDisk = verificationDisk{Schema: 1, Baseline: map[string]Result{}, Days: map[string]verificationDay{}}
	info, err := os.Stat(path)
	if os.IsNotExist(err) {
		return
	}
	if err != nil || info.Size() > 4<<20 {
		v.storageError = "Não foi possível ler o histórico da conferência."
		return
	}
	data, err := os.ReadFile(path)
	var disk verificationDisk
	if err != nil || json.Unmarshal(data, &disk) != nil || disk.Schema != 1 || disk.Baseline == nil || disk.Days == nil {
		v.storageError = "Histórico da conferência inválido; o arquivo original foi preservado."
		return
	}
	v.verificationDisk = disk
}

// Confere os dados existentes. Nunca publica, calcula um prêmio ausente ou altera o perfil.
func verifyResultDay(now time.Time, date string, schedule []Slot, results []Result, captures ...programCapture) verificationDay {
	d := verificationDay{Day: date, At: now, State: "Aguardando", Slots: []verificationSlot{}, Pairs: []verificationPair{}, Issues: []verificationIssue{}, Changes: []verificationIssue{}}
	bySlot := map[string]map[int]Result{}
	slots := map[string]Slot{}
	for _, a := range schedule {
		if a.Day == date && a.valid() {
			slots[a.key()] = a
		}
	}
	addIssue := func(kind string, r Result, detail string) {
		d.Issues = append(d.Issues, verificationIssue{Kind: kind, Round: r.Name, Prize: r.Prize, Detail: detail, At: now})
	}
	for _, r := range results {
		if r.Day != date {
			continue
		}
		if !r.valid() || !digits.MatchString(r.Number) || len(r.Number) < 3 || len(r.Number) > 5 || r.Prize < 1 || r.Prize > 7 {
			addIssue("invalido", r, "Posição, número ou rodada inválidos.")
			continue
		}
		if r.Group != group(r.Number) {
			addIssue("grupo", r, "O grupo difere dos algarismos finais do número.")
		}
		if _, found := slots[r.key()]; !found {
			slots[r.key()] = r.Slot
		}
		if bySlot[r.key()] == nil {
			bySlot[r.key()] = map[int]Result{}
		}
		if previous, exists := bySlot[r.key()][r.Prize]; exists {
			detail := "Posição repetida no perfil."
			if previous.Number != r.Number {
				detail = "Dois números diferentes na mesma posição."
			}
			addIssue("duplicado", r, detail)
			continue
		}
		bySlot[r.key()][r.Prize] = r
		if r.Time != slots[r.key()].Time {
			addIssue("horario", r, "O horário salvo difere da agenda desta rodada.")
		}
	}
	for _, a := range slots {
		rows := bySlot[a.key()]
		row := verificationSlot{Slot: a, Count: len(rows), Missing: []int{}, State: "Agendada", Estimated: strings.HasPrefix(a.Source, "Estimativa")}
		for prize := 1; prize <= 7; prize++ {
			if result, exists := rows[prize]; !exists {
				row.Missing = append(row.Missing, prize)
			} else if strings.HasPrefix(result.Origin, "OCR") {
				row.OCRCount++
			}
		}
		d.OCRCount += row.OCRCount
		due := !now.Before(a.start().Add(verificationGrace))
		if row.Count == 7 {
			row.State = "Completa"
		} else if !now.Before(a.start()) {
			row.State = "Apuração"
		}
		if due {
			d.Due++
			if row.Count == 7 {
				d.Complete++
			} else {
				row.State = "Incompleta"
				if row.Estimated {
					d.EstimatedMissing += len(row.Missing)
				} else {
					d.Missing += len(row.Missing)
				}
			}
		}
		// Confere somente posições já observadas nesta rodada.
		probe := Studio{Data: Data{Results: slices.Collect(maps.Values(rows))}}
		if sixth, exists := rows[6]; exists && len(rows) >= 6 {
			allFirst := true
			for i := 1; i <= 5; i++ {
				if _, ok := rows[i]; !ok {
					allFirst = false
				}
			}
			if allFirst && !probe.sixthMatches(sixth) {
				addIssue("sexto", sixth, "O sexto prêmio difere da soma dos cinco primeiros; confira a fonte.")
			}
		}
		if seventh := rows[7]; seventh.productSeventh() && rows[1].Prize == 1 && rows[2].Prize == 2 && !probe.seventhMatches(seventh) {
			addIssue("setimo", seventh, "O sétimo prêmio diverge da centena conferida com os dois primeiros. Confira a fonte.")
		}
		d.Slots = append(d.Slots, row)
	}
	sort.Slice(d.Slots, func(i, j int) bool { return d.Slots[i].Time+d.Slots[i].Name < d.Slots[j].Time+d.Slots[j].Name })
	pairs := pairedSlots(slices.Collect(maps.Values(slots)))
	byKey := map[string]verificationSlot{}
	for _, slot := range d.Slots {
		byKey[slot.key()] = slot
	}
	for i := range d.Slots {
		rio := &d.Slots[i]
		partner, paired := pairs[rio.key()]
		if !paired {
			rio.SoloRio = rio.rio()
			if rio.Count == 7 {
				rio.Program = programEvidence(now, captures, bySlot, rio.Slot)
				d.countProgram(rio.Program)
			}
			continue
		}
		if !rio.rio() {
			continue
		}
		look := byKey[partner.key()]
		pair := verificationPair{Rio: rio.Name, Look: look.Name, RioTime: rio.Time, LookTime: look.Time, RioCount: rio.Count, LookCount: look.Count, State: "Agendada"}
		pair.RioOCR, pair.LookOCR = rio.OCRCount, look.OCRCount
		if rio.Count == 7 && look.Count == 7 {
			pair.State = "Completa"
			pair.Program = programEvidence(now, captures, bySlot, rio.Slot, look.Slot)
			d.countProgram(pair.Program)
		} else if !now.Before(maxTime(rio.start(), look.start()).Add(verificationGrace)) {
			pair.State = "Conferir estimativas"
			if (rio.Count < 7 && !rio.Estimated) || (look.Count < 7 && !look.Estimated) {
				pair.State = "Incompleta"
			}
		} else if !now.Before(minTime(rio.start(), look.start())) {
			pair.State = "Apuração"
		}
		d.Pairs = append(d.Pairs, pair)
	}
	sort.Slice(d.Issues, func(i, j int) bool {
		a, b := d.Issues[i], d.Issues[j]
		return a.Round+fmt.Sprint(a.Prize)+a.Kind < b.Round+fmt.Sprint(b.Prize)+b.Kind
	})
	switch {
	case len(d.Issues) > 0 || d.Missing > 0 || d.ProgramDivergent > 0:
		d.State = "Atenção"
	case d.EstimatedMissing > 0:
		d.State = "Conferir estimativas"
	case d.Due > 0:
		d.State = "Em dia"
	}
	return d
}

func (d *verificationDay) countProgram(program verificationProgram) {
	d.ProgramExpected++
	switch program.State {
	case programMatched:
		d.ProgramMatched++
	case programDivergent:
		d.ProgramDivergent++
	}
}

func (d *verificationDay) comparePairs(previous verificationDay) {
	confirmed := map[string]bool{}
	for _, slot := range previous.Slots {
		confirmed[slot.Name] = !slot.Estimated
	}
	current := map[string]verificationPair{}
	for _, pair := range d.Pairs {
		current[pair.Rio] = pair
	}
	for _, before := range previous.Pairs {
		if before.State != "Completa" || !confirmed[before.Rio] || !confirmed[before.Look] {
			continue
		}
		after, exists := current[before.Rio]
		if exists && before.Look == after.Look && before.RioTime == after.RioTime && before.LookTime == after.LookTime {
			continue
		}
		detail := fmt.Sprintf("A dupla confirmada das %s / %s deixou de constar na agenda.", before.RioTime, before.LookTime)
		if exists {
			detail = fmt.Sprintf("A dupla confirmada das %s / %s mudou para %s + %s às %s / %s.", before.RioTime, before.LookTime, after.Rio, after.Look, after.RioTime, after.LookTime)
		}
		d.Changes = append(d.Changes, verificationIssue{Kind: "dupla", Round: before.Rio + " + " + before.Look, Detail: detail, At: d.At})
	}
}

func minTime(a, b time.Time) time.Time {
	if a.Before(b) {
		return a
	}
	return b
}
func maxTime(a, b time.Time) time.Time {
	if a.After(b) {
		return a
	}
	return b
}

func (s *Studio) verifyResults(now time.Time) verificationReport {
	// Copia curta sob o lock da central; a conferência e a gravação não bloqueiam o leitor.
	s.Lock()
	results := slices.Clone(s.Results)
	schedule := append(s.agenda(now.AddDate(0, 0, -1)), s.agenda(now)...)
	s.Unlock()
	captures, programErr := s.programCaptures()
	v := &s.verification
	v.Lock()
	defer v.Unlock()
	if v.Days == nil {
		v.verificationDisk = verificationDisk{Schema: 1, Days: map[string]verificationDay{}, Baseline: map[string]Result{}}
	}
	report := verificationReport{At: now, IntervalSeconds: 60, GraceMinutes: 15, Days: []verificationDay{}, StorageError: v.storageError}
	if programErr != nil {
		report.ProgramError = "As capturas do Programa estão indisponíveis para conferência."
	}
	oldest := day(now.AddDate(0, 0, -1))
	today := day(now)
	current := map[string]Result{}
	for _, r := range results {
		if r.Day >= oldest && r.Day <= today {
			current[verificationKey(r)] = r
		}
	}
	baselineKeys := slices.Sorted(maps.Keys(v.Baseline))
	for _, date := range []string{today, oldest} {
		d := verifyResultDay(now, date, schedule, results, captures...)
		previous := v.Days[date]
		d.ClosedAt = previous.ClosedAt
		if date < today && d.ClosedAt == nil && len(d.Slots) > 0 && d.Due == len(d.Slots) {
			d.ClosedAt = &now
		}
		d.Changes = slices.Clone(previous.Changes)
		d.comparePairs(previous)
		addChange := func(before Result, kind, detail string) {
			d.Changes = append(d.Changes, verificationIssue{Kind: kind, Round: before.Name, Prize: before.Prize, Detail: detail, At: now})
		}
		for _, key := range baselineKeys {
			before := v.Baseline[key]
			if before.Day != date {
				continue
			}
			after, exists := current[key]
			if !exists {
				addChange(before, "removido", "Um prêmio registrado na conferência anterior deixou de existir.")
				continue
			}
			if after.Number != before.Number || after.Time != before.Time || after.Group != before.Group {
				addChange(before, "alterado", "Um prêmio mudou desde a conferência anterior. Confira se houve correção autorizada.")
			}
			if strings.HasPrefix(before.Origin, "OCR") && !strings.HasPrefix(after.Origin, "OCR") {
				addChange(before, "origem", "A posição perdeu o registro de publicação por OCR.")
			}
		}
		if len(d.Changes) > 80 {
			d.Changes = d.Changes[len(d.Changes)-80:]
		}
		if len(d.Changes) > 0 {
			d.State = "Atenção"
		}
		v.Days[date] = d
		report.Days = append(report.Days, d)
	}
	v.Baseline = current
	for date := range v.Days {
		if date < day(now.AddDate(0, 0, -30)) || date > today {
			delete(v.Days, date)
		}
	}
	if v.storageError == "" {
		data, err := json.MarshalIndent(v.verificationDisk, "", "  ")
		path := filepath.Join(s.dir, "guardian-resultados.json")
		if err == nil {
			err = os.WriteFile(path+".tmp", data, 0600)
		}
		if err == nil {
			err = os.Rename(path+".tmp", path)
		}
		if err != nil {
			report.StorageError = "Não foi possível salvar a conferência no perfil local."
		}
	}
	v.report = report
	return report
}

func (s *Studio) observeResults(ctx context.Context) {
	ticker := time.NewTicker(time.Minute)
	defer ticker.Stop()
	for {
		s.verifyResults(time.Now().In(zone))
		select {
		case <-ctx.Done():
			return
		case <-ticker.C:
		}
	}
}

func (s *Studio) verificationStatus(w http.ResponseWriter, r *http.Request) {
	date := r.URL.Query().Get("dia")
	if date != "" {
		if _, err := time.Parse("2006-01-02", date); err != nil {
			http.Error(w, "Use uma data no formato AAAA-MM-DD.", http.StatusBadRequest)
			return
		}
	}
	s.verification.Lock()
	report := s.verification.report
	historical, found := s.verification.Days[date]
	s.verification.Unlock()
	if date != "" {
		if !found {
			http.Error(w, "Sem conferência salva para esta data.", http.StatusNotFound)
			return
		}
		report.Days = []verificationDay{historical}
	}
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	json.NewEncoder(w).Encode(report)
}
