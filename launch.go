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
func motorEnvironment() []string {
	return append(os.Environ(), "PYTHONUTF8=1", "PYTHONIOENCODING=utf-8", "PYTHONNOUSERSITE=1", "PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True", "HF_HUB_DISABLE_SYMLINKS_WARNING=1")
}

// A conexão e a cena chegam em mensagens separadas de cada motor.
func (s *Studio) awaitOBS() {
	s.obsStatusAt = 0
	s.programPending = true
}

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
		s.workerGeneration++
		s.workerReady, s.pulse, s.readerPulse, s.obsPulse = 0, 0, 0, 0
		s.awaitOBS()
		cmd.Stdin = strings.NewReader(s.token + "\n")
		s.Unlock()
		defer func() {
			s.Lock()
			// Recuse também confirmações em trânsito depois de uma queda.
			s.token = ""
			s.awaitOBS()
			if resume, completed := s.liveRecovery(time.Now(), nil); resume == nil && completed == nil {
				s.liveRounds = nil
				s.liveCapture = liveCapture{}
			}
			s.Unlock()
		}()
	}
	hide(cmd)
	cmd.Env = motorEnvironment()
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
	retiring := false
	var retirement *time.Timer
	var retirementExpired <-chan time.Time
	defer func() {
		if retirement != nil {
			retirement.Stop()
		}
	}()
	for {
		select {
		case e = <-done:
			if retiring {
				return fmt.Errorf("reiniciar")
			}
			return e
		case <-ctx.Done():
			cancel()
			<-done
			return ctx.Err()
		case <-s.retry:
			if !setup && !retiring {
				// A revogação faz o leitor limpar consultas e FFmpeg antes de
				// sair. Matar a árvore inteira poderia encerrar o OBS que ele abriu.
				s.Lock()
				s.token = rand.Text()
				s.awaitOBS()
				s.status["engine"] = "Encerrando leitor para reconectar"
				s.Unlock()
				retiring = true
				retirement = time.NewTimer(30 * time.Second)
				retirementExpired = retirement.C
			}
		case <-retirementExpired:
			retirementExpired = nil
			// Se não houve confirmação da saída, não abra um segundo leitor.
			// O supervisor continua aguardando o processo, sem tocar no OBS.
			s.set("engine", "Falha ao encerrar leitor · aguardando liberação")
		case <-tick.C:
			if setup {
				if b, err := os.ReadFile(filepath.Join(dir, "etapa.txt")); err == nil {
					s.set("engine", strings.TrimSpace(string(b)))
				}
			}
		}
	}
}

func retryDelay(base time.Duration, attempts int) time.Duration {
	return base << min(max(attempts-1, 0), 4)
}

// Ao aguardar a nova tentativa automática, o botão da central pode antecipá-la.
func (s *Studio) waitRetry(ctx context.Context, delay time.Duration) bool {
	timer := time.NewTimer(delay)
	defer timer.Stop()
	select {
	case <-timer.C:
	case <-ctx.Done():
	case <-s.retry:
		return true
	}
	return false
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
	fails, setupFails := 0, 0
	repaired := false
	for ctx.Err() == nil {
		_, a := os.Stat(ready)
		_, b := os.Stat(filepath.Join(dir, "venv", "Scripts", "python.exe"))
		if a != nil || b != nil {
			s.set("engine", "Preparando componentes")
			if e := s.process(ctx, dir, true); e != nil {
				if ctx.Err() != nil {
					return
				}
				log.Print(e)
				setupFails++
				delay := retryDelay(15*time.Second, setupFails)
				stage, _ := os.ReadFile(filepath.Join(dir, "etapa.txt"))
				s.set("engine", fmt.Sprintf("Falha · %s · nova tentativa em %s", strings.TrimSpace(string(stage)), delay))
				s.waitRetry(ctx, delay)
				continue
			}
			setupFails = 0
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
			repaired = false
		}
		fails++
		delay := retryDelay(5*time.Second, fails)
		if fails < 3 {
			s.set("engine", "Reconectando leitor")
		} else {
			s.set("engine", fmt.Sprintf("Falha no leitor · nova tentativa em %s", delay))
		}
		manual := s.waitRetry(ctx, delay)
		if ctx.Err() != nil {
			return
		}
		if (manual && fails >= 3) || (fails >= 5 && !repaired) {
			if e := os.Remove(ready); e != nil && !os.IsNotExist(e) {
				log.Print("Preparação do reparo: ", e)
			} else {
				repaired = true
				fails = 0
			}
		}
	}
}
