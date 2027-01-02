package main

import (
	"os"
	"path/filepath"
	"testing"
)

func TestWindowsProfileDirectory(t *testing.T) {
	for _, tc := range []struct {
		name                             string
		installed, home, profile, marker bool
		wantPrepared                     bool
	}{
		{name: "installed executable uses its existing profile", installed: true, home: true, profile: true, wantPrepared: true},
		{name: "downloaded executable keeps the existing standard profile", home: true, profile: true},
		{name: "empty prepared installation keeps the standard profile", installed: true, home: true},
		{name: "downloaded executable still recognizes the preparation marker", marker: true, wantPrepared: true},
	} {
		t.Run(tc.name, func(t *testing.T) {
			base := t.TempDir()
			home := filepath.Join(base, "KyaraStudio3")
			prepared := filepath.Join(base, "SentinelX", "workspace", "Kyara-Studio-3")
			if err := os.MkdirAll(prepared, 0700); err != nil {
				t.Fatal(err)
			}
			if tc.home {
				if err := os.Mkdir(home, 0700); err != nil {
					t.Fatal(err)
				}
			}
			if tc.profile {
				if err := os.WriteFile(filepath.Join(prepared, "estudio.json"), []byte(`{}`), 0600); err != nil {
					t.Fatal(err)
				}
			}
			if tc.marker {
				if err := os.WriteFile(filepath.Join(prepared, "perfil-kyara.txt"), []byte("Kyara Studio 3\r\n"), 0600); err != nil {
					t.Fatal(err)
				}
			}
			executable := filepath.Join(base, updateExe)
			if tc.installed {
				executable = filepath.Join(prepared, updateExe)
			}
			want := home
			if tc.wantPrepared {
				want = prepared
			}
			if got := windowsProfileDirectory(base, executable); got != want {
				t.Errorf("profile directory = %q, want %q", got, want)
			}
		})
	}
}
