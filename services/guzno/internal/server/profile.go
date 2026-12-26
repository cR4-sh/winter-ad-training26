package server

import (
	"net/http"
	"os"
	"strings"
	"time"

	"ctf.local/skudik/internal/media"
)

func (s *Server) me(w http.ResponseWriter, _ *http.Request, session Session) {
	avatar := media.ReadMeta(s.avatarDir, session.User.ID)
	writeJSON(w, http.StatusOK, map[string]any{
		"user": session.User,
		"avatar": map[string]any{
			"hasAvatar": avatar.Size > 0,
			"mime":      avatar.MIME,
			"updatedAt": avatar.UpdatedAt,
		},
		"expiresAt": session.ExpiresAt,
	})
}

func (s *Server) updateProfile(w http.ResponseWriter, r *http.Request, session Session) {
	if r.Method != http.MethodPut {
		jsonError(w, http.StatusMethodNotAllowed, "profile update operation expected")
		return
	}
	var input struct {
		DisplayName string `json:"displayName"`
	}
	if err := decodeJSON(r, &input); err != nil {
		jsonError(w, http.StatusBadRequest, "profile payload is malformed")
		return
	}
	name := strings.TrimSpace(input.DisplayName)
	if name == "" || len(name) > 255 {
		jsonError(w, http.StatusBadRequest, "display name is outside policy")
		return
	}

	user := session.User
	if err := s.db.SetDisplayName(user.ID, name); err != nil {
		jsonError(w, http.StatusInternalServerError, "profile update failed")
		return
	}
	user.DisplayName = name
	writeJSON(w, http.StatusOK, map[string]any{"user": user})
}

func (s *Server) avatar(w http.ResponseWriter, r *http.Request, session Session) {
	switch r.Method {
	case http.MethodGet:
		serveMedia(w, s.avatarDir, session.User.ID, "avatar is not set")
	case http.MethodPost:
		s.uploadAvatar(w, r, session.User.ID)
	default:
		jsonError(w, http.StatusMethodNotAllowed, "unsupported avatar operation")
	}
}

var avatarUpload = uploadSpec{
	field: "image", name: "avatar image", missing: "avatar image is absent",
	maxFileMB: 2, maxBodyMB: 3,
}

func (s *Server) uploadAvatar(w http.ResponseWriter, r *http.Request, userID int64) {
	data, err := avatarUpload.read(w, r)
	if err != nil {
		jsonError(w, http.StatusBadRequest, err.Error())
		return
	}
	mediaType := http.DetectContentType(data)
	if mediaType != "image/png" && mediaType != "image/jpeg" {
		jsonError(w, http.StatusBadRequest, "only PNG and JPEG avatars are accepted")
		return
	}
	if err := os.MkdirAll(s.avatarDir, 0o750); err != nil {
		jsonError(w, http.StatusInternalServerError, "avatar store is unavailable")
		return
	}

	meta := media.Meta{MIME: mediaType, Size: len(data), UpdatedAt: time.Now().Unix()}
	if err := media.Save(s.avatarDir, userID, data, meta); err != nil {
		jsonError(w, http.StatusInternalServerError, "avatar could not be stored")
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{
		"hasAvatar": true,
		"mime":      meta.MIME,
		"size":      meta.Size,
		"updatedAt": meta.UpdatedAt,
	})
}
