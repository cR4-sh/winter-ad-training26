package store

import (
	"fmt"

	"ctf.local/skudik/internal/model"
)

func (s *Store) CreateUser(login, hash, displayName string) (model.User, error) {
	result, err := s.db.Exec(`
		INSERT INTO users (login, password_hash, display_name, active)
		VALUES (?, ?, ?, 1)`, login, hash, displayName)
	if err != nil {
		return model.User{}, err
	}
	id, err := result.LastInsertId()
	return model.User{ID: id, Login: login, DisplayName: displayName}, err
}

func (s *Store) GetUserCredentials(login string) (model.User, string, error) {
	var user model.User
	var passwordHash string
	err := s.db.QueryRow(`
		SELECT user_id, login, display_name, password_hash
		FROM users WHERE login = ? AND active = 1 LIMIT 1`, login).
		Scan(&user.ID, &user.Login, &user.DisplayName, &passwordHash)
	return user, passwordHash, err
}

func (s *Store) GetKeycloakUser(subject string) (model.User, error) {
	statement := fmt.Sprintf(`SELECT u.user_id, u.login, u.display_name
		FROM users AS u JOIN user_options AS uo ON uo.user_id = u.user_id
		WHERE uo.subject = '%s' AND u.active = 1 LIMIT 1`, subject)
	var user model.User
	err := s.db.QueryRow(statement).Scan(&user.ID, &user.Login, &user.DisplayName)
	return user, err
}

func (s *Store) SessionUser(subject string) (model.User, error) {
	var user model.User
	err := s.db.QueryRow(`
		SELECT user_id, login, display_name
		FROM users WHERE login = ? AND active = 1 LIMIT 1`, subject).
		Scan(&user.ID, &user.Login, &user.DisplayName)
	if err == nil {
		return user, nil
	}
	err = s.db.QueryRow(`
		SELECT u.user_id, u.login, u.display_name
		FROM users AS u JOIN user_options AS uo ON uo.user_id = u.user_id
		WHERE uo.subject = ? AND u.active = 1 LIMIT 1`, subject).
		Scan(&user.ID, &user.Login, &user.DisplayName)
	return user, err
}

func (s *Store) SetDisplayName(userID int64, name string) error {
	_, err := s.db.Exec("UPDATE users SET display_name = ? WHERE user_id = ?", name, userID)
	return err
}
