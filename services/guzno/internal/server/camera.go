package server

import (
	"bytes"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"

	"ctf.local/skudik/internal/media"
	"ctf.local/skudik/internal/model"
)

func (s *Server) primeCamera(camera model.Device) {
	if _, err := s.captureFrame(camera); err != nil {
		_ = s.db.SetDeviceState(camera.ID, "degraded")
		return
	}
	_ = s.db.SetDeviceState(camera.ID, "online")
}

func (s *Server) openCamera(id int64) (int, error) {
	device, err := s.db.GetDevice(id)
	if err != nil {
		return 0, errors.New("requested camera is absent from the registry")
	}
	if device.Type != "camera" || !device.Enabled {
		return 0, errors.New("camera is not participating in the active topology")
	}
	return s.captureFrame(device)
}

func (s *Server) captureFrame(camera model.Device) (int, error) {
	frame, err := media.FetchFrame(camera.Address)
	if err != nil {
		return 0, fmt.Errorf("video source did not yield a frame: %w", err)
	}
	s.frameMu.Lock()
	s.frames[camera.ID] = frame
	s.frameMu.Unlock()
	return len(frame), nil
}

func (s *Server) closeCamera(id int64) {
	s.frameMu.Lock()
	delete(s.frames, id)
	s.frameMu.Unlock()
}

func validSnapshotLabel(label string) bool {
	return label != "" && !strings.ContainsAny(label, "/\x00\r\n\"`")
}

func (s *Server) saveSnapshot(id int64, label string) (string, error) {
	if !validSnapshotLabel(label) {
		return "", errors.New("snapshot label is not a single path component")
	}

	s.frameMu.RLock()
	frame := bytes.Clone(s.frames[id])
	s.frameMu.RUnlock()
	if len(frame) == 0 {
		return "", errors.New("camera has no acquired frame")
	}
	config, err := s.currentArchiveConfig()
	if err != nil {
		return "", err
	}
	name := filepath.Join(config.StorageDir, fmt.Sprintf("%s-%d.jpeg", label, id))
	if err := os.WriteFile(name, frame, 0o640); err != nil {
		return "", fmt.Errorf("snapshot could not be committed: %w", err)
	}
	return name, nil
}
