package server

import (
	"errors"
	"fmt"
	"io"
	"net/http"
	"strconv"

	"ctf.local/skudik/internal/media"
)

type uploadSpec struct {
	field     string
	name      string
	missing   string
	maxFileMB int64
	maxBodyMB int64
}

func (u uploadSpec) read(w http.ResponseWriter, r *http.Request) ([]byte, error) {
	r.Body = http.MaxBytesReader(w, r.Body, u.maxBodyMB<<20)
	file, _, err := r.FormFile(u.field)
	if err != nil {
		return nil, errors.New(u.missing)
	}
	defer file.Close()

	limit := u.maxFileMB << 20
	data, err := io.ReadAll(io.LimitReader(file, limit+1))
	if err != nil {
		return nil, fmt.Errorf("%s could not be read", u.name)
	}
	if len(data) == 0 || int64(len(data)) > limit {
		return nil, fmt.Errorf("%s must be between 1 byte and %d MB", u.name, u.maxFileMB)
	}
	return data, nil
}

func serveMedia(w http.ResponseWriter, dir string, id int64, notFound string) {
	meta, data, err := media.Read(dir, id)
	if err != nil {
		jsonError(w, http.StatusNotFound, notFound)
		return
	}

	w.Header().Set("Content-Type", meta.MIME)
	w.Header().Set("Content-Length", strconv.Itoa(len(data)))
	w.Header().Set("Cache-Control", "no-store")
	w.Header().Set("X-Content-Type-Options", "nosniff")
	w.WriteHeader(http.StatusOK)
	_, _ = w.Write(data)
}
