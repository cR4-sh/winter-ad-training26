package store

import (
	"database/sql"

	"ctf.local/skudik/internal/model"
)

func (s *Store) ListStudents() ([]model.Student, error) {
	rows, err := s.db.Query(`
		SELECT student_id, full_name, cohort, email, phone,
		       avatar IS NOT NULL AND OCTET_LENGTH(avatar) > 0, avatar_mime, UNIX_TIMESTAMP(updated_at)
		FROM students ORDER BY full_name`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()

	students := make([]model.Student, 0)
	for rows.Next() {
		var student model.Student
		err := rows.Scan(&student.ID, &student.FullName, &student.Cohort, &student.Email,
			&student.Phone, &student.HasAvatar, &student.AvatarType, &student.UpdatedAt)
		if err == nil {
			student.LegacyProfile = student.ID == model.LegacyProfileID
			students = append(students, student)
		}
	}
	return students, rows.Err()
}

func (s *Store) UpdateStudent(id int64, update model.StudentUpdate) (bool, error) {
	result, err := s.db.Exec(`
		UPDATE students SET full_name = ?, cohort = ?, email = ?, phone = ?
		WHERE student_id = ?`, update.FullName, update.Cohort, update.Email, update.Phone, id)
	if err != nil {
		return false, err
	}
	return s.studentMatched(id, result), nil
}

func (s *Store) SaveStudentAvatar(id int64, data []byte, mediaType string) (bool, error) {
	result, err := s.db.Exec(`
		UPDATE students SET avatar = ?, avatar_mime = ? WHERE student_id = ?`, data, mediaType, id)
	if err != nil {
		return false, err
	}
	return s.studentMatched(id, result), nil
}

// MariaDB reports zero affected rows when the submitted values are unchanged.
func (s *Store) studentMatched(id int64, result sql.Result) bool {
	if changed, _ := result.RowsAffected(); changed > 0 {
		return true
	}
	var exists bool
	err := s.db.QueryRow("SELECT EXISTS(SELECT 1 FROM students WHERE student_id = ?)", id).Scan(&exists)
	return err == nil && exists
}

func (s *Store) GetStudentAvatar(id int64) ([]byte, string, error) {
	var data []byte
	var mediaType string
	err := s.db.QueryRow("SELECT avatar, avatar_mime FROM students WHERE student_id = ?", id).
		Scan(&data, &mediaType)
	return data, mediaType, err
}
