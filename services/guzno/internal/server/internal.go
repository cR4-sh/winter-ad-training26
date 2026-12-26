package server

import (
	"net/http"
	"strings"
)

func (s *Server) internalRoutes() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("/users/", s.internalUserAvatar)
	return mux
}

func (s *Server) internalUserAvatar(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodGet {
		http.Error(w, "method not allowed", http.StatusMethodNotAllowed)
		return
	}
	path := strings.TrimPrefix(r.URL.Path, "/users/")
	login, ok := strings.CutSuffix(path, "/avatar")
	if !ok || login == "" || strings.Contains(login, "/") {
		http.NotFound(w, r)
		return
	}
	user, _, err := s.db.GetUserCredentials(login)
	if err != nil {
		http.NotFound(w, r)
		return
	}
	serveMedia(w, s.avatarDir, user.ID, "avatar is not set")
}
