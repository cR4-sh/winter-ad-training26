package server

import (
	"log"
	"net/http"
	"path/filepath"
	"strings"
	"time"

	"ctf.local/skudik/internal/media"
)

func (s *Server) routes(webRoot string) http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("/api/system/register", s.register)
	mux.HandleFunc("/api/system/auth", s.login)
	mux.HandleFunc("/api/session/me", s.withSession(s.me))
	mux.HandleFunc("/api/session/profile", s.withSession(s.updateProfile))
	mux.HandleFunc("/api/session/avatar", s.withSession(s.avatar))
	mux.HandleFunc("/api/session/logout", s.withSession(s.logout))

	mux.HandleFunc("/api/units", s.withSession(s.units))
	mux.HandleFunc("/api/units/", s.withSession(s.unitAction))
	mux.HandleFunc("/api/devices", s.withSession(s.devices))
	mux.HandleFunc("/api/devices/camera", s.withSession(s.registerCamera))
	mux.HandleFunc("/api/devices/", s.withSession(s.deviceAction))

	mux.HandleFunc("/api/students", s.withSession(s.students))
	mux.HandleFunc("/api/students/", s.withSession(s.studentAction))
	mux.HandleFunc("/api/system/settings/video", s.withSession(s.archiveSettings))
	mux.HandleFunc("/api/ws", s.webSocket)
	mux.HandleFunc("/simulator/frame/", media.SimulatedFrame)
	mux.Handle("/", s.rootHandler(spaFiles(http.Dir(webRoot))))
	return mux
}

type sessionHandler func(http.ResponseWriter, *http.Request, Session)

func (s *Server) withSession(next sessionHandler) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		session, ok := s.sessionFor(r)
		if !ok {
			jsonError(w, http.StatusUnauthorized, "valid control session required")
			return
		}
		next(w, r, session)
	}
}

// Older clients connect to /<token> instead of /api/ws.
func (s *Server) rootHandler(static http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if strings.EqualFold(r.Header.Get("Upgrade"), "websocket") {
			token := strings.Trim(r.URL.Path, "/")
			if token != "" && !strings.Contains(token, "/") {
				query := r.URL.Query()
				query.Set("token", token)
				r.URL.RawQuery = query.Encode()
				s.webSocket(w, r)
				return
			}
		}
		static.ServeHTTP(w, r)
	})
}

func spaFiles(next http.FileSystem) http.Handler {
	server := http.FileServer(next)
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if strings.HasPrefix(r.URL.Path, "/api/") || strings.HasPrefix(r.URL.Path, "/simulator/") {
			http.NotFound(w, r)
			return
		}
		name := strings.TrimPrefix(filepath.Clean(r.URL.Path), "/")
		if name == "." || name == "" {
			name = "index.html"
		}
		if strings.EqualFold(filepath.Ext(name), ".mp4") {
			w.Header().Set("Cache-Control", "no-store")
		}
		file, err := next.Open(name)
		if err != nil {
			r.URL.Path = "/"
		}
		if file != nil {
			file.Close()
		}
		server.ServeHTTP(w, r)
	})
}

func requestLog(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		started := time.Now()
		next.ServeHTTP(w, r)
		if !strings.HasPrefix(r.URL.Path, "/simulator/") {
			log.Printf("%s %s %s", r.Method, r.URL.Path, time.Since(started).Round(time.Millisecond))
		}
	})
}
