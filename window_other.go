//go:build !windows

package main

import (
	"errors"
	"os/exec"
)

func hide(cmd *exec.Cmd) {}

func protect(data []byte, encrypt bool) ([]byte, error) {
	return nil, errors.New("Disponível no Windows")
}
