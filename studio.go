package main

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"sort"
	"strconv"
	"strings"
	"sync"
	"time"
	_ "time/tzdata"
)

const version = "3.0.18"
const handle = "@BomPalpiteOficial"

const (
	roundPreparation = 10 * time.Minute
	roundDisplay     = 30 * time.Minute
	finalResultHold  = 30 * time.Second
)

var channels = []string{handle, "@PalpiteDoPeba", "@CanalFelicidadeJB", "@FelipeJB123", "@JB.palpites", "@palpitesdoxerifaojb"}
var zone = func() *time.Location {
	z, e := time.LoadLocation("America/Fortaleza")
	if e != nil {
		return time.FixedZone("Fortaleza", -10800)
	}
	return z
}()

type Slot struct{ Name, Time, Day, Source, Video string }
type Result struct {
	Slot
	Prize   int
	Number  string
	Group   int
	Origin  string
	At      int64
	FirstAt int64 `json:",omitempty"`
}
type Guess struct {
	ID                     int64
	PlacedAt               int64 `json:",omitempty"`
	Day, Kind, Value, Slot string
	Game, Time             string `json:",omitempty"`
}
type Hit struct {
	Guess  Guess
	Result Result
	Bingo  bool
	Prizes []int `json:",omitempty"`
}
type Preferences struct {
	Remember, Startup                     bool
	Channel                               string
	Port                                  int
	Source                                string
	Switch, Alert, Voice, Launch, Running bool
	Crop                                  [4]float64
	BrowserPlayback                       bool `json:",omitempty"`
}
type Review struct {
	Result Result
	Note   string
}
type Data struct {
	Guardian   guardianOptions
	Pending    []Review
	Settings   Preferences
	Crops      map[string][4]float64 `json:",omitempty"`
	Schedule   []Slot
	Results    []Result
	Guesses    []Guess
	GuessEdits []guessEdit `json:",omitempty"`
	Music      Music

	MobileEnabled bool `json:",omitempty"`
	Visual        visualOptions
}
type Studio struct {
	recovery     guardianRecovery
	guardian     guardianJournal
	verification resultVerification
	guessNotice  guessParseNotice
	guardianOCR  sync.Mutex
	guardianAI   sync.Mutex
	guessImport  sync.Mutex
	updateMu     sync.Mutex
	manual       bool
	updating     bool
	autoAt       time.Time
	liveRounds   []Slot
	liveCapture  liveCapture
	archive      []PriorWinner
	publicRanks  map[string]PublicRanking

	mobile         mobileService
	mobileSettings sync.Mutex
	visualImport   sync.Mutex

	sync.Mutex
	Data
	dir, password, token, mode, address string
	bootID, captureID, previewID        string
	status                              map[string]string
	checked, pulse                      int64
	workerGeneration                    uint64
	workerReady, readerPulse, obsPulse  int64
	obsStatusAt                         int64
	last, conflict                      string
	retry, quit                         chan struct{}
}
type State struct {
	Partners   map[string]string `json:",omitempty"`
	Delays     map[string]Ranking
	VideoReady bool
	Channels   []string
	BootID     string
	CaptureID  string
	PreviewID  string
	Data
	Version, Day, Clock, Mode, Scene, Stage, Last, Conflict string
	Now, Checked                                            int64
	Focus                                                   *Slot
	Pair                                                    *Slot
	Next                                                    *Slot
	Hits                                                    []Hit
	LateHits                                                []Hit
	Picks                                                   guessSheet
	Status                                                  map[string]string
}

func defaults() Data {
	return Data{Guardian: guardianOptions{Automatic: true}, Settings: Preferences{Channel: handle, Port: 4455, Source: "Texto_Resultado", Voice: true, Running: true, Switch: true, Alert: true, Startup: true}, Music: Music{Volume: 25}}
}
func (s *Studio) save() error {
	data, err := json.MarshalIndent(s.Data, "", "  ")
	if err != nil {
		return err
	}
	p := filepath.Join(s.dir, "estudio.json")
	if err = os.WriteFile(p+".tmp", data, 0600); err != nil {
		return err
	}
	return os.Rename(p+".tmp", p)
}
func (s *Studio) load() error {
	s.Data = defaults()
	b, e := os.ReadFile(filepath.Join(s.dir, "estudio.json"))
	if errors.Is(e, os.ErrNotExist) {
		return nil
	}
	if e != nil {
		return e
	}
	if err := json.Unmarshal(b, &s.Data); err != nil {
		return err
	}
	if !slices.Contains(channels, s.Settings.Channel) {
		s.Settings.Channel = handle
		s.Settings.Crop = [4]float64{}
		s.Schedule = slices.DeleteFunc(s.Schedule, func(a Slot) bool { return a.Source != "Manual" })
		for i := range s.Results {
			s.Results[i].Video = ""
		}
		return s.save()
	}
	return nil
}
func day(t time.Time) string { return t.In(zone).Format("2006-01-02") }
func (a Slot) start() time.Time {
	t, _ := time.ParseInLocation("2006-01-02 15:04", a.Day+" "+a.Time, zone)
	return t
}
func (a Slot) valid() bool { return !a.start().IsZero() && a.Name != "" && len(a.Name) <= 35 }
func (a Slot) key() string { return a.Day + "/" + a.Name }
func (a Slot) look() bool  { return strings.HasPrefix(a.Name, "LOOK ") }
func (a Slot) rio() bool {
	return slices.Contains([]string{"PPT", "PTM", "PT", "PTV", "PTN", "COR"}, a.Name)
}
func (s *Studio) agenda(now time.Time) []Slot {
	slots := map[string]Slot{}
	for i := 0; i <= 1; i++ {
		d := now.AddDate(0, 0, i)
		{
			// Grade de reserva até a leitura dos títulos dos canais.
			seed := map[string]string{"PPT": "09:20", "PTM": "11:20", "PT": "14:20", "PTV": "16:20"}
			switch d.Weekday() {
			case time.Sunday:
			case time.Wednesday:
				seed["FEDERAL"] = "20:00"
				seed["COR"] = "21:30"
			case time.Saturday:
				seed["PTN"] = "18:20"
				seed["FEDERAL"] = "21:30"
			default:
				seed["PTN"] = "18:20"
				seed["COR"] = "21:30"
			}
			for n, h := range seed {
				a := Slot{n, h, day(d), "Estimativa · histórico", ""}
				slots[a.key()] = a
			}
		}
		// Grade da LOOK Goiás observada no projeto original. Fonte e horário
		// continuam identificados como estimativa até o resultado ser confirmado.
		for _, hour := range []string{"07", "09", "11", "14", "16", "18", "19", "21", "23"} {
			if hour == "18" && d.Weekday() == time.Sunday || hour == "19" && d.Weekday() != time.Saturday {
				continue
			}
			a := Slot{"LOOK " + hour, hour + ":20", day(d), "Estimativa · grade LOOK", ""}
			slots[a.key()] = a
		}
	}
	for _, a := range s.Schedule {
		if a.Day >= day(now) && a.Day <= day(now.AddDate(0, 0, 1)) {
			if key := a.key(); slots[key].Source != "Manual" {
				slots[key] = a
			}
		}
	}
	for _, r := range s.Results {
		if r.Day == day(now) {
			if _, ok := slots[r.key()]; !ok {
				a := r.Slot
				if a.Source == "Manual" {
					a.Source = "Resultado publicado"
				}
				slots[r.key()] = a
			}
		}
	}
	out := []Slot{}
	for _, a := range slots {
		out = append(out, a)
	}
	sort.Slice(out, func(i, j int) bool { return out[i].Day+out[i].Time+out[i].Name < out[j].Day+out[j].Time+out[j].Name })
	return out
}
func group(n string) int {
	x, _ := strconv.Atoi(n[len(n)-2:])
	if x == 0 {
		return 25
	}
	return (x-1)/4 + 1
}
func match(g Guess, r Result) (bool, bool) {
	if !guessApplies(g, r) || guessCombination(g.Kind) != 0 {
		return false, false
	}
	first := r.Prize == 1
	if g.Kind == "Grupo" {
		v, _ := strconv.Atoi(g.Value)
		hit := first && v == r.Group
		return hit, hit
	}
	hit := strings.HasSuffix(r.Number, g.Value)
	return hit, hit && first
}
func (s *Studio) state(now time.Time) State {
	return s.snapshot(now, true)
}
func (s *Studio) snapshot(now time.Time, display bool) State {
	now = now.In(zone)
	if !s.autoAt.IsZero() && !now.Before(s.autoAt) {
		s.mode = "auto"
		s.autoAt = time.Time{}
	}
	z := State{Channels: channels, BootID: s.bootID, CaptureID: s.captureID, PreviewID: s.previewID, Version: version, Now: now.UnixMilli(), Clock: now.Format("15:04:05"), Day: day(now), Mode: s.mode, Scene: "espera", Stage: "Espera", Status: s.status, Last: s.last, Checked: s.checked, Conflict: s.conflict, Hits: []Hit{}, LateHits: []Hit{}}
	z.Data = Data{Visual: s.Visual, Settings: s.Settings, Schedule: s.agenda(now), Results: []Result{}, Guesses: []Guess{}, Pending: []Review{}, Music: s.Music}
	for _, r := range s.Results {
		if r.Day == z.Day {
			z.Results = append(z.Results, r)
		}
	}
	pairs := pairedSlots(z.Schedule)
	if display {
		z.Partners = make(map[string]string, len(pairs))
		for k, other := range pairs {
			z.Partners[k] = other.key()
		}
		z.Status = s.displayStatus()
		s.fillDisplay(&z, now)
	}
	sort.SliceStable(z.Results, func(i, j int) bool {
		a, b := z.Results[i], z.Results[j]
		if a.Time == b.Time {
			return a.Prize < b.Prize
		}
		return a.Time > b.Time
	})
	for _, a := range z.Schedule {
		delta := now.Sub(a.start())
		if delta < 0 && z.Next == nil {
			z.Next = &a
		}
		if delta >= -roundPreparation && delta < roundDisplay {
			z.Focus = &a
		}
	}
	// Fora da janela, o atalho Resultados mostra a rodada publicada mais recente.
	// Recalcular a cada leitura evita prender o placar numa rodada anterior.
	if z.Mode == "resultados" && z.Focus == nil {
		z.Focus = z.Next
		for _, a := range z.Schedule {
			if a.Day == z.Day && !a.start().After(now) && slices.ContainsFunc(z.Results, func(r Result) bool { return r.key() == a.key() }) {
				z.Focus = &a
			}
		}
	}
	if z.Mode == "espera" {
		z.Focus = nil
	}
	live := z.Mode != "espera" && s.Settings.Running && len(s.liveRounds) > 0 && s.liveRounds[0].Day == z.Day
	complete := false
	if live {
		focus := &s.liveRounds[0]
		var pair *Slot
		if len(s.liveRounds) > 1 {
			pair = &s.liveRounds[1]
		} else {
			pair = partner(*focus, pairs)
		}
		last, finished := completedPositions(z.Results, *focus, pair)
		inWindow := z.Focus != nil && (z.Focus.key() == focus.key() || pair != nil && z.Focus.key() == pair.key())
		recent := last > 0 && z.Now < last+finalResultHold.Milliseconds()
		// O vídeo pode continuar no ar com o placar antigo depois da apuração.
		live = z.Mode == "resultados" || !finished || inWindow || recent
		if live {
			z.Focus, z.Pair, complete = focus, pair, finished
		}
	}
	if z.Focus == nil {
		return z
	}
	if !live {
		z.Pair = partner(*z.Focus, pairs)
		_, complete = completedPositions(z.Results, *z.Focus, z.Pair)
	}
	start := z.Focus.start()
	if z.Pair != nil && z.Pair.start().Before(start) {
		start = z.Pair.start()
	}
	z.Scene = "resultados"
	switch {
	case !live && now.Before(start):
		z.Stage = "Preparação"
	case complete:
		z.Stage = "Concluída"
	default:
		z.Stage = "Apuração"
	}
	return z
}

func completedPositions(results []Result, focus Slot, pair *Slot) (int64, bool) {
	const allPrizes = (1 << 7) - 1
	var primary, secondary uint8
	var last int64
	for _, r := range results {
		if r.Day != focus.Day || r.Prize < 1 || r.Prize > 7 {
			continue
		}
		switch {
		case r.Name == focus.Name:
			primary |= 1 << (r.Prize - 1)
		case pair != nil && r.Name == pair.Name && r.Day == pair.Day:
			secondary |= 1 << (r.Prize - 1)
		default:
			continue
		}
		last = max(last, r.At)
	}
	return last, primary == allPrizes && (pair == nil || secondary == allPrizes)
}

func (r Result) firstPublishedAt() int64 {
	if r.FirstAt != 0 {
		return r.FirstAt
	}
	if r.At != 0 {
		return r.At
	}
	// Perfis antigos sem hora de publicação usam a hora original da rodada.
	return r.start().UnixMilli()
}

func (z *State) addHit(hit Hit, firstPublished int64) {
	placed := hit.Guess.PlacedAt
	if placed == 0 {
		placed = hit.Guess.ID
	}
	if placed >= firstPublished {
		hit.Bingo = false
		z.LateHits = append(z.LateHits, hit)
		return
	}
	if strings.HasSuffix(hit.Result.Origin, " · arquivo") {
		hit.Bingo = false
	}
	z.Hits = append(z.Hits, hit)
}

func (s *Studio) fillDisplay(z *State, now time.Time) {
	for _, pending := range s.Pending {
		if pending.Result.Day == z.Day {
			z.Pending = append(z.Pending, pending)
		}
	}
	z.Guesses = guessesForDay(s.Guesses, z.Day)
	z.Picks = s.guessSheet(z.Day, z.Guesses)
	firstPublished := make(map[string]int64)
	for _, r := range z.Results {
		published := r.firstPublishedAt()
		if firstPublished[r.Name] == 0 || published < firstPublished[r.Name] {
			firstPublished[r.Name] = published
		}
	}
	for _, r := range z.Results {
		for _, g := range z.Guesses {
			if ok, bingo := match(g, r); ok {
				z.addHit(Hit{Guess: g, Result: r, Bingo: bingo}, firstPublished[r.Name])
			}
		}
	}
	s.fillCombinationHits(z, firstPublished)
	z.Delays = s.rankings(now)
	if file, err := os.Stat(filepath.Join(s.dir, "media", "kiara.webm")); err == nil && file.Mode().IsRegular() && file.Size() > 0 {
		z.VideoReady = true
	}
}

func absDuration(v time.Duration) time.Duration {
	if v < 0 {
		return -v
	}
	return v
}

var digits = regexp.MustCompile("^[0-9]+$")

func validGuess(g Guess) bool {
	if !validGuessScope(g) {
		return false
	}
	if size := guessCombination(g.Kind); size != 0 {
		parts := strings.Split(g.Value, "-")
		if len(parts) != size {
			return false
		}
		for i, part := range parts {
			if len(part) != 2 || !digits.MatchString(part) || i > 0 && parts[i-1] >= part || guessGroupCombination(g.Kind) && (part < "01" || part > "25") {
				return false
			}
		}
		return true
	}
	n := map[string]int{"Grupo": 2, "Dezena": 2, "Centena": 3, "Milhar": 4}[g.Kind]
	return len(g.Value) == n && digits.MatchString(g.Value) && (g.Kind != "Grupo" || g.Value >= "01" && g.Value <= "25")
}

func (s *Studio) guess(g Guess, now time.Time) error {
	if !validGuess(g) {
		return errors.New("Confira os algarismos do palpite.")
	}
	g.Day = day(now)
	g.PlacedAt = now.UnixMilli()
	g.ID = g.PlacedAt
	if len(guessesForDay(s.Guesses, g.Day)) >= 500 {
		return errors.New("A lista aceita até 500 palpites por dia.")
	}
	for _, v := range s.Guesses {
		if v.Day == g.Day && v.identity() == g.identity() {
			return errors.New("Este palpite já está na lista.")
		}
		if v.ID >= g.ID {
			g.ID = v.ID + 1
		}
	}
	s.Guesses = append(s.Guesses, g)
	return nil
}

func (s *Studio) addGuesses(list []Guess, now time.Time) error {
	if len(list) < 1 || len(list) > 25 {
		return errors.New("Selecione de um a 25 palpites.")
	}
	previous := s.Guesses
	for _, g := range list {
		if g.Slot != "" && !slices.ContainsFunc(s.agenda(now), func(slot Slot) bool {
			return slot.Day == day(now) && slot.Name == g.Slot && slot.start().After(now)
		}) {
			s.Guesses = previous
			return errors.New("Escolha uma rodada de hoje que ainda não começou.")
		}
		if err := s.guess(g, now); err != nil {
			s.Guesses = previous
			return err
		}
	}
	if err := s.save(); err != nil {
		s.Guesses = previous
		return errors.New("Não foi possível salvar os palpites no perfil local.")
	}
	return nil
}

func (s *Studio) record(r Result, now time.Time, replace bool) (bool, error) {
	return s.recordPrize(r, now, replace, false)
}

// Confere o sexto prêmio lido; não cria um resultado quando ele está ausente.
func (s *Studio) sixthMatches(r Result) bool {
	if r.Prize != 6 || len(r.Number) != 4 {
		return false
	}
	first := map[int]string{}
	for _, v := range s.Results {
		if v.key() == r.key() && v.Prize >= 1 && v.Prize <= 5 {
			first[v.Prize] = v.Number
		}
	}
	if len(first) != 5 {
		return false
	}
	total := 0
	for _, text := range first {
		value, err := strconv.Atoi(text)
		if err != nil {
			return false
		}
		total += value
	}
	return r.Number == fmt.Sprintf("%04d", total%10000)
}

func (r Result) productSeventh() bool {
	return r.Prize == 7 && (r.rio() || r.look())
}

// O produto só confere uma centena observada. A Federal tem outra regra.
func (s *Studio) seventhMatches(r Result) bool {
	if !r.productSeventh() || len(r.Number) != 3 {
		return false
	}
	var pair [2]string
	for _, v := range s.Results {
		if v.key() == r.key() && (v.Prize == 1 || v.Prize == 2) {
			if pair[v.Prize-1] != "" || len(v.Number) != 4 || !digits.MatchString(v.Number) {
				return false
			}
			pair[v.Prize-1] = v.Number
		}
	}
	first, err1 := strconv.Atoi(pair[0])
	second, err2 := strconv.Atoi(pair[1])
	return err1 == nil && err2 == nil && r.Number == fmt.Sprintf("%03d", first*second/1000%1000)
}

// Só repara um OCR provisório se uma nova leitura observada conferir com a rodada.
func (s *Studio) canRepairOCR(saved, observed Result) bool {
	if !strings.HasPrefix(saved.Origin, "OCR") || !(strings.HasPrefix(observed.Origin, "OCR") ||
		strings.HasPrefix(observed.Origin, "Rio · ") || strings.HasPrefix(observed.Origin, "LOOK · ")) {
		return false
	}
	return s.sixthMatches(observed) && !s.sixthMatches(saved) ||
		s.seventhMatches(observed) && !s.seventhMatches(saved)
}

func (s *Studio) recordPrize(r Result, now time.Time, replace, live bool) (bool, error) {
	if !r.valid() || r.Day != day(now) || !digits.MatchString(r.Number) || len(r.Number) < 3 || len(r.Number) > 5 || r.Prize < 1 || r.Prize > 7 {
		return false, errors.New("Confira a rodada, a posição e o número.")
	}
	if !live && r.start().After(now) {
		return false, errors.New("Aguarde o horário da rodada para publicar.")
	}
	r.Group = group(r.Number)
	r.At = now.UnixMilli()
	for i, v := range s.Results {
		if r.key() == v.key() && r.Prize == v.Prize {
			if v.Number == r.Number {
				return false, nil
			}
			if !replace {
				s.conflict = fmt.Sprintf("%s · %dº prêmio · recebido %s, salvo %s. Confira em Resultados.", r.Name, r.Prize, r.Number, v.Number)
				return false, errors.New("Já existe um resultado diferente. Marque a opção de correção para substituir.")
			}
			r.FirstAt = v.firstPublishedAt()
			s.Results = slices.Clone(s.Results)
			s.Results[i] = r
			s.conflict = ""
			return true, nil
		}
	}
	// Na primeira publicação só vale o instante registrado pela central em At.
	r.FirstAt = 0
	s.Results = append(s.Results, r)
	return true, nil
}
func (s *Studio) slot(a Slot) bool {
	if !a.valid() {
		return false
	}
	// Guarde o anúncio mais recente mesmo durante o ajuste manual.
	// A remoção do ajuste revela o horário e o vídeo sem consultar o canal.
	for i, v := range s.Schedule {
		if v.key() != a.key() || (v.Source == "Manual") != (a.Source == "Manual") {
			continue
		}
		if v == a || strings.HasPrefix(v.Source, "Canal") && strings.HasPrefix(a.Source, "Estimativa") {
			return false
		}
		s.Schedule[i] = a
		return true
	}
	s.Schedule = append(s.Schedule, a)
	return true
}

// Os atalhos de cena só valem até a preparação da próxima rodada.
func (s *Studio) setScene(mode string, now time.Time) {
	s.mode = mode
	s.autoAt = time.Time{}
	if mode == "auto" {
		return
	}
	schedule := s.agenda(now.In(zone))
	pairs := pairedSlots(schedule)
	for _, a := range schedule {
		// A segunda hora da mesma dupla não inicia outra preparação.
		if other, ok := pairs[a.key()]; ok && other.start().Before(a.start()) {
			continue
		}
		prepare := a.start().Add(-roundPreparation)
		if prepare.After(now) {
			s.autoAt = prepare
			break
		}
	}
}
