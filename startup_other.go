//go:build !windows

package main

func setStartup(enabled bool, dir string) error { return nil }
