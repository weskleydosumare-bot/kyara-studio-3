package main

import (
	"crypto/sha256"
	"fmt"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestHistoricoDoProgramaProtegeOPerfil(t *testing.T) {
	s := &Studio{dir: t.TempDir(), address: "127.0.0.1:18863"}
	routes := s.routes()
	get := func(path string, code int) string {
		t.Helper()
		w := httptest.NewRecorder()
		routes.ServeHTTP(w, httptest.NewRequest("GET", "http://"+s.address+"/api/guardian/programa"+path, nil))
		if w.Code != code {
			t.Fatalf("%s %d", path, w.Code)
		}
		return w.Body.String()
	}
	if strings.TrimSpace(get("", 200)) != "[]" {
		t.Fatal("perfil vazio")
	}
	folder := filepath.Join(s.dir, "guardian-programa")
	if err := os.Mkdir(folder, 0700); err != nil {
		t.Fatal(err)
	}
	png := "\x89PNG\r\n\x1a\nprova"
	id := fmt.Sprintf("%x", sha256.Sum256([]byte(png)))
	put := func(name, body string) {
		t.Helper()
		if err := os.WriteFile(filepath.Join(folder, name), []byte(body), 0600); err != nil {
			t.Fatal(err)
		}
	}
	put(id+".png", png)
	put(id+".json", fmt.Sprintf(`{"SHA256":"%s","Scene":"Kyara 3 | Resultados","At":10,"Rounds":[{"Name":"PTV","Prizes":[{"Number":"099","Origin":"OCR"}]}],"password":"sigiloso"}`, id))
	if list := get("", 200); !strings.Contains(list, "099") || strings.Contains(list, "sigiloso") {
		t.Fatal(list)
	}
	if get("/"+id, 200) != png {
		t.Fatal("imagem alterada")
	}
	get("/estudio.json", 404)
	put(id+".png", png+"alterada")
	get("/"+id, 409)
}
