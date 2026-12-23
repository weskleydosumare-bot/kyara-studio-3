package main

import (
	"os/exec"
	"runtime"
	"syscall"
	"unsafe"
)

func hide(cmd *exec.Cmd) {
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000}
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
