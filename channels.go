package main

import (
	"errors"
	"fmt"
	"maps"
	"math"
	"slices"
)

func validCrop(c [4]float64) bool {
	for _, value := range c {
		if math.IsNaN(value) || math.IsInf(value, 0) {
			return false
		}
	}
	return c == [4]float64{} || c[0] >= 0 && c[1] >= 0 && c[2] >= 0.03 && c[3] >= 0.03 &&
		c[0]+c[2] <= 1.00001 && c[1]+c[3] <= 1.00001
}

// A preferência troca a seleção de vídeo. Os horários e prêmios do dia
// permanecem disponíveis enquanto os catálogos são consultados novamente.
func (s *Studio) preferChannel(next string) error {
	if !slices.Contains(channels, next) {
		return errors.New("Escolha um dos canais da lista.")
	}
	if next == s.Settings.Channel {
		return nil
	}
	before := s.Data
	s.Crops = maps.Clone(before.Crops)
	if s.Crops == nil {
		s.Crops = make(map[string][4]float64)
	}
	s.Crops[before.Settings.Channel] = before.Settings.Crop
	s.Settings.Channel = next
	crop := s.Crops[next]
	if !validCrop(crop) {
		crop = [4]float64{}
	}
	s.Settings.Crop = crop
	if err := s.save(); err != nil {
		s.Data = before
		return errors.New("Não foi possível salvar o canal no perfil.")
	}
	s.markChannelChanged()
	return nil
}

func (s *Studio) markChannelChanged() {
	s.selection++
	s.reader = ""
	s.checked = 0
	for _, key := range []string{"ocr", "voice", "archive"} {
		s.status[key] = "Em espera"
	}
	if s.Settings.Running {
		s.status["youtube"] = "Consultando canal preferencial"
		s.status["agenda"] = "Atualizando canais"
	} else {
		s.status["youtube"] = "Pausado"
	}
}

func (s *Studio) saveChannelCrop(channel string, selection *uint64, crop [4]float64) error {
	if channel != s.Settings.Channel || selection == nil || *selection != s.selection {
		return errors.New("O canal mudou. Marque o recorte no quadro atual.")
	}
	if !validCrop(crop) {
		return errors.New("Recorte inválido. Selecione uma área maior na imagem.")
	}
	if crop != [4]float64{} && s.reader != channel {
		return errors.New("O recorte só pode ser aplicado no quadro do canal preferencial.")
	}
	before := s.Settings.Crop
	s.Settings.Crop = crop
	if err := s.save(); err != nil {
		s.Settings.Crop = before
		return errors.New("Não foi possível salvar o recorte.")
	}
	return nil
}

func previewFilename(selection uint64) string {
	if selection == 0 {
		return "frame.jpg"
	}
	return fmt.Sprintf("frame-%d.jpg", selection)
}
