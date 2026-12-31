package main

import (
	"bytes"
	"encoding/binary"
	"testing"
)

func TestFaixaIncompletaNaoSubstituiOriginal(t *testing.T) {
	wav, err := resources.ReadFile("web/bingo.wav")
	if err != nil {
		t.Fatal(err)
	}
	s := &Studio{Data: defaults(), dir: t.TempDir(), address: "127.0.0.1:18863"}
	if got := postTrack(s, "", bytes.NewReader(wav)); got != 200 {
		t.Fatalf("faixa inicial HTTP %d", got)
	}
	track := s.Music
	for _, data := range [][]byte{[]byte("RIFF....WAVE"), wav[:len(wav)-1], []byte("ID3.........."), append([]byte{0xff, 0xfb, 0x90, 0}, make([]byte, 412)...)} {
		if got := postTrack(s, track.ID, bytes.NewReader(data)); got != 415 {
			t.Errorf("arquivo de %d bytes HTTP %d", len(data), got)
		}
		checkCurrentTrack(t, s, track)
	}
}

func TestEstruturaDaFaixa(t *testing.T) {
	// Cabeçalhos MPEG-1/2/2.5 e dados vazios para exercitar apenas os tamanhos.
	for _, tc := range []struct {
		version, rate byte
		size          int
	}{
		{0xfb, 0x90, 417}, {0xfb, 0x92, 418}, {0xf3, 0x80, 208}, {0xe3, 0x80, 417},
	} {
		body := make([]byte, tc.size)
		copy(body, []byte{0xff, tc.version, tc.rate, 0})
		for _, prefix := range []string{"", "ID3\x04\x00\x00\x00\x00\x00\x01x"} {
			data := append([]byte(prefix), body...)
			if !mp3HasFrame(bytes.NewReader(data), int64(len(data))) || mp3HasFrame(bytes.NewReader(data), int64(len(data)-1)) {
				t.Fatalf("quadro MPEG %x tamanho %d", tc.version, len(data))
			}
		}
	}
	wav := []byte("RIFF....WAVEJUNK\x01\x00\x00\x00x\x00fmt \x10\x00\x00\x00\x01\x00\x01\x00\x40\x1f\x00\x00\x80\x3e\x00\x00\x02\x00\x10\x00data\x02\x00\x00\x00\x00\x00")
	binary.LittleEndian.PutUint32(wav[4:8], uint32(len(wav)-8))
	if !completeWAV(bytes.NewReader(wav), int64(len(wav)), binary.LittleEndian.Uint32(wav[4:8])) {
		t.Fatal("metadados WAV com tamanho ímpar")
	}
	binary.LittleEndian.PutUint32(wav[len(wav)-6:], 0)
	if completeWAV(bytes.NewReader(wav), int64(len(wav)), binary.LittleEndian.Uint32(wav[4:8])) {
		t.Fatal("WAV sem amostras")
	}
}
