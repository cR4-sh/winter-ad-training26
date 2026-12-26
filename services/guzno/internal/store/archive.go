package store

import (
	"encoding/json"

	"ctf.local/skudik/internal/model"
)

func (s *Store) ReadArchiveConfig() (model.ArchiveConfig, error) {
	var raw []byte
	err := s.db.QueryRow("SELECT payload FROM configuration_documents WHERE namespace = 'recording'").Scan(&raw)
	if err != nil {
		return model.ArchiveConfig{}, err
	}
	var config model.ArchiveConfig
	if err := json.Unmarshal(raw, &config); err != nil {
		return model.ArchiveConfig{}, err
	}
	return config, nil
}

func (s *Store) SaveArchiveConfig(raw []byte) error {
	_, err := s.db.Exec(`
		UPDATE configuration_documents SET payload = ?, revision = revision + 1
		WHERE namespace = 'recording'`, raw)
	return err
}
