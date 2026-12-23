//go:build windows

package main

import (
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
)

func setStartup(enabled bool, dir string) error {
	const key = `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`
	if !enabled {
		cmd := exec.Command("reg.exe", "delete", key, "/v", "KyaraStudio3", "/f")
		hide(cmd)
		cmd.Run() // Uma chave ausente já significa que a opção está desligada.
		return nil
	}
	if strings.Contains(dir, "\"") {
		return fmt.Errorf("caminho inválido")
	}
	self, err := os.Executable()
	if err != nil {
		return err
	}
	target := filepath.Join(dir, "Kyara-Studio-3.exe")
	if !strings.EqualFold(self, target) {
		src, e := os.Open(self)
		if e != nil {
			return e
		}
		defer src.Close()
		temp := target + ".atualizando"
		dst, e := os.OpenFile(temp, os.O_CREATE|os.O_TRUNC|os.O_WRONLY, 0700)
		if e != nil {
			return e
		}
		_, e = io.Copy(dst, src)
		if closeErr := dst.Close(); e == nil {
			e = closeErr
		}
		if e != nil {
			os.Remove(temp)
			return e
		}
		os.Remove(target)
		if e = os.Rename(temp, target); e != nil {
			return e
		}
	}
	value := fmt.Sprintf("\"%s\" -quiet -dir \"%s\"", target, dir)
	cmd := exec.Command("reg.exe", "add", key, "/v", "KyaraStudio3", "/t", "REG_SZ", "/d", value, "/f")
	hide(cmd)
	return cmd.Run()
}
