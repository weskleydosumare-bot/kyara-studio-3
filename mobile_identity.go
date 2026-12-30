package main

import (
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/rand"
	"crypto/sha256"
	"crypto/tls"
	"crypto/x509"
	"crypto/x509/pkix"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"encoding/pem"
	"errors"
	"math/big"
	"net"
	"net/netip"
	"os"
	"path/filepath"
	"runtime"
	"slices"
	"strings"
	"time"
)

const mobilePort = 18796

func mobileSecret(bytes int) string {
	b := make([]byte, bytes)
	if _, err := rand.Read(b); err != nil {
		panic(err)
	}
	return base64.RawURLEncoding.EncodeToString(b)
}

func mobileDigest(value string) string {
	digest := sha256.Sum256([]byte(value))
	return hex.EncodeToString(digest[:])
}

func mobileWrite(path string, data any) error {
	b, err := json.Marshal(data)
	if err != nil {
		return err
	}
	f, err := os.CreateTemp(filepath.Dir(path), ".mobile-*")
	if err != nil {
		return err
	}
	defer os.Remove(f.Name())
	if _, err = f.Write(b); err != nil {
		f.Close()
		return err
	}
	if err = f.Close(); err != nil {
		return err
	}
	return os.Rename(f.Name(), path)
}

func mobileIdentity(dir string) (tls.Certificate, string, error) {
	path := filepath.Join(dir, "mobile-identidade.json")
	var saved struct{ Certificate, Key []byte }
	b, err := os.ReadFile(path)
	if err == nil {
		if err = json.Unmarshal(b, &saved); err != nil {
			return tls.Certificate{}, "", err
		}
		if runtime.GOOS == "windows" {
			saved.Key, err = protect(saved.Key, false)
			if err != nil {
				return tls.Certificate{}, "", err
			}
		}
	} else if !errors.Is(err, os.ErrNotExist) {
		return tls.Certificate{}, "", err
	} else {
		key, e := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
		if e != nil {
			return tls.Certificate{}, "", e
		}
		serial, e := rand.Int(rand.Reader, new(big.Int).Lsh(big.NewInt(1), 128))
		if e != nil {
			return tls.Certificate{}, "", e
		}
		now := time.Now()
		template := &x509.Certificate{SerialNumber: serial, Subject: pkix.Name{CommonName: "Kyara Studio 3"},
			NotBefore: now.Add(-5 * time.Minute), NotAfter: now.AddDate(10, 0, 0),
			KeyUsage: x509.KeyUsageDigitalSignature, ExtKeyUsage: []x509.ExtKeyUsage{x509.ExtKeyUsageServerAuth},
			BasicConstraintsValid: true, IPAddresses: []net.IP{net.ParseIP("127.0.0.1")}}
		for _, address := range mobileAddresses() {
			template.IPAddresses = append(template.IPAddresses, net.ParseIP(address))
		}
		der, e := x509.CreateCertificate(rand.Reader, template, template, &key.PublicKey, key)
		if e != nil {
			return tls.Certificate{}, "", e
		}
		encoded, e := x509.MarshalPKCS8PrivateKey(key)
		if e != nil {
			return tls.Certificate{}, "", e
		}
		saved.Certificate = pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: der})
		saved.Key = pem.EncodeToMemory(&pem.Block{Type: "PRIVATE KEY", Bytes: encoded})
		secured := saved.Key
		if runtime.GOOS == "windows" {
			secured, e = protect(saved.Key, true)
			if e != nil {
				return tls.Certificate{}, "", e
			}
		}
		record := struct{ Certificate, Key []byte }{saved.Certificate, secured}
		if e = mobileWrite(path, record); e != nil {
			return tls.Certificate{}, "", e
		}
	}
	cert, err := tls.X509KeyPair(saved.Certificate, saved.Key)
	if err != nil {
		return tls.Certificate{}, "", err
	}
	leaf, err := x509.ParseCertificate(cert.Certificate[0])
	if err != nil {
		return tls.Certificate{}, "", err
	}
	if time.Now().Before(leaf.NotBefore) || !time.Now().Before(leaf.NotAfter) {
		return tls.Certificate{}, "", errors.New("Identidade da conexão expirada; refaça o pareamento no PC")
	}
	digest := sha256.Sum256(cert.Certificate[0])
	return cert, hex.EncodeToString(digest[:]), nil
}

func mobilePrivate(address netip.Addr) bool {
	address = address.Unmap()
	return address.Is4() && (address.IsPrivate() || address.IsLoopback() || netip.MustParsePrefix("100.64.0.0/10").Contains(address))
}

func mobileAddresses() []string {
	addresses, _ := net.InterfaceAddrs()
	values := []string{}
	for _, address := range addresses {
		prefix, err := netip.ParsePrefix(address.String())
		if err == nil && mobilePrivate(prefix.Addr()) && !prefix.Addr().IsLoopback() {
			values = append(values, prefix.Addr().Unmap().String())
		}
	}
	slices.Sort(values)
	return slices.Compact(values)
}

func mobilePeer(remote string) (string, bool) {
	host, _, err := net.SplitHostPort(remote)
	if err != nil {
		return "", false
	}
	address, err := netip.ParseAddr(host)
	return strings.TrimSpace(host), err == nil && mobilePrivate(address)
}
