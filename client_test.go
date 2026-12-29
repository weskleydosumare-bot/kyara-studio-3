package main

import (
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

type pausedResponse struct {
	*httptest.ResponseRecorder
	started, resume chan struct{}
}

func (w *pausedResponse) Write(b []byte) (int, error) {
	close(w.started)
	<-w.resume
	return w.ResponseRecorder.Write(b)
}

type pausedUpload struct {
	io.Reader
	started, resume chan struct{}
}

func (b *pausedUpload) Read(p []byte) (int, error) {
	if b.started != nil {
		close(b.started)
		b.started = nil
		<-b.resume
	}
	return b.Reader.Read(p)
}

func TestClienteLentoNaoTravaLeitor(t *testing.T) {
	for _, mode := range []string{"upload", "download"} {
		t.Run(mode, func(t *testing.T) {
			s := &Studio{Data: defaults(), mode: "auto", status: map[string]string{}, token: "interno", address: "127.0.0.1:18863"}
			h := s.routes()
			started, resume, done := make(chan struct{}), make(chan struct{}), make(chan struct{})
			worker := func(body io.Reader) *http.Request {
				req := httptest.NewRequest("POST", "http://"+s.address+"/api/worker", body)
				req.Header.Set("X-Kyara", s.token)
				req.Header.Set("Content-Type", "application/json")
				return req
			}
			go func() {
				defer close(done)
				if mode == "download" {
					h.ServeHTTP(&pausedResponse{httptest.NewRecorder(), started, resume}, httptest.NewRequest("GET", "http://"+s.address+"/api/state", nil))
				} else {
					h.ServeHTTP(httptest.NewRecorder(), worker(&pausedUpload{strings.NewReader("{}"), started, resume}))
				}
			}()
			defer func() { close(resume); <-done }()
			select {
			case <-started:
			case <-time.After(2 * time.Second):
				t.Fatal("teste não iniciou")
			}
			status := make(chan int, 1)
			go func() {
				w := httptest.NewRecorder()
				h.ServeHTTP(w, worker(strings.NewReader(`{"Key":"readerPulse","Ack":true}`)))
				status <- w.Code
			}()
			select {
			case code := <-status:
				if code != 204 {
					t.Fatalf("pulso HTTP %d", code)
				}
			case <-time.After(2 * time.Second):
				t.Fatal("o navegador bloqueou o leitor")
			}
		})
	}
}
