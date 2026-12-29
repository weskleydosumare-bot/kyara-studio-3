package main

import (
	"fmt"
	"net/http"
	"path/filepath"
	"slices"
	"time"
)

func (s *Studio) mobileLocal(w http.ResponseWriter, r *http.Request) {
	if r.Host != s.address {
		mobileJSON(w, 403, map[string]string{"error": "Endereço local inválido"})
		return
	}
	if r.Method != "GET" {
		s.mobileSettings.Lock()
		defer s.mobileSettings.Unlock()
		if r.Header.Get("Origin") != "http://"+s.address {
			mobileJSON(w, 403, map[string]string{"error": "Origem inválida"})
			return
		}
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
			if !slices.Contains(mobileAddresses(), input.Address) {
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
	s.mobile.Lock()
	devices := []mobileDevice{}
	for _, device := range s.mobile.devices {
		devices = append(devices, device)
	}
	code := ""
	if s.mobile.code != "" && time.Now().Before(s.mobile.until) {
		code = fmt.Sprintf("KIARA2|%s|%d|%s|%s", s.mobile.address, mobilePort, s.mobile.fingerprint, s.mobile.code)
	}
	value := map[string]any{"enabled": s.mobile.server != nil, "addresses": mobileAddresses(), "devices": devices, "code": code, "expires": s.mobile.until.UnixMilli(), "problem": s.mobile.problem}
	s.mobile.Unlock()
	mobileJSON(w, 200, value)
}
