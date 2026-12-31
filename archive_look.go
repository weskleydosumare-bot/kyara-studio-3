package main

import (
	"errors"
	"fmt"
	"slices"
	"strconv"
	"strings"
	"time"
)

// Recupera apenas uma tabela completa da LOOK do dia anterior, lida de uma
// página datada. Não muda o Programa do OBS nem substitui um prêmio existente.
func (s *Studio) archiveLook(batch []Result, now time.Time) (bool, error) {
	if len(batch) != 7 {
		return false, errors.New("A tabela arquivada precisa das sete posições.")
	}
	slot := batch[0].Slot
	hour, err := strconv.Atoi(strings.TrimPrefix(slot.Name, "LOOK "))
	if err != nil || !strings.HasPrefix(slot.Name, "LOOK ") ||
		!slices.Contains([]int{7, 9, 11, 14, 16, 18, 19, 21, 23}, hour) ||
		slot.Name != fmt.Sprintf("LOOK %02d", hour) || slot.Time != fmt.Sprintf("%02d:20", hour) ||
		slot.Day != day(now.AddDate(0, 0, -1)) || slot.Source != "Portal · Loterias" || slot.Video != "" || !slot.valid() {
		return false, errors.New("Dia ou rodada do arquivo inválidos.")
	}
	rows := [8]Result{}
	for _, r := range batch {
		width := 4
		if r.Prize == 7 {
			width = 3
		}
		if r.Slot != slot || r.Prize < 1 || r.Prize > 7 || rows[r.Prize].Prize != 0 ||
			len(r.Number) != width || !digits.MatchString(r.Number) || r.Group != group(r.Number) ||
			r.Origin != "LOOK · Loterias · arquivo" || r.At != 0 || r.FirstAt != 0 {
			return false, errors.New("Posições ou números do arquivo inválidos.")
		}
		rows[r.Prize] = r
	}
	sum := 0
	for i := 1; i <= 5; i++ {
		n, _ := strconv.Atoi(rows[i].Number)
		sum += n
	}
	first, _ := strconv.Atoi(rows[1].Number)
	second, _ := strconv.Atoi(rows[2].Number)
	if rows[6].Number != fmt.Sprintf("%04d", sum%10000) ||
		rows[7].Number != fmt.Sprintf("%03d", first*second/1000%1000) {
		return false, errors.New("Sexto ou sétimo prêmio não conferem com a tabela arquivada.")
	}
	var present [8]bool
	for _, saved := range s.Results {
		if saved.Day != slot.Day || saved.Name != slot.Name {
			continue
		}
		if saved.Prize < 1 || saved.Prize > 7 || present[saved.Prize] {
			return false, errors.New("Confira a posição inválida ou repetida na rodada já salva.")
		}
		if saved.Number != rows[saved.Prize].Number {
			return false, errors.New("Arquivo diverge de prêmio já salvo; conferir sem substituição automática.")
		}
		present[saved.Prize] = true
	}
	missing := []Result{}
	for i := 1; i <= 7; i++ {
		if present[i] {
			continue
		}
		r := rows[i]
		r.At = now.UnixMilli()
		// O instante da primeira publicação histórica não é conhecido.
		// O horário nominal evita atribuir BINGO retroativo por suposição.
		r.FirstAt = slot.start().UnixMilli()
		missing = append(missing, r)
	}
	if len(missing) == 0 {
		return false, nil
	}
	before := s.Results
	s.Results = append(slices.Clone(s.Results), missing...)
	if err := s.save(); err != nil {
		s.Results = before
		return false, errors.New("Não foi possível gravar o arquivo no perfil local.")
	}
	return true, nil
}
