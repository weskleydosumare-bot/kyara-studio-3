package main

import (
	"errors"
	"os"
	"os/exec"
	"runtime"
	"syscall"
	"unsafe"
)

func hide(cmd *exec.Cmd) {
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000}
}

func startUpdateHelper(cmd *exec.Cmd) error {
	// Mantém o aplicador fora do grupo da central que está prestes a encerrar.
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000 | 0x01000000 | 0x00000200}
	err := cmd.Start()
	if errors.Is(err, syscall.ERROR_ACCESS_DENIED) {
		// Uma central iniciada por um supervisor pode estar em um Job Object
		// que proíbe BREAKAWAY. Respeitar esse limite e iniciar o auxiliar no
		// mesmo job, sem exigir elevação ou permissões adicionais.
		// Start pode preencher Process mesmo ao falhar no Windows. Criar um
		// comando novo evita reutilizar esse estado de inicialização incompleto.
		retry := exec.Command(cmd.Path, cmd.Args[1:]...)
		retry.Env, retry.Dir = cmd.Env, cmd.Dir
		retry.Stdin, retry.Stdout, retry.Stderr = cmd.Stdin, cmd.Stdout, cmd.Stderr
		retry.ExtraFiles, retry.WaitDelay = cmd.ExtraFiles, cmd.WaitDelay
		retry.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000 | 0x00000200}
		*cmd = *retry
		return cmd.Start()
	}
	return err
}

func waitUpdateParent(pid int, ready string) error {
	const synchronize = 0x00100000
	parent, err := syscall.OpenProcess(synchronize, false, uint32(pid))
	if err != nil {
		return err
	}
	defer syscall.CloseHandle(parent)
	if err := os.WriteFile(ready, nil, 0600); err != nil {
		return err
	}
	state, err := syscall.WaitForSingleObject(parent, 45000)
	if err != nil {
		return err
	}
	if state != syscall.WAIT_OBJECT_0 {
		return errors.New("a central não encerrou a tempo para atualizar")
	}
	return nil
}

// DPAPI protege somente a senha informada no formulário deste perfil.
func protect(data []byte, encrypt bool) ([]byte, error) {
	type blob struct {
		Size uint32
		Data *byte
	}
	if len(data) == 0 {
		return nil, nil
	}
	in := blob{uint32(len(data)), &data[0]}
	var out blob
	method := "CryptProtectData"
	if !encrypt {
		method = "CryptUnprotectData"
	}
	f := syscall.NewLazyDLL("crypt32.dll").NewProc(method)
	ok, _, err := f.Call(uintptr(unsafe.Pointer(&in)), 0, 0, 0, 0, 1, uintptr(unsafe.Pointer(&out)))
	runtime.KeepAlive(data)
	if ok == 0 {
		return nil, err
	}
	defer syscall.LocalFree(syscall.Handle(unsafe.Pointer(out.Data)))
	return append([]byte(nil), unsafe.Slice(out.Data, out.Size)...), nil
}
