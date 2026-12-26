package server

import (
	"net/http"
	"net/url"
	"strconv"
	"strings"

	"ctf.local/skudik/internal/model"
)

// /api/devices uses the same devices with the older API's field names and responses.

type CameraRequest struct {
	Name             string `json:"name"`
	Host             string `json:"host"`
	Port             int    `json:"port"`
	Login            string `json:"login"`
	Password         string `json:"password"`
	CameraTemplateID int    `json:"camera_template_id"`
	SegmentID        int    `json:"segment_id"`
}

func (s *Server) registerCamera(w http.ResponseWriter, r *http.Request, session Session) {
	if r.Method != http.MethodPut {
		jsonError(w, http.StatusMethodNotAllowed, "camera registration requires PUT")
		return
	}
	var input CameraRequest
	if err := decodeJSON(r, &input); err != nil || input.Name == "" || input.Host == "" ||
		input.Port < 1 || input.Port > 65535 {
		jsonError(w, http.StatusBadRequest, "camera registration packet is incomplete")
		return
	}
	address := cameraAddress(input.Host, input.Port)
	if s.db.CameraExists(address) {
		jsonError(w, http.StatusConflict, "a source with this network endpoint is already registered")
		return
	}

	camera, err := s.db.CreateDevice(model.Device{
		Label:   input.Name,
		Type:    "camera",
		Address: address,
		Zone:    "External Video Source",
	}, session.User.ID)
	if err != nil {
		jsonError(w, http.StatusInternalServerError, "camera registry transaction failed")
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"id": camera.ID, "name": camera.Label})
}

func cameraAddress(host string, port int) string {
	if strings.Contains(host, ":") && !strings.HasPrefix(host, "[") {
		host = "[" + host + "]"
	}
	endpoint := url.URL{Scheme: "http", Host: host + ":" + strconv.Itoa(port), Path: "/"}
	return endpoint.String()
}

func (s *Server) devices(w http.ResponseWriter, r *http.Request, _ Session) {
	if r.Method != http.MethodGet {
		jsonError(w, http.StatusMethodNotAllowed, "device registry is read-only at this route")
		return
	}
	devices, err := s.db.ListDevices()
	if err != nil {
		jsonError(w, http.StatusInternalServerError, "device registry unavailable")
		return
	}

	items := make([]map[string]any, 0, len(devices))
	for _, device := range devices {
		host := device.Address
		if parsed, err := url.Parse(host); err == nil && parsed.Hostname() != "" {
			host = parsed.Hostname()
		}
		items = append(items, map[string]any{
			"id":      device.ID,
			"name":    device.Label,
			"type":    device.Type,
			"host":    host,
			"ip_addr": host,
			"zone":    device.Zone,
			"active":  device.Enabled,
			"state":   device.State,
		})
	}
	writeJSON(w, http.StatusOK, items)
}

func (s *Server) deviceAction(w http.ResponseWriter, r *http.Request, session Session) {
	id, action, err := parseAction(r.URL.Path, "/api/devices/")
	if err != nil {
		jsonError(w, http.StatusBadRequest, "device identifier is invalid")
		return
	}
	device, err := s.db.GetDevice(id)
	if err != nil {
		jsonError(w, http.StatusNotFound, "device was not found")
		return
	}
	if !device.CanManage(session.User.ID) {
		jsonError(w, http.StatusForbidden, "device belongs to another operator")
		return
	}

	switch {
	case action == "" && r.Method == http.MethodDelete:
		s.deleteLegacyDevice(w, id)
	case action == "activate" && r.Method == http.MethodPost:
		s.activateLegacyDevice(w, device)
	default:
		jsonError(w, http.StatusNotFound, "device command is not available")
	}
}

func (s *Server) deleteLegacyDevice(w http.ResponseWriter, id int64) {
	if id <= model.LastBuiltinDeviceID {
		jsonError(w, http.StatusForbidden, "baseline device cannot be removed")
		return
	}
	removed, err := s.removeDevice(id)
	if err != nil {
		jsonError(w, http.StatusInternalServerError, "device removal failed")
		return
	}
	writeJSON(w, http.StatusOK, map[string]bool{"removed": removed})
}

func (s *Server) activateLegacyDevice(w http.ResponseWriter, device model.Device) {
	changed, err := s.activateDevice(device, "starting")
	if err != nil {
		jsonError(w, http.StatusInternalServerError, "activation could not be committed")
		return
	}
	if !changed {
		jsonError(w, http.StatusConflict, "device is already part of the active topology")
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"id": device.ID, "active": true})
}
