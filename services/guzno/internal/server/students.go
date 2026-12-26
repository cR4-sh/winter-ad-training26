package server

import (
	"bytes"
	"database/sql"
	"encoding/xml"
	"errors"
	"io"
	"net/http"
	"strconv"
	"strings"

	"ctf.local/skudik/internal/model"
)

const legacyProfileOwner = "Secret Bob"

func (s *Server) students(w http.ResponseWriter, r *http.Request, _ Session) {
	if r.Method != http.MethodGet {
		jsonError(w, http.StatusMethodNotAllowed, "student directory is read-only at this route")
		return
	}
	students, err := s.db.ListStudents()
	if err != nil {
		jsonError(w, http.StatusInternalServerError, "student directory is unavailable")
		return
	}
	writeJSON(w, http.StatusOK, students)
}

func (s *Server) studentAction(w http.ResponseWriter, r *http.Request, _ Session) {
	id, action, err := parseAction(r.URL.Path, "/api/students/")
	if err != nil || id < 1 || strings.Contains(action, "/") {
		jsonError(w, http.StatusBadRequest, "student identifier is invalid")
		return
	}

	switch {
	case action == "" && r.Method == http.MethodPut:
		s.editStudent(w, r, id)
	case action == "avatar" && r.Method == http.MethodGet:
		s.serveStudentAvatar(w, id)
	case action == "avatar" && r.Method == http.MethodPost:
		s.uploadStudentAvatar(w, r, id)
	case action == "avatar":
		jsonError(w, http.StatusMethodNotAllowed, "unsupported student avatar operation")
	default:
		jsonError(w, http.StatusNotFound, "student operation was not found")
	}
}

func (s *Server) editStudent(w http.ResponseWriter, r *http.Request, id int64) {
	var update model.StudentUpdate
	if err := decodeJSON(r, &update); err != nil {
		jsonError(w, http.StatusBadRequest, "student profile is incomplete")
		return
	}
	update.FullName = strings.TrimSpace(update.FullName)
	update.Cohort = strings.TrimSpace(update.Cohort)
	update.Email = strings.TrimSpace(update.Email)
	update.Phone = strings.TrimSpace(update.Phone)
	if !update.Valid() {
		jsonError(w, http.StatusBadRequest, "student profile is incomplete")
		return
	}

	found, err := s.db.UpdateStudent(id, update)
	if err != nil {
		jsonError(w, http.StatusConflict, "student profile could not be updated")
		return
	}
	if !found {
		jsonError(w, http.StatusNotFound, "student was not found")
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"id": id, "updated": true})
}

var studentAvatarUpload = uploadSpec{
	field: "image", name: "image", missing: "image part is absent",
	maxFileMB: 2, maxBodyMB: 3,
}

func (s *Server) uploadStudentAvatar(w http.ResponseWriter, r *http.Request, id int64) {
	data, err := studentAvatarUpload.read(w, r)
	if err != nil {
		jsonError(w, http.StatusBadRequest, err.Error())
		return
	}
	mediaType, err := classifyStudentAvatar(id, data)
	if err != nil {
		jsonError(w, http.StatusBadRequest, err.Error())
		return
	}
	found, err := s.db.SaveStudentAvatar(id, data, mediaType)
	if err != nil {
		jsonError(w, http.StatusInternalServerError, "student avatar could not be updated")
		return
	}
	if !found {
		jsonError(w, http.StatusNotFound, "student was not found")
		return
	}

	response := map[string]any{"id": id, "hasAvatar": true, "storedType": mediaType}
	if id == model.LegacyProfileID {
		response["profileOwner"] = legacyProfileOwner
		response["legacyImport"] = true
	}
	writeJSON(w, http.StatusOK, response)
}

func classifyStudentAvatar(id int64, data []byte) (string, error) {
	mediaType := http.DetectContentType(data)
	if mediaType == "image/png" || mediaType == "image/jpeg" {
		return mediaType, nil
	}
	if id != model.LegacyProfileID {
		return "", errors.New("only PNG and JPEG images are accepted")
	}

	trimmed := bytes.TrimSpace(data)
	lowered := bytes.ToLower(trimmed)
	if bytes.HasPrefix(lowered, []byte("<!doctype html")) || bytes.HasPrefix(lowered, []byte("<html")) {
		return "text/html", nil
	}

	decoder := xml.NewDecoder(bytes.NewReader(trimmed))
	hasRoot := false
	for {
		token, err := decoder.Token()
		if errors.Is(err, io.EOF) {
			break
		}
		if err != nil {
			return "", errors.New("legacy profile document is malformed")
		}
		if _, ok := token.(xml.StartElement); ok {
			hasRoot = true
		}
	}
	if hasRoot {
		return "application/xml", nil
	}
	return "", errors.New("Secret Bob profile accepts PNG, JPEG, HTML, or XML")
}

func (s *Server) serveStudentAvatar(w http.ResponseWriter, id int64) {
	data, mediaType, err := s.db.GetStudentAvatar(id)
	if errors.Is(err, sql.ErrNoRows) || len(data) == 0 {
		http.Error(w, "image was not found", http.StatusNotFound)
		return
	}
	if err != nil {
		http.Error(w, "image is unavailable", http.StatusInternalServerError)
		return
	}
	w.Header().Set("X-Content-Type-Options", "nosniff")
	if mediaType == "image/png" || mediaType == "image/jpeg" {
		w.Header().Set("Content-Type", mediaType)
	} else if id == model.LegacyProfileID && (mediaType == "text/html" || mediaType == "application/xml") {
		w.Header().Set("Content-Type", "application/octet-stream")
		w.Header().Set("Content-Disposition", `attachment; filename="legacy-profile-31.bin"`)
		w.Header().Set("Content-Security-Policy", "default-src 'none'; sandbox")
	} else {
		http.Error(w, "image is unavailable", http.StatusInternalServerError)
		return
	}
	w.Header().Set("Content-Length", strconv.Itoa(len(data)))
	w.Header().Set("Cache-Control", "private, no-store")
	w.WriteHeader(http.StatusOK)
	_, _ = w.Write(data)
}
