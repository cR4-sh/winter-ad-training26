package server

import (
	"encoding/json"
	"io"
	"net/http"
	"strconv"
	"strings"
)

// Both /<id> and /<id>/<action> are valid resource paths.
func parseAction(path, prefix string) (int64, string, error) {
	path = strings.Trim(strings.TrimPrefix(path, prefix), "/")
	rawID, action, _ := strings.Cut(path, "/")
	id, err := strconv.ParseInt(rawID, 10, 64)
	return id, action, err
}

func decodeJSON(r *http.Request, target any) error {
	decoder := json.NewDecoder(io.LimitReader(r.Body, 2<<20))
	decoder.DisallowUnknownFields()
	return decoder.Decode(target)
}

func writeJSON(w http.ResponseWriter, status int, value any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.Header().Set("Cache-Control", "no-store")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(value)
}

func jsonError(w http.ResponseWriter, status int, message string) {
	writeJSON(w, status, map[string]string{"error": message})
}
