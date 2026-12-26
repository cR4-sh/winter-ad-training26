package server

import (
	"net/http"
	"strings"

	"ctf.local/skudik/internal/media"
	"ctf.local/skudik/internal/model"
)

func (s *Server) units(w http.ResponseWriter, r *http.Request, session Session) {
	switch r.Method {
	case http.MethodGet:
		devices, err := s.db.ListDevices()
		if err != nil {
			jsonError(w, http.StatusInternalServerError, "unit registry unavailable")
			return
		}
		units := make([]unitView, 0, len(devices))
		for _, device := range devices {
			units = append(units, s.unitViewFor(device, session.User.ID))
		}
		writeJSON(w, http.StatusOK, units)
	case http.MethodPost:
		s.createUnit(w, r, session.User.ID)
	default:
		jsonError(w, http.StatusMethodNotAllowed, "unsupported registry operation")
	}
}

func (s *Server) createUnit(w http.ResponseWriter, r *http.Request, userID int64) {
	var device model.Device
	if err := decodeJSON(r, &device); err != nil {
		jsonError(w, http.StatusBadRequest, "unit descriptor is incomplete")
		return
	}
	if !validDeviceType(device.Type) ||
		strings.TrimSpace(device.Label) == "" || strings.TrimSpace(device.Address) == "" {
		jsonError(w, http.StatusBadRequest, "unit descriptor is outside policy")
		return
	}

	created, err := s.db.CreateDevice(device, userID)
	if err != nil {
		jsonError(w, http.StatusInternalServerError, "registry update failed")
		return
	}
	writeJSON(w, http.StatusCreated, created)
}

func validDeviceType(value string) bool {
	switch value {
	case "camera", "door", "reader", "barrier":
		return true
	default:
		return false
	}
}

func (s *Server) unitAction(w http.ResponseWriter, r *http.Request, session Session) {
	id, action, err := parseAction(r.URL.Path, "/api/units/")
	if err != nil {
		jsonError(w, http.StatusBadRequest, "invalid unit identifier")
		return
	}
	if action == "preview" {
		s.preview(w, r, id, session.User.ID)
		return
	}

	device, err := s.db.GetDevice(id)
	if err != nil {
		jsonError(w, http.StatusNotFound, "unit not found")
		return
	}
	if !device.CanManage(session.User.ID) {
		jsonError(w, http.StatusForbidden, "unit belongs to another operator")
		return
	}

	switch {
	case action == "" && r.Method == http.MethodDelete:
		s.deleteUnit(w, id)
	case action == "activate" && r.Method == http.MethodPost:
		s.activateUnit(w, device)
	case action == "pulse" && r.Method == http.MethodPost:
		s.pulseUnit(w, device)
	default:
		jsonError(w, http.StatusNotFound, "unit operation not found")
	}
}

func (s *Server) deleteUnit(w http.ResponseWriter, id int64) {
	if id <= model.LastBuiltinDeviceID {
		jsonError(w, http.StatusForbidden, "baseline unit cannot be removed")
		return
	}
	if _, err := s.removeDevice(id); err != nil {
		jsonError(w, http.StatusInternalServerError, "registry delete failed")
		return
	}
	writeJSON(w, http.StatusOK, map[string]bool{"removed": true})
}

func (s *Server) removeDevice(id int64) (bool, error) {
	removed, err := s.db.DeleteDevice(id)
	if err != nil {
		return false, err
	}
	media.Remove(s.previewDir, id)
	return removed, nil
}

func (s *Server) activateDevice(device model.Device, initialState string) (bool, error) {
	changed, err := s.db.EnableDevice(device.ID, initialState)
	if err == nil && changed && device.Type == "camera" {
		go s.primeCamera(device)
	}
	return changed, err
}

func (s *Server) activateUnit(w http.ResponseWriter, device model.Device) {
	changed, err := s.activateDevice(device, "online")
	if err != nil {
		jsonError(w, http.StatusInternalServerError, "activation transaction failed")
		return
	}
	if !changed {
		jsonError(w, http.StatusConflict, "unit already participates in the control loop")
		return
	}
	updated, _ := s.db.GetDevice(device.ID)
	writeJSON(w, http.StatusOK, updated)
}

func (s *Server) pulseUnit(w http.ResponseWriter, device model.Device) {
	if device.Type == "camera" {
		jsonError(w, http.StatusBadRequest, "pulse is not available for this unit")
		return
	}
	state := "open"
	if device.State == "open" {
		state = "locked"
	}
	if err := s.db.SetDeviceState(device.ID, state); err != nil {
		jsonError(w, http.StatusInternalServerError, "field bus did not acknowledge")
		return
	}
	updated, _ := s.db.GetDevice(device.ID)
	writeJSON(w, http.StatusOK, updated)
}
