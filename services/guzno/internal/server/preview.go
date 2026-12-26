package server

import (
	"net/http"
	"os"
	"time"

	"ctf.local/skudik/internal/media"
	"ctf.local/skudik/internal/model"
)

type unitView struct {
	model.Device
	HasPreview       bool   `json:"hasPreview"`
	PreviewOwned     bool   `json:"previewOwned,omitempty"`
	PreviewMime      string `json:"previewMime,omitempty"`
	PreviewUpdatedAt int64  `json:"previewUpdatedAt,omitempty"`
}

func (s *Server) unitViewFor(device model.Device, userID int64) unitView {
	meta := media.ReadMeta(s.previewDir, device.ID)
	view := unitView{Device: device, HasPreview: meta.Size > 0}
	if device.OwnerID != 0 && device.OwnerID != userID {
		view.Address = ""
	}
	if view.HasPreview && meta.OwnerID == userID {
		view.PreviewOwned = true
		view.PreviewMime = meta.MIME
		view.PreviewUpdatedAt = meta.UpdatedAt
	}
	return view
}

func (s *Server) preview(w http.ResponseWriter, r *http.Request, id, userID int64) {
	switch r.Method {
	case http.MethodGet:
		serveMedia(w, s.previewDir, id, "camera preview was not found")
	case http.MethodPost:
		s.uploadPreview(w, r, id, userID)
	default:
		jsonError(w, http.StatusMethodNotAllowed, "unsupported preview operation")
	}
}

var previewUpload = uploadSpec{
	field: "preview", name: "preview media", missing: "preview media is absent",
	maxFileMB: 8, maxBodyMB: 12,
}

func (s *Server) uploadPreview(w http.ResponseWriter, r *http.Request, id, userID int64) {
	device, err := s.db.GetDevice(id)
	if err != nil || device.Type != "camera" {
		jsonError(w, http.StatusNotFound, "camera was not found")
		return
	}
	if !device.CanManage(userID) {
		jsonError(w, http.StatusForbidden, "camera belongs to another operator")
		return
	}

	data, err := previewUpload.read(w, r)
	if err != nil {
		jsonError(w, http.StatusBadRequest, err.Error())
		return
	}
	mediaType, ok := detectPreviewMediaType(data)
	if !ok {
		jsonError(w, http.StatusBadRequest, "only PNG, JPEG, or MP4 previews are accepted")
		return
	}
	existing := media.ReadMeta(s.previewDir, id)
	if existing.Size > 0 && existing.OwnerID != userID {
		jsonError(w, http.StatusForbidden, "preview belongs to another operator")
		return
	}
	if err := os.MkdirAll(s.previewDir, 0o750); err != nil {
		jsonError(w, http.StatusInternalServerError, "preview store is unavailable")
		return
	}

	meta := media.Meta{OwnerID: userID, MIME: mediaType, Size: len(data), UpdatedAt: time.Now().Unix()}
	if err := media.Save(s.previewDir, id, data, meta); err != nil {
		jsonError(w, http.StatusInternalServerError, "preview media could not be stored")
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{
		"id":         id,
		"hasPreview": true,
		"mime":       meta.MIME,
		"size":       meta.Size,
		"updatedAt":  meta.UpdatedAt,
	})
}

func detectPreviewMediaType(data []byte) (string, bool) {
	mediaType := http.DetectContentType(data)
	if mediaType == "image/png" || mediaType == "image/jpeg" {
		return mediaType, true
	}
	if len(data) >= 12 && string(data[4:8]) == "ftyp" {
		return "video/mp4", true
	}
	return "", false
}
