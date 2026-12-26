package main

import (
	"encoding/json"
	"os"
	"path/filepath"
	"sort"
	"time"
)

// A importação contém só primeiros prêmios e não entra em Results nem em Hits.
type PriorWinner struct{ Day, Name, Number string }
type Delay struct {
	Group, Draws int
	AtLeast      bool
}
type PublicDelay struct{ Group, Days int }
type PublicRanking struct {
	Region, Day string
	Top         []PublicDelay
	received    time.Time
}

// O prazo de validade é medido na central, independentemente do relógio da fonte.
func (s *Studio) acceptRanking(p PublicRanking, now time.Time) bool {
	if p.Day != day(now) || (p.Region != "Rio" && p.Region != "LOOK") || len(p.Top) != 5 {
		return false
	}
	seen := [26]bool{}
	previous := 36500
	for _, item := range p.Top {
		if item.Group < 1 || item.Group > 25 || seen[item.Group] || item.Days < 0 || item.Days > previous {
			return false
		}
		seen[item.Group] = true
		previous = item.Days
	}
	if s.publicRanks == nil {
		s.publicRanks = make(map[string]PublicRanking)
	}
	p.received = now
	s.publicRanks[p.Region] = p
	return true
}

type Ranking struct {
	Public []PublicDelay `json:",omitempty"`
	Total  int
	Top    []Delay
}

var order = map[string]string{
	"PPT": "09:20", "PTM": "11:20", "PT": "14:20", "PTV": "16:20", "PTN": "18:20", "COR": "21:30",
	"LOOK 07": "07:20", "LOOK 09": "09:20", "LOOK 11": "11:20", "LOOK 14": "14:20",
	"LOOK 16": "16:20", "LOOK 18": "18:20", "LOOK 19": "19:20", "LOOK 21": "21:20", "LOOK 23": "23:20",
}

func (s *Studio) rankings(now time.Time) map[string]Ranking {
	today, cutoff := day(now), day(now.In(zone).AddDate(0, 0, -30))
	bySlot := map[string]Result{}
	for _, p := range s.archive {
		if p.Day >= today || p.Day < cutoff || order[p.Name] == "" || len(p.Number) != 4 || !digits.MatchString(p.Number) {
			continue
		}
		slot := Slot{Name: p.Name, Time: order[p.Name], Day: p.Day}
		if slot.valid() {
			bySlot[slot.key()] = Result{Slot: slot, Group: group(p.Number), Prize: 1}
		}
	}
	// A publicação do operador ou do leitor prevalece sobre o arquivo.
	for _, r := range s.Results {
		if r.Prize == 1 && r.Day >= cutoff && r.Day <= today && order[r.Name] != "" && r.Group >= 1 && r.Group <= 25 && r.valid() && !r.start().After(now) && r.At <= now.UnixMilli() {
			bySlot[r.key()] = r
		}
	}
	for _, q := range s.Pending {
		if q.Result.Prize == 1 {
			delete(bySlot, q.Result.key())
		}
	}
	regions := map[string][]Result{"Rio": {}, "LOOK": {}}
	for _, r := range bySlot {
		region := "Rio"
		if r.look() {
			region = "LOOK"
		}
		regions[region] = append(regions[region], r)
	}
	out := map[string]Ranking{}
	for region, rs := range regions {
		sort.Slice(rs, func(i, j int) bool {
			a, b := rs[i], rs[j]
			return a.Day+a.Time+a.Name > b.Day+b.Time+b.Name
		})
		delays := []Delay{}
		seen := [26]bool{}
		for i, r := range rs {
			if !seen[r.Group] {
				seen[r.Group] = true
				delays = append(delays, Delay{r.Group, i, false})
			}
		}
		// Quando o arquivo não alcança a última ocorrência, o atraso é um limite inferior.
		if len(rs) >= 25 {
			for i := 25; i > 0; i-- {
				if !seen[i] {
					delays = append(delays, Delay{i, len(rs), true})
				}
			}
		}
		top := []Delay{}
		for i := len(delays) - 1; i >= 0 && len(top) < 5; i-- {
			top = append(top, delays[i])
		}
		ranking := Ranking{Total: len(rs), Top: top}
		if p, ok := s.publicRanks[region]; ok && p.Day == today && !now.Before(p.received) && now.Sub(p.received) < 10*time.Minute {
			ranking.Public = p.Top
		}
		out[region] = ranking
	}
	return out
}

// Permite que a espera seja exibida logo na abertura, inclusive sem rede.
func (s *Studio) loadHistory() {
	file := filepath.Join(s.dir, "motor", "historico-primeiros.json")
	info, err := os.Stat(file)
	if err != nil || info.Size() > 131072 {
		return
	}
	data, err := os.ReadFile(file)
	var days map[string]map[string]string
	if err != nil || json.Unmarshal(data, &days) != nil {
		return
	}
	s.archive = nil
	for k, results := range days {
		if len(k) < 12 || k[10] != '/' {
			continue
		}
		for name, number := range results {
			if (k[11:] == "LOOK" && (Slot{Name: name}).look()) || (k[11:] == "Rio" && !(Slot{Name: name}).look()) {
				s.archive = append(s.archive, PriorWinner{k[:10], name, number})
			}
		}
	}
}
