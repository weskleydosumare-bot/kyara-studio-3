//go:build windows

package main

import (
	"context"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

// Perfil descartável: usa o protocolo real de revogação e a limpeza real de
// stream_capture. Não carrega modelos, não acessa o YouTube e não abre o OBS.
func TestRecoveryWindowsEsperaLimpezaAntesDeSubstituirLeitor(t *testing.T) {
	s, _ := recoveryFixture(t)
	dir := filepath.Join(s.dir, "motor")
	if err := os.MkdirAll(dir, 0700); err != nil {
		t.Fatal(err)
	}
	python, err := exec.LookPath("python")
	if err != nil {
		t.Fatal("Python de homologação indisponível", err)
	}
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()
	if output, err := exec.CommandContext(ctx, python, "-m", "venv", "--without-pip", filepath.Join(dir, "venv")).CombinedOutput(); err != nil {
		t.Fatal("venv de ensaio", err, string(output))
	}
	for _, name := range []string{"config.py", "stream_capture.py"} {
		b, err := resources.ReadFile("motor/" + name)
		if err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(filepath.Join(dir, name), b, 0600); err != nil {
			t.Fatal(err)
		}
	}
	script := `import json,sys,time
from pathlib import Path
from urllib.request import Request,build_opener,ProxyHandler
from urllib.error import HTTPError
from stream_capture import iniciar_processo,encerrar_consultas
token=sys.stdin.readline().strip()
http=build_opener(ProxyHandler({}))
p=iniciar_processo([sys.executable,'-c','import time;time.sleep(45)'])
def post(data):
    req=Request(sys.argv[1]+'/api/worker',json.dumps(data).encode(),{'Content-Type':'application/json','X-Kyara':token})
    with http.open(req,timeout=2) as response:response.read()
try:
    post({'Key':'engine','Value':'Pronto','Ack':True})
    Path('ready.txt').write_text('pronto')
    while True:
        post({'Ack':True})
        time.sleep(.1)
except HTTPError as error:
    if error.code!=403:raise
finally:
    encerrar_consultas()
    p.wait(timeout=12)
    Path('released.txt').write_text('consultas encerradas')
`
	if err := os.WriteFile(filepath.Join(dir, "main.py"), []byte(script), 0600); err != nil {
		t.Fatal(err)
	}
	server := httptest.NewServer(s.routes())
	defer server.Close()
	s.address = strings.TrimPrefix(server.URL, "http://")
	done := make(chan error, 1)
	go func() { done <- s.process(ctx, dir, false) }()
	deadline := time.Now().Add(15 * time.Second)
	for {
		if _, err := os.Stat(filepath.Join(dir, "ready.txt")); err == nil {
			break
		}
		select {
		case err := <-done:
			t.Fatal("leitor saiu antes do ensaio", err)
		default:
		}
		if time.Now().After(deadline) {
			t.Fatal("o leitor não ficou pronto")
		}
		time.Sleep(25 * time.Millisecond)
	}
	s.retry <- struct{}{}
	select {
	case err := <-done:
		if err == nil || err.Error() != "reiniciar" {
			t.Fatal("reinício não confirmado", err)
		}
	case <-ctx.Done():
		t.Fatal("a limpeza não foi concluída")
	}
	if _, err := os.Stat(filepath.Join(dir, "released.txt")); err != nil {
		t.Fatal("supervisor liberou substituição antes da limpeza", err)
	}
}
