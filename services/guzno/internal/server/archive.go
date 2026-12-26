package server

import (
	"encoding/json"
	"errors"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"time"

	"ctf.local/skudik/internal/model"
)

type archiveUpdate struct {
	value   model.ArchiveConfig
	applied chan struct{}
}

func (s *Server) archiveSettings(w http.ResponseWriter, r *http.Request, _ Session) {
	switch r.Method {
	case http.MethodGet:
		config, err := s.currentArchiveConfig()
		if err != nil {
			jsonError(w, http.StatusInternalServerError, "archive configuration unavailable")
			return
		}
		writeJSON(w, http.StatusOK, config)
	case http.MethodPost:
		s.updateArchiveSettings(w, r)
	default:
		jsonError(w, http.StatusMethodNotAllowed, "unsupported archive configuration operation")
	}
}

func (s *Server) updateArchiveSettings(w http.ResponseWriter, r *http.Request) {
	var config model.ArchiveConfig
	if err := decodeJSON(r, &config); err != nil || config.StorageDir == "" {
		jsonError(w, http.StatusBadRequest, "archive configuration is incomplete")
		return
	}
	if !validArchiveStorageDir(config.StorageDir) {
		jsonError(w, http.StatusBadRequest, "archive storage directory is outside policy")
		return
	}

	raw, err := json.Marshal(config)
	if err != nil {
		jsonError(w, http.StatusInternalServerError, "archive configuration serialization failed")
		return
	}
	if err := s.db.SaveArchiveConfig(raw); err != nil {
		jsonError(w, http.StatusInternalServerError, "archive configuration update failed")
		return
	}
	if err := s.applyArchiveConfig(config); err != nil {
		jsonError(w, http.StatusServiceUnavailable, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, config)
}

func validArchiveStorageDir(dir string) bool {
	base := filepath.Clean(envOr("ARCHIVE_DIR", "/var/lib/skudik/archive"))
	cleaned := filepath.Clean(strings.TrimSpace(dir))
	return cleaned == base || strings.HasPrefix(cleaned, base+string(os.PathSeparator))
}

func (s *Server) currentArchiveConfig() (model.ArchiveConfig, error) {
	s.archiveMu.RLock()
	config := s.archiveConfig
	s.archiveMu.RUnlock()
	if config.StorageDir == "" {
		return model.ArchiveConfig{}, errors.New("archive configuration cache is empty")
	}
	return config, nil
}

func (s *Server) processArchiveUpdates() {
	for update := range s.archiveUpdates {
		s.archiveMu.Lock()
		s.archiveConfig = update.value
		s.archiveMu.Unlock()
		close(update.applied)
	}
}

func (s *Server) applyArchiveConfig(config model.ArchiveConfig) error {
	update := archiveUpdate{value: config, applied: make(chan struct{})}
	select {
	case s.archiveUpdates <- update:
	case <-time.After(time.Second):
		return errors.New("media configuration bus is saturated")
	}
	select {
	case <-update.applied:
		return nil
	case <-time.After(time.Second):
		return errors.New("media engine did not acknowledge configuration")
	}
}
