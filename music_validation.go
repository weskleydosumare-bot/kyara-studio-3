package main

import "io"

// A assinatura identifica o formato. O tamanho do primeiro quadro detecta
// downloads interrompidos antes do começo do áudio.
func mp3HasFrame(r io.ReaderAt, end int64) bool {
	var header [10]byte
	var pos int64
	if _, err := r.ReadAt(header[:], 0); err != nil {
		return false
	}
	if string(header[:3]) == "ID3" {
		// O tamanho ID3v2 ocupa quatro grupos de sete bits e exclui o cabeçalho.
		for _, b := range header[6:] {
			if b >= 128 {
				return false
			}
			pos = pos*128 + int64(b)
		}
		pos += 10
		if header[3] == 4 && header[5]&0x10 != 0 {
			pos += 10 // rodapé opcional do ID3v2.4
		}
		if _, err := r.ReadAt(header[:4], pos); err != nil {
			return false
		}
	}
	version := header[1] >> 3 & 3
	index, rate := header[2]>>4, header[2]>>2&3
	if header[0] != 0xff || header[1]&0xe6 != 0xe2 || version == 1 || index == 0 || index == 15 || rate == 3 {
		return false
	}
	// Layer III, MPEG-1 (1152 amostras) ou MPEG-2/2.5 (576 amostras).
	hz := [...]int{44100, 48000, 32000}[rate]
	kbps := [...]int{0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320}[index]
	if version != 3 {
		kbps = [...]int{0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160}[index]
		if version == 0 {
			hz /= 2
		}
	}
	length := 144000*kbps/hz + int(header[2]>>1&1)
	return pos+int64(length) <= end
}
