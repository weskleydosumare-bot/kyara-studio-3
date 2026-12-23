package main

import (
	"context"
	"crypto/rand"
	"fmt"
	"log"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"time"
)

func (s *Studio) set(key, value string) { s.Lock(); s.status[key] = value; s.Unlock() }
func (s *Studio) process(ctx context.Context, dir string, setup bool) error {
	child, cancel := context.WithCancel(ctx)
	defer cancel()
	var cmd *exec.Cmd
	if setup {
		cmd = exec.CommandContext(child, "cmd.exe", "/d", "/c", "instalar.bat")
	} else {
		cmd = exec.CommandContext(child, filepath.Join(dir, "venv", "Scripts", "python.exe"), "-u", "main.py", "http://"+s.address)
		s.Lock()
		s.token = rand.Text()
		cmd.Stdin = strings.NewReader(s.token + "\n")
		s.Unlock()
	}
	hide(cmd)
	cmd.Env = append(os.Environ(), "PYTHONUTF8=1", "PYTHONIOENCODING=utf-8", "PYTHONNOUSERSITE=1", "PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True", "HF_HUB_DISABLE_SYMLINKS_WARNING=1")
	cmd.Dir = dir
	if !setup {
		ext := []string{filepath.Join(os.Getenv("LOCALAPPDATA"), "Microsoft", "WinGet", "Links"), filepath.Join(os.Getenv("ProgramFiles"), "WinGet", "Links"), filepath.Join(os.Getenv("USERPROFILE"), ".deno", "bin")}
		cmd.Env = append(cmd.Env, "PATH="+strings.Join(ext, ";")+";"+os.Getenv("PATH"))
	}
	f, e := os.OpenFile(filepath.Join(s.dir, "motor.log"), os.O_CREATE|os.O_WRONLY|os.O_APPEND, 0600)
	if e != nil {
		return e
	}
	defer f.Close()
	cmd.Stdout = f
	cmd.Stderr = f
	if e = cmd.Start(); e != nil {
		return e
	}
	done := make(chan error, 1)
	go func() { done <- cmd.Wait() }()
	tick := time.NewTicker(time.Second)
	defer tick.Stop()
	for {
		select {
		case e = <-done:
			return e
		case <-ctx.Done():
			return ctx.Err()
		case <-s.retry:
			if !setup {
				cancel()
				<-done
				return fmt.Errorf("reiniciar")
			}
		case <-tick.C:
			if setup {
				if b, err := os.ReadFile(filepath.Join(dir, "etapa.txt")); err == nil {
					s.set("engine", strings.TrimSpace(string(b)))
				}
			}
		}
	}
}
func (s *Studio) supervise(ctx context.Context) {
	dir := filepath.Join(s.dir, "motor")
	if err := os.MkdirAll(dir, 0700); err != nil {
		s.set("engine", "Falha ao abrir pasta")
		return
	}
	entries, _ := resources.ReadDir("motor")
	for _, v := range entries {
		b, _ := resources.ReadFile("motor/" + v.Name())
		if v.Name() == "config.py" {
			if prev, e := os.ReadFile(filepath.Join(dir, v.Name())); e == nil && strings.Contains(string(prev), "MODO_PLACAR =") {
				continue
			}
		}
		if strings.HasSuffix(v.Name(), ".bat") {
			b = []byte(strings.ReplaceAll(strings.ReplaceAll(string(b), "\r\n", "\n"), "\n", "\r\n"))
		}
		if e := os.WriteFile(filepath.Join(dir, v.Name()), b, 0600); e != nil {
			s.set("engine", "Falha ao preparar arquivos")
			return
		}
	}
	ready := filepath.Join(dir, "pronto-3.0-look")
	fails := 0
	for ctx.Err() == nil {
		_, a := os.Stat(ready)
		_, b := os.Stat(filepath.Join(dir, "venv", "Scripts", "python.exe"))
		if a != nil || b != nil {
			s.set("engine", "Preparando componentes")
			if e := s.process(ctx, dir, true); e != nil {
				log.Print(e)
				stage, _ := os.ReadFile(filepath.Join(dir, "etapa.txt"))
				s.set("engine", "Falha · "+strings.TrimSpace(string(stage)))
				select {
				case <-ctx.Done():
					return
				case <-s.retry:
					continue
				}
			}
		}
		s.set("engine", "Carregando leitor")
		start := time.Now()
		err := s.process(ctx, dir, false)
		if ctx.Err() != nil {
			return
		}
		log.Print("Leitor encerrado ", err)
		if err != nil && err.Error() == "reiniciar" {
			continue
		}
		if time.Since(start) > time.Minute {
			fails = 0
		}
		fails++
		if fails >= 3 {
			s.set("engine", "Falha · use Reparar motor")
			select {
			case <-ctx.Done():
				return
			case <-s.retry:
				os.Remove(ready)
				fails = 0
			}
		} else {
			s.set("engine", "Reconectando leitor")
			select {
			case <-time.After(5 * time.Second):
			case <-ctx.Done():
				return
			case <-s.retry:
			}
		}
	}
}
