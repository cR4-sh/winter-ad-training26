package store

import "ctf.local/skudik/internal/model"

const selectDevices = `
	SELECT unit_id, label, unit_type, address, zone_name, enabled, state, COALESCE(owner_id, 0)
	FROM field_units`

func scanDevice(row interface{ Scan(...any) error }) (model.Device, error) {
	var d model.Device
	err := row.Scan(&d.ID, &d.Label, &d.Type, &d.Address, &d.Zone, &d.Enabled, &d.State, &d.OwnerID)
	return d, err
}

func (s *Store) GetDevice(id int64) (model.Device, error) {
	return scanDevice(s.db.QueryRow(selectDevices+" WHERE unit_id = ?", id))
}

func (s *Store) ListDevices() ([]model.Device, error) {
	rows, err := s.db.Query(selectDevices + " ORDER BY unit_id")
	if err != nil {
		return nil, err
	}
	defer rows.Close()

	devices := make([]model.Device, 0)
	for rows.Next() {
		device, err := scanDevice(rows)
		if err == nil {
			devices = append(devices, device)
		}
	}
	return devices, rows.Err()
}

func (s *Store) CameraExists(address string) bool {
	var id int64
	_ = s.db.QueryRow(`
		SELECT unit_id FROM field_units
		WHERE unit_type = 'camera' AND address = ? LIMIT 1`, address).Scan(&id)
	return id != 0
}

func (s *Store) CreateDevice(device model.Device, ownerID int64) (model.Device, error) {
	result, err := s.db.Exec(`
		INSERT INTO field_units (owner_id, label, unit_type, address, zone_name, enabled, state)
		VALUES (?, ?, ?, ?, ?, 0, 'idle')`,
		ownerID, device.Label, device.Type, device.Address, device.Zone)
	if err != nil {
		return model.Device{}, err
	}
	device.ID, err = result.LastInsertId()
	device.OwnerID = ownerID
	device.State = "idle"
	return device, err
}

func (s *Store) DeleteDevice(id int64) (bool, error) {
	result, err := s.db.Exec("DELETE FROM field_units WHERE unit_id = ? AND unit_id > ?", id, model.LastBuiltinDeviceID)
	if err != nil {
		return false, err
	}
	changed, err := result.RowsAffected()
	return changed == 1, err
}

func (s *Store) EnableDevice(id int64, state string) (bool, error) {
	result, err := s.db.Exec(`
		UPDATE field_units SET enabled = 1, state = ?
		WHERE unit_id = ? AND enabled = 0`, state, id)
	if err != nil {
		return false, err
	}
	changed, err := result.RowsAffected()
	return changed != 0, err
}

func (s *Store) SetDeviceState(id int64, state string) error {
	_, err := s.db.Exec("UPDATE field_units SET state = ? WHERE unit_id = ?", state, id)
	return err
}
