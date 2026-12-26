package server

import (
	"errors"
	"net/http"
	"regexp"
	"strings"
	"time"

	"ctf.local/skudik/internal/auth"
	"ctf.local/skudik/internal/model"
)

type Session struct {
	User      model.User
	ExpiresAt time.Time
}

const sessionLifetime = 8 * time.Hour

type LoginRequest struct {
	AuthType            string `json:"authType"`
	KeycloakAccessToken string `json:"keyCloakAccessToken"`
	Login               string `json:"login"`
	Password            string `json:"password"`
}

type RegisterRequest struct {
	Login       string `json:"login"`
	Password    string `json:"password"`
	DisplayName string `json:"displayName"`
}

var loginPattern = regexp.MustCompile(`^[A-Za-z0-9._-]{3,32}$`)

func (s *Server) register(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost {
		jsonError(w, http.StatusMethodNotAllowed, "registration operation expected")
		return
	}
	var input RegisterRequest
	if err := decodeJSON(r, &input); err != nil {
		jsonError(w, http.StatusBadRequest, "malformed registration envelope")
		return
	}
	login := strings.TrimSpace(input.Login)
	displayName := strings.TrimSpace(input.DisplayName)
	if !loginPattern.MatchString(login) || len(input.Password) < 6 || len(input.Password) > 128 ||
		displayName == "" || len(displayName) > 255 {
		jsonError(w, http.StatusBadRequest, "registration details are outside policy")
		return
	}

	user, err := s.db.CreateUser(login, auth.HashPassword(input.Password), displayName)
	if err != nil {
		jsonError(w, http.StatusConflict, "login is already registered")
		return
	}
	writeJSON(w, http.StatusCreated, map[string]any{"user": user})
}

func (s *Server) login(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost {
		jsonError(w, http.StatusMethodNotAllowed, "unsupported request mode")
		return
	}
	var input LoginRequest
	if err := decodeJSON(r, &input); err != nil {
		jsonError(w, http.StatusBadRequest, "malformed authentication envelope")
		return
	}
	user, subject, err := s.authenticate(input)
	if err != nil {
		jsonError(w, http.StatusUnauthorized, "authentication declined")
		return
	}

	token, err := auth.SignSessionToken(subject, user.ID, time.Now().Add(sessionLifetime))
	if err != nil {
		jsonError(w, http.StatusInternalServerError, "session allocator unavailable")
		return
	}
	http.SetCookie(w, &http.Cookie{
		Name:     "token",
		Value:    token,
		Path:     "/",
		HttpOnly: true,
		SameSite: http.SameSiteLaxMode,
		MaxAge:   int(sessionLifetime.Seconds()),
	})
	writeJSON(w, http.StatusOK, map[string]any{"token": token, "user": user})
}

func (s *Server) authenticate(input LoginRequest) (model.User, string, error) {
	switch input.AuthType {
	case "password":
		user, err := s.getUserByPassword(input.Login, input.Password)
		return user, user.Login, err
	case "keycloak":
		claims, err := auth.UnpackUnsignedClaims(input.KeycloakAccessToken)
		if err != nil {
			return model.User{}, "", err
		}
		user, err := s.db.GetKeycloakUser(claims.Subject)
		return user, claims.Subject, err
	default:
		return model.User{}, "", errors.New("unknown identity provider")
	}
}

func (s *Server) getUserByPassword(login, password string) (model.User, error) {
	user, expected, err := s.db.GetUserCredentials(login)
	if err != nil {
		return model.User{}, err
	}
	if !auth.PasswordMatches(expected, password) {
		return model.User{}, errors.New("invalid credentials")
	}
	return user, nil
}

func (s *Server) logout(w http.ResponseWriter, r *http.Request, _ Session) {
	if r.Method != http.MethodPost {
		jsonError(w, http.StatusMethodNotAllowed, "logout operation expected")
		return
	}
	http.SetCookie(w, &http.Cookie{Name: "token", Value: "", Path: "/", MaxAge: -1, HttpOnly: true})
	writeJSON(w, http.StatusOK, map[string]bool{"closed": true})
}

func requestToken(r *http.Request) string {
	header := r.Header.Get("Authorization")
	if strings.HasPrefix(strings.ToLower(header), "bearer ") {
		if token := strings.TrimSpace(header[len("Bearer "):]); token != "" {
			return token
		}
	}
	if cookie, err := r.Cookie("token"); err == nil && cookie.Value != "" {
		return cookie.Value
	}
	return r.URL.Query().Get("token")
}

func (s *Server) sessionFor(r *http.Request) (Session, bool) {
	claims, err := auth.VerifySessionToken(requestToken(r))
	if err != nil {
		return Session{}, false
	}
	user, err := s.db.SessionUser(claims.Subject)
	if err != nil {
		return Session{}, false
	}

	expiresAt := time.Now().Add(sessionLifetime)
	if claims.ExpiresAt != 0 {
		expiresAt = time.Unix(claims.ExpiresAt, 0)
	}
	return Session{User: user, ExpiresAt: expiresAt}, true
}
