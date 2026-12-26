package model

import "strings"

type User struct {
	ID          int64  `json:"id"`
	Login       string `json:"login"`
	DisplayName string `json:"displayName"`
}

// The first five devices are provided by db/init.sql.
const LastBuiltinDeviceID = 5

type Device struct {
	ID      int64  `json:"id"`
	OwnerID int64  `json:"-"`
	Label   string `json:"label"`
	Type    string `json:"type"`
	Address string `json:"address"`
	Zone    string `json:"zone"`
	Enabled bool   `json:"enabled"`
	State   string `json:"state"`
}

func (d Device) CanManage(userID int64) bool {
	return d.OwnerID == 0 || d.OwnerID == userID
}

const LegacyProfileID int64 = 31

type Student struct {
	ID            int64  `json:"id"`
	FullName      string `json:"fullName"`
	Cohort        string `json:"cohort"`
	Email         string `json:"email"`
	Phone         string `json:"phone"`
	HasAvatar     bool   `json:"hasAvatar"`
	AvatarType    string `json:"avatarType,omitempty"`
	LegacyProfile bool   `json:"legacyProfile,omitempty"`
	UpdatedAt     int64  `json:"updatedAt"`
}

type StudentUpdate struct {
	FullName string `json:"fullName"`
	Cohort   string `json:"cohort"`
	Email    string `json:"email"`
	Phone    string `json:"phone"`
}

func (u StudentUpdate) Valid() bool {
	return u.FullName != "" && len(u.FullName) <= 120 &&
		u.Cohort != "" && len(u.Cohort) <= 48 &&
		strings.Contains(u.Email, "@") && len(u.Email) <= 190 &&
		len(u.Phone) <= 40
}

type ArchiveConfig struct {
	PreRecord  string `json:"videoPreRecordTime"`
	Record     string `json:"videoRecordTime"`
	FrameRate  string `json:"videoFrameRate"`
	StorageDir string `json:"videoStorageDir"`
}
