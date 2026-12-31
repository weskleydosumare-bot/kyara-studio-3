package main

import (
	"archive/zip"
	"context"
	"crypto/sha256"
	"crypto/sha512"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log"
	"net"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"time"
)

const updateDirPrefix = ".kyara-atualizacao-"

func packageClient() *http.Client {
	return &http.Client{Timeout: 75 * time.Second, CheckRedirect: func(r *http.Request, via []*http.Request) error {
		if len(via) >= 4 || r.URL.Scheme != "https" || r.URL.User != nil || r.URL.Port() != "" {
			return errors.New("redirecionamento de atualização inválido")
		}
		if host := r.URL.Hostname(); host != "release-assets.githubusercontent.com" && host != "objects.githubusercontent.com" {
			return errors.New("download fora dos servidores de arquivos do GitHub")
		}
		return nil
	}}
}

func downloadUpdate(ctx context.Context, client updateHTTP, asset releaseAsset, destination string) error {
	request, err := http.NewRequestWithContext(ctx, http.MethodGet, asset.URL, nil)
	if err != nil {
		return err
	}
	resp, err := client.Do(request)
	if err != nil {
		return err
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return fmt.Errorf("download HTTP %d", resp.StatusCode)
	}
	f, err := os.OpenFile(destination, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
	if err != nil {
		return err
	}
	hash := sha256.New()
	size, err := io.Copy(io.MultiWriter(f, hash), io.LimitReader(resp.Body, asset.Size+1))
	closeErr := f.Close()
	if err != nil || closeErr != nil {
		return errors.Join(err, closeErr)
	}
	if size != asset.Size || !strings.EqualFold(hex.EncodeToString(hash.Sum(nil)), strings.TrimPrefix(asset.Digest, "sha256:")) {
		return errors.New("o arquivo diverge do tamanho ou do SHA-256 publicado no GitHub")
	}
	return nil
}

func stagePublishedUpdate(ctx context.Context, client updateHTTP, asset releaseAsset, target string) (string, error) {
	if asset.Name == updateExe {
		if err := downloadUpdate(ctx, client, asset, target); err != nil {
			return "", err
		}
		return executableDigest(target)
	}

	// Compatibilidade com releases anteriores entregues em ZIP.
	archive := filepath.Join(filepath.Dir(target), updatePackage)
	defer os.Remove(archive)
	if err := downloadUpdate(ctx, client, asset, archive); err != nil {
		return "", err
	}
	return extractUpdate(archive, target)
}

func extractUpdate(bundle, target string) (string, error) {
	z, err := zip.OpenReader(bundle)
	if err != nil {
		return "", err
	}
	defer z.Close()
	var manifest, executable *zip.File
	for _, member := range z.File {
		switch {
		case member.Name == "SHA512.txt" && member.Mode().IsRegular() && manifest == nil && member.UncompressedSize64 <= 1024:
			manifest = member
		case member.Name == updateExe && member.Mode().IsRegular() && executable == nil && member.UncompressedSize64 <= updateLimit:
			executable = member
		default:
			return "", errors.New("arquivo não previsto no pacote da Kyara")
		}
	}
	if manifest == nil || executable == nil || executable.UncompressedSize64 < 2 {
		return "", errors.New("pacote sem o executável e o SHA512.txt")
	}
	reader, err := manifest.Open()
	if err != nil {
		return "", err
	}
	data, err := readLimited(reader, 1024)
	reader.Close()
	fields := strings.Fields(strings.TrimPrefix(string(data), "\ufeff"))
	if err != nil || len(fields) != 2 || !validDigest(fields[0], 64) || strings.TrimPrefix(fields[1], "*") != updateExe {
		return "", errors.New("SHA512.txt inválido")
	}
	source, err := executable.Open()
	if err != nil {
		return "", err
	}
	defer source.Close()
	f, err := os.OpenFile(target, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0700)
	if err != nil {
		return "", err
	}
	hash := sha512.New()
	size, err := io.Copy(io.MultiWriter(f, hash), io.LimitReader(source, updateLimit+1))
	closeErr := f.Close()
	if err != nil || closeErr != nil {
		return "", errors.Join(err, closeErr)
	}
	actual := hex.EncodeToString(hash.Sum(nil))
	if size != int64(executable.UncompressedSize64) || !strings.EqualFold(actual, fields[0]) {
		return "", errors.New("o SHA-512 do executável diverge do manifesto")
	}
	return actual, nil
}

type updatePlan struct {
	Target, Address, Profile, Version, SHA512 string
	Parent                                    int
	Args                                      []string
}

func (s *Studio) installUpdate(w http.ResponseWriter, r *http.Request) {
	if !s.guardianOrigin(w, r) {
		return
	}
	if runtime.GOOS != "windows" || s.manual {
		http.Error(w, "A instalação automática está disponível na central do Windows.", http.StatusConflict)
		return
	}
	if !s.updateMu.TryLock() {
		http.Error(w, "Já existe uma atualização em andamento.", http.StatusConflict)
		return
	}
	defer s.updateMu.Unlock()
	if !s.canUpdate() {
		http.Error(w, "Instale quando a apuração estiver em pausa.", http.StatusConflict)
		return
	}
	local := r.Header.Get("Content-Type") == "application/octet-stream"
	digest := strings.ToLower(r.Header.Get("X-Kyara-SHA512"))
	var info updateInfo
	if local {
		if !validDigest(digest, 64) {
			http.Error(w, "Informe o SHA-512 da entrega conferida.", http.StatusBadRequest)
			return
		}
	} else {
		var request struct{ Version string }
		if json.NewDecoder(http.MaxBytesReader(w, r.Body, 256)).Decode(&request) != nil {
			http.Error(w, "Atualização inválida.", http.StatusBadRequest)
			return
		}
		var err error
		info, err = checkRelease(r.Context(), releaseClient(), version)
		if err != nil {
			http.Error(w, "Não foi possível consultar a entrega oficial.", http.StatusBadGateway)
			return
		}
		if !info.Automatic || info.Latest != request.Version {
			http.Error(w, "Verifique novamente a versão oficial disponível.", http.StatusConflict)
			return
		}
	}
	self, err := os.Executable()
	if err != nil {
		http.Error(w, "Não foi possível localizar o executável em uso.", http.StatusConflict)
		return
	}
	stage, err := os.MkdirTemp(filepath.Dir(self), updateDirPrefix)
	if err != nil {
		http.Error(w, "A pasta do executável precisa permitir gravação para atualizar.", http.StatusConflict)
		return
	}
	started := false
	defer func() {
		if !started {
			_ = os.RemoveAll(stage)
		}
	}()
	bin := filepath.Join(stage, updateExe)
	if local {
		if err := stageLocalUpdate(http.MaxBytesReader(w, r.Body, updateLimit), bin, digest); err != nil {
			log.Print("Conferência do executável local: ", err)
			http.Error(w, "O executável recebido falhou na conferência SHA-512.", http.StatusBadRequest)
			return
		}
	} else {
		digest, err = stagePublishedUpdate(r.Context(), packageClient(), info.asset, bin)
		if err != nil {
			log.Print("Conferência da atualização: ", err)
			http.Error(w, "Não foi possível baixar e conferir o executável oficial.", http.StatusBadGateway)
			return
		}
	}
	if !s.canUpdate() || r.Context().Err() != nil {
		http.Error(w, "A apuração está em andamento. A central continua aberta.", http.StatusConflict)
		return
	}
	plan := updatePlan{Target: self, Address: s.address, Profile: s.dir, Version: info.Latest,
		SHA512: digest, Parent: os.Getpid(), Args: os.Args[1:]}
	cancelUpdate, err := scheduleUpdate(r.Context(), stage, plan)
	if err != nil {
		log.Print("Preparação da atualização: ", err)
		http.Error(w, "A atualização não conseguiu iniciar. A central continua aberta.", http.StatusConflict)
		return
	}
	if !s.canUpdate() || r.Context().Err() != nil {
		cancelUpdate()
		http.Error(w, "A atualização foi adiada. A central continua aberta.", http.StatusConflict)
		return
	}
	started = true
	s.Lock()
	s.updating = true
	s.Unlock()
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(http.StatusAccepted)
	json.NewEncoder(w).Encode(map[string]string{"Version": info.Latest, "SHA512": digest, "BootID": s.bootID})
	if flush, ok := w.(http.Flusher); ok {
		flush.Flush()
	}
	select {
	case s.quit <- struct{}{}:
	default:
	}
}

func stageLocalUpdate(source io.Reader, target, expected string) error {
	f, err := os.OpenFile(target, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0700)
	if err != nil {
		return err
	}
	size, err := io.Copy(f, io.LimitReader(source, updateLimit+1))
	if err = errors.Join(err, f.Close()); err != nil {
		return err
	}
	if size > updateLimit {
		return errors.New("executável acima do limite")
	}
	digest, err := executableDigest(target)
	if err != nil {
		return err
	}
	if digest != expected {
		return errors.New("SHA-512 diferente do informado")
	}
	return nil
}

func (s *Studio) canUpdate() bool {
	s.Lock()
	defer s.Unlock()
	return !s.updating && !(s.Settings.Running && strings.HasPrefix(s.status["youtube"], "Ao vivo"))
}

func copyUpdateFile(source, target string) error {
	in, err := os.Open(source)
	if err != nil {
		return err
	}
	defer in.Close()
	out, err := os.OpenFile(target, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0700)
	if err != nil {
		return err
	}
	_, err = io.Copy(out, in)
	return errors.Join(err, out.Close())
}

func scheduleUpdate(ctx context.Context, stage string, plan updatePlan) (func(), error) {
	data, err := json.Marshal(plan)
	if err != nil {
		return nil, err
	}
	if err := os.WriteFile(filepath.Join(stage, "plano.json"), data, 0600); err != nil {
		return nil, err
	}
	helper := filepath.Join(stage, "aplicar.exe")
	if err := copyUpdateFile(plan.Target, helper); err != nil {
		return nil, err
	}
	cmd := exec.Command(helper, "-aplicar-atualizacao-validada")
	if err := startUpdateHelper(cmd); err != nil {
		return nil, err
	}
	done := make(chan struct{})
	go func() {
		_ = cmd.Wait()
		close(done)
	}()
	stop := func() {
		_ = cmd.Process.Kill()
		select {
		case <-done:
		case <-time.After(time.Second):
		}
	}
	// Dar tempo ao Windows para abrir e verificar o auxiliar antes de encerrar
	// a central. O cancelamento da requisição continua interrompendo a espera.
	ctx, cancel := context.WithTimeout(ctx, 30*time.Second)
	defer cancel()
	tick := time.NewTicker(100 * time.Millisecond)
	defer tick.Stop()
	for {
		select {
		case <-done:
			return nil, errors.New("o aplicador encerrou antes de ficar pronto")
		case <-ctx.Done():
			stop()
			return nil, ctx.Err()
		case <-tick.C:
			if _, err := os.Stat(filepath.Join(stage, "pronto")); err == nil {
				return stop, nil
			}
		}
	}
}

func executableDigest(path string) (string, error) {
	f, err := os.Open(path)
	if err != nil {
		return "", err
	}
	defer f.Close()
	var header [2]byte
	if _, err := io.ReadFull(f, header[:]); err != nil || header != [2]byte{'M', 'Z'} {
		return "", errors.New("executável Windows inválido")
	}
	hash := sha512.New()
	hash.Write(header[:])
	size, err := io.Copy(hash, io.LimitReader(f, updateLimit-1))
	if err != nil || size+2 > updateLimit {
		return "", errors.New("executável inválido ou acima do limite")
	}
	return hex.EncodeToString(hash.Sum(nil)), nil
}

func exchangeUpdate(target, candidate, backup string, launch func() error) error {
	if err := copyUpdateFile(target, backup); err != nil {
		return err
	}
	if err := os.Rename(candidate, target); err != nil {
		return err
	}
	if err := launch(); err != nil {
		return errors.Join(err, os.Rename(backup, target))
	}
	return nil
}

// Atualize somente o manifesto desta aplicação, depois de conferir a reabertura.
// Um manifesto de outro produto na pasta de downloads não pertence à Kyara.
func updateManifest(target, expected string) error {
	if !strings.EqualFold(filepath.Base(target), updateExe) {
		return nil
	}
	actual, err := executableDigest(target)
	if err != nil || !strings.EqualFold(actual, expected) {
		return errors.New("SHA-512 da nova central não confirmado")
	}
	parent := filepath.Dir(target)
	manifest := filepath.Join(parent, "SHA512.txt")
	if info, err := os.Lstat(manifest); err == nil {
		if !info.Mode().IsRegular() || info.Size() > 1024 {
			return errors.New("manifesto local preservado")
		}
		old, err := os.ReadFile(manifest)
		fields := strings.Fields(strings.TrimPrefix(string(old), "\ufeff"))
		if err != nil || len(fields) != 2 || !validDigest(fields[0], 64) || !strings.EqualFold(strings.TrimPrefix(fields[1], "*"), updateExe) {
			return errors.New("manifesto não reconhecido preservado")
		}
	} else if !os.IsNotExist(err) {
		return err
	}
	file, err := os.CreateTemp(parent, ".kyara-sha512-*.tmp")
	if err != nil {
		return err
	}
	defer os.Remove(file.Name())
	_, err = fmt.Fprintf(file, "%s  %s\r\n", actual, updateExe)
	if err = errors.Join(err, file.Close()); err != nil {
		return err
	}
	return os.Rename(file.Name(), manifest)
}

func startUpdatedCentral(plan updatePlan) error {
	cmd := exec.Command(plan.Target, plan.Args...)
	if err := cmd.Start(); err != nil {
		return err
	}
	done := make(chan struct{})
	go func() {
		_ = cmd.Wait()
		close(done)
	}()
	client := &http.Client{
		Transport: &http.Transport{}, Timeout: time.Second,
		CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
	}
	defer client.CloseIdleConnections()
	deadline := time.Now().Add(25 * time.Second)
	for time.Now().Before(deadline) {
		select {
		case <-done:
			return errors.New("a nova central encerrou durante a inicialização")
		default:
		}
		r, err := client.Get("http://" + plan.Address + "/api/state")
		if err == nil {
			var reported struct{ Version string }
			valid := r.StatusCode == http.StatusOK && json.NewDecoder(io.LimitReader(r.Body, 1<<20)).Decode(&reported) == nil &&
				reported.Version != "" && (plan.Version == "" || reported.Version == plan.Version)
			r.Body.Close()
			if valid {
				select {
				case <-done:
					return errors.New("a nova central encerrou durante a inicialização")
				default:
					return nil
				}
			}
		}
		time.Sleep(200 * time.Millisecond)
	}
	_ = cmd.Process.Kill()
	select {
	case <-done:
	case <-time.After(2 * time.Second):
	}
	return errors.New("a nova versão não respondeu pela central local")
}

func runUpdate() (updateErr error) {
	self, err := os.Executable()
	if err != nil {
		return err
	}
	stage := filepath.Dir(self)
	if !strings.HasPrefix(filepath.Base(stage), updateDirPrefix) || !strings.EqualFold(filepath.Base(self), "aplicar.exe") {
		return errors.New("local do aplicador inválido")
	}
	file, err := os.Open(filepath.Join(stage, "plano.json"))
	if err != nil {
		return err
	}
	var plan updatePlan
	err = json.NewDecoder(io.LimitReader(file, 8192)).Decode(&plan)
	file.Close()
	host, port, addrErr := net.SplitHostPort(plan.Address)
	if err != nil || addrErr != nil || host != "127.0.0.1" || port == "" || plan.Parent <= 0 ||
		!filepath.IsAbs(plan.Target) || !strings.EqualFold(filepath.Dir(plan.Target), filepath.Dir(stage)) ||
		!strings.EqualFold(filepath.Ext(plan.Target), ".exe") || !validDigest(plan.SHA512, 64) {
		return errors.New("plano de atualização inválido")
	}
	if _, ok := versionParts(plan.Version); plan.Version != "" && !ok {
		return errors.New("versão de destino inválida")
	}
	previous, err := executableDigest(self)
	if err != nil {
		return err
	}
	candidate := filepath.Join(stage, updateExe)
	if digest, err := executableDigest(candidate); err != nil || digest != plan.SHA512 {
		return errors.New("o executável preparado diverge do manifesto")
	}
	if err := waitUpdateParent(plan.Parent, filepath.Join(stage, "pronto")); err != nil {
		return err
	}
	if digest, err := executableDigest(plan.Target); err != nil || digest != previous {
		return errors.New("outro processo alterou o executável em uso")
	}
	if digest, err := executableDigest(candidate); err != nil || digest != plan.SHA512 {
		_ = exec.Command(plan.Target, plan.Args...).Start()
		return errors.New("o executável preparado foi alterado")
	}
	logFile, logErr := os.OpenFile(filepath.Join(plan.Profile, "atualizacao.log"), os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0600)
	if logErr == nil {
		previousOutput := log.Writer()
		log.SetOutput(logFile)
		defer func() {
			if updateErr != nil {
				log.Print(updateErr)
			}
			log.SetOutput(previousOutput)
			logFile.Close()
		}()
	}
	backup := filepath.Join(stage, "anterior.exe")
	if err := exchangeUpdate(plan.Target, candidate, backup, func() error { return startUpdatedCentral(plan) }); err != nil {
		if digest, checkErr := executableDigest(plan.Target); checkErr == nil && digest == previous {
			if restartErr := exec.Command(plan.Target, plan.Args...).Start(); restartErr == nil {
				_ = os.WriteFile(filepath.Join(stage, "concluido"), nil, 0600)
			} else {
				return errors.Join(err, restartErr)
			}
		}
		return err
	}
	if err := updateManifest(plan.Target, plan.SHA512); err != nil {
		log.Print("Conferência do SHA512.txt: ", err)
	}
	log.Print("Atualização conferida e iniciada: ", plan.Version)
	if err := os.Rename(backup, plan.Target+".anterior"); err != nil {
		log.Print("Cópia anterior mantida em ", backup, ": ", err)
		return nil
	}
	return os.WriteFile(filepath.Join(stage, "concluido"), nil, 0600)
}

func removeCompletedUpdates() {
	self, err := os.Executable()
	if err != nil {
		return
	}
	parent := filepath.Dir(self)
	for attempt := 0; attempt < 18; attempt++ {
		entries, err := os.ReadDir(parent)
		if err != nil {
			return
		}
		var pending bool
		for _, entry := range entries {
			if !entry.IsDir() || !strings.HasPrefix(entry.Name(), updateDirPrefix) {
				continue
			}
			dir := filepath.Join(parent, entry.Name())
			if _, err := os.Stat(filepath.Join(dir, "concluido")); err == nil {
				pending = os.RemoveAll(dir) != nil || pending
			} else if _, err := os.Stat(filepath.Join(dir, "pronto")); err == nil {
				pending = true
			}
		}
		if !pending {
			return
		}
		time.Sleep(2 * time.Second)
	}
}
