package main

import (
	"bytes"
	"context"
	"encoding/json"
	"image"
	_ "image/jpeg"
	_ "image/png"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"strings"
	"time"
)

func guardianSlot(name, day, clock string) (Slot, bool) {
	test := Slot{Name: name, Day: day, Time: clock}
	if len(day) != 10 || len(clock) != 5 || !test.valid() {
		return test, false
	}
	if name == "LOOK" {
		test.Name += " " + clock[:2]
	}
	return test, name == "FEDERAL" || order[test.Name] != ""
}

func (s *Studio) guardianReadImage(w http.ResponseWriter, r *http.Request) {
	if !s.guardianOrigin(w, r) {
		return
	}
	q := r.URL.Query()
	slot, valid := guardianSlot(q.Get("rodada"), q.Get("data"), q.Get("hora"))
	channel := q.Get("canal")
	if !valid || !slices.Contains(channels, channel) {
		http.Error(w, "Confira o canal, a rodada, a data e o horário.", http.StatusBadRequest)
		return
	}
	if !s.guardianOCR.TryLock() {
		http.Error(w, "Já há um ensaio de OCR em andamento.", http.StatusConflict)
		return
	}
	defer s.guardianOCR.Unlock()

	data, err := readLimited(r.Body, 8<<20)
	if err != nil {
		http.Error(w, "Escolha uma imagem de até 8 MB.", http.StatusRequestEntityTooLarge)
		return
	}
	size, _, err := image.DecodeConfig(bytes.NewReader(data))
	if err != nil || size.Width < 32 || size.Height < 18 || size.Width > 6000 || size.Height > 4000 ||
		int64(size.Width)*int64(size.Height) > 16000000 {
		http.Error(w, "Use uma imagem JPEG ou PNG com até 16 megapixels.", http.StatusBadRequest)
		return
	}
	dir, err := os.MkdirTemp("", "kyara-guardian-")
	if err != nil {
		http.Error(w, "Não foi possível preparar o ensaio.", http.StatusInternalServerError)
		return
	}
	defer os.RemoveAll(dir)
	diskImage := filepath.Join(dir, "imagem")
	if err = os.WriteFile(diskImage, data, 0600); err != nil {
		http.Error(w, "Não foi possível preparar a imagem.", http.StatusInternalServerError)
		return
	}

	// O ensaio usa o mesmo leitor do motor e recebe a imagem por um caminho privado.
	// Esse processo não recebe o token do leitor, a senha do OBS ou resultados.
	motor := filepath.Join(s.dir, "motor")
	runtime := filepath.Join(motor, "venv", "Scripts", "python.exe")
	if _, err = os.Stat(runtime); err != nil {
		http.Error(w, "O motor de OCR ainda não foi preparado neste perfil.", http.StatusServiceUnavailable)
		return
	}
	// Use o ensaio incorporado. Assim perfis iniciados em modo de teste também o encontram.
	script, err := resources.ReadFile("motor/guardian_ocr.py")
	if err != nil || os.WriteFile(filepath.Join(dir, "ensaio.py"), script, 0600) != nil {
		http.Error(w, "Não foi possível preparar o ensaio.", http.StatusInternalServerError)
		return
	}
	ctx, cancel := context.WithTimeout(r.Context(), 80*time.Second)
	defer cancel()
	args, _ := json.Marshal(slot)
	cmd := exec.CommandContext(ctx, runtime, "-I", filepath.Join(dir, "ensaio.py"), motor, diskImage, channel, string(args))
	cmd.Dir = dir
	cmd.Env = motorEnvironment()
	hide(cmd)
	out, err := cmd.Output()
	if ctx.Err() != nil {
		http.Error(w, "O motor excedeu o tempo de leitura da amostra.", http.StatusGatewayTimeout)
		return
	}
	if err != nil {
		http.Error(w, "O OCR não conseguiu ler a amostra. Confira o estado do motor.", http.StatusUnprocessableEntity)
		return
	}
	for _, line := range strings.Split(string(out), "\n") {
		if payload, ok := strings.CutPrefix(strings.TrimSpace(line), "GUARDIAN "); ok && json.Valid([]byte(payload)) {
			w.Header().Set("Content-Type", "application/json; charset=utf-8")
			w.Write([]byte(payload))
			return
		}
	}
	http.Error(w, "O motor não retornou a conferência da amostra.", http.StatusUnprocessableEntity)
}
