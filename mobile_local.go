package main

import (
	"cmp"
	"fmt"
	"net/http"
	"path/filepath"
	"slices"
	"time"
)

const mobileDevicesUnavailable = "Não foi possível ler os pareamentos no PC"

func (s *Studio) mobileLocal(w http.ResponseWriter, r *http.Request) {
	if r.Host != s.address {
		mobileJSON(w, 403, map[string]string{"error": "Endereço local inválido"})
		return
	}
	if r.Method != "GET" && r.Header.Get("Origin") != "http://"+s.address {
		mobileJSON(w, 403, map[string]string{"error": "Origem inválida"})
		return
	}
	if r.Method != "GET" {
		s.mobileSettings.Lock()
		defer s.mobileSettings.Unlock()
		var input struct{ Op, Address, ID string }
		if !mobileRead(w, r, &input, 2048) {
			return
		}
		switch input.Op {
		case "enable":
			if err := s.startMobile(); err != nil {
				mobileJSON(w, 409, map[string]string{"error": err.Error()})
				return
			}
			s.Lock()
			previous := s.MobileEnabled
			s.MobileEnabled = true
			err := s.save()
			if err != nil {
				s.MobileEnabled = previous
			}
			s.Unlock()
			if err != nil {
				s.stopMobile()
				mobileJSON(w, 500, map[string]string{"error": "Não foi possível salvar a conexão"})
				return
			}
		case "disable":
			s.Lock()
			previous := s.MobileEnabled
			s.MobileEnabled = false
			err := s.save()
			if err != nil {
				s.MobileEnabled = previous
			}
			s.Unlock()
			if err != nil {
				mobileJSON(w, 500, map[string]string{"error": "Não foi possível salvar a conexão"})
				return
			}
			s.stopMobile()
		case "pair":
			if !slices.Contains(s.mobile.addresses(), input.Address) {
				mobileJSON(w, 400, map[string]string{"error": "Escolha um endereço deste PC"})
				return
			}
			s.mobile.Lock()
			if s.mobile.server == nil {
				s.mobile.Unlock()
				mobileJSON(w, 409, map[string]string{"error": "Ative a conexão primeiro"})
				return
			}
			s.mobile.code, s.mobile.address, s.mobile.until = mobileSecret(32), input.Address, time.Now().Add(5*time.Minute)
			s.mobile.Unlock()
		case "revoke":
			s.mobile.Lock()
			if s.mobile.devices == nil && s.loadMobileDevices() != nil {
				s.mobile.Unlock()
				mobileJSON(w, 500, map[string]string{"error": mobileDevicesUnavailable})
				return
			}
			before := s.mobile.devices
			next := map[string]mobileDevice{}
			for key, device := range before {
				if device.ID != input.ID {
					next[key] = device
				}
			}
			err := mobileWrite(filepath.Join(s.dir, "mobile-pareamentos.json"), next)
			if err == nil {
				s.mobile.devices = next
				for key, ticket := range s.mobile.tickets {
					if _, exists := next[ticket.Token]; !exists {
						delete(s.mobile.tickets, key)
					}
				}
			}
			s.mobile.Unlock()
			if err != nil {
				mobileJSON(w, 500, map[string]string{"error": "Não foi possível revogar o aparelho"})
				return
			}
		default:
			mobileJSON(w, 400, map[string]string{"error": "Operação desconhecida"})
			return
		}
	}
	s.Lock()
	configured := s.MobileEnabled
	s.Unlock()
	s.mobile.Lock()
	problem := ""
	if configured {
		problem = s.mobile.problem
	}
	if s.mobile.devices == nil && s.loadMobileDevices() != nil {
		problem = mobileDevicesUnavailable
	}
	devices := []mobileDevice{}
	for _, device := range s.mobile.devices {
		devices = append(devices, device)
	}
	// A consulta periódica não deve mudar a ordem dos botões de revogação.
	slices.SortFunc(devices, func(a, b mobileDevice) int {
		return cmp.Or(cmp.Compare(a.At, b.At), cmp.Compare(a.ID, b.ID))
	})
	code := ""
	if s.mobile.code != "" && time.Now().Before(s.mobile.until) {
		code = fmt.Sprintf("KIARA2|%s|%d|%s|%s", s.mobile.address, s.mobile.port, s.mobile.fingerprint, s.mobile.code)
	}
	value := map[string]any{
		"enabled": s.mobile.server != nil, "configured": configured,
		"addresses": s.mobile.addresses(), "devices": devices, "code": code,
		"expires": s.mobile.until.UnixMilli(), "problem": problem,
	}
	s.mobile.Unlock()
	mobileJSON(w, 200, value)
}
