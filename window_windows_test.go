//go:build windows

package main

import (
	"errors"
	"fmt"
	"os"
	"os/exec"
	"strings"
	"syscall"
	"testing"
)

func TestUpdateHelperInsideNonBreakawayJob(t *testing.T) {
	const variable = "KYARA_TEST_UPDATE_JOB"
	command := func(mode string) *exec.Cmd {
		cmd := exec.Command(os.Args[0], "-test.run=^TestUpdateHelperInsideNonBreakawayJob$")
		cmd.Env = append(os.Environ(), variable+"="+mode)
		return cmd
	}
	switch os.Getenv(variable) {
	case "leaf":
		fmt.Println("aplicador iniciado no job permitido")
		return
	case "parent":
		kernel := syscall.NewLazyDLL("kernel32.dll")
		job, _, err := kernel.NewProc("CreateJobObjectW").Call(0, 0)
		if job == 0 {
			t.Fatal("CreateJobObjectW", err)
		}
		defer syscall.CloseHandle(syscall.Handle(job))
		self, _, _ := kernel.NewProc("GetCurrentProcess").Call()
		ok, _, err := kernel.NewProc("AssignProcessToJobObject").Call(job, self)
		if ok == 0 {
			t.Fatal("AssignProcessToJobObject", err)
		}
		blocked := command("leaf")
		blocked.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000 | 0x01000000 | 0x00000200}
		if err := blocked.Start(); !errors.Is(err, syscall.ERROR_ACCESS_DENIED) {
			if err == nil {
				_ = blocked.Wait()
			}
			t.Fatal("a condição de acesso negado não foi reproduzida", err)
		}
		allowed := command("leaf")
		var output strings.Builder
		allowed.Stdout = &output
		allowed.Stderr = &output
		if err := startUpdateHelper(allowed); err != nil {
			t.Fatal("o auxiliar não iniciou no job permitido", err)
		}
		if err := allowed.Wait(); err != nil || !strings.Contains(output.String(), "aplicador iniciado no job permitido") {
			t.Fatal("o auxiliar não concluiu", err, output.String())
		}
		return
	default:
		output, err := command("parent").CombinedOutput()
		if err != nil {
			t.Fatal("ensaio isolado de Job Object", err, string(output))
		}
	}
}
