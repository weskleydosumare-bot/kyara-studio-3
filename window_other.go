//go:build !windows

package main

import (
	"errors"
	"os/exec"
)

func hide(cmd *exec.Cmd) {}

func startUpdateHelper(*exec.Cmd) error { return errors.New("Disponível no Windows") }

func waitUpdateParent(int, string) error { return errors.New("Disponível no Windows") }

func protect(data []byte, encrypt bool) ([]byte, error) {
	return nil, errors.New("Disponível no Windows")
}
