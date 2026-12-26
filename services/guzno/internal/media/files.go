package media

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strconv"
)

// Avatars and camera previews each use a .bin file and a JSON metadata file.
type Meta struct {
	OwnerID   int64  `json:"ownerId,omitempty"`
	MIME      string `json:"mime"`
	Size      int    `json:"size"`
	UpdatedAt int64  `json:"updatedAt"`
}

func mediaPath(dir string, id int64, extension string) string {
	return filepath.Join(dir, strconv.FormatInt(id, 10)+extension)
}

func ReadMeta(dir string, id int64) Meta {
	var meta Meta
	raw, err := os.ReadFile(mediaPath(dir, id, ".json"))
	if err != nil || json.Unmarshal(raw, &meta) != nil {
		return Meta{}
	}
	return meta
}

func Save(dir string, id int64, data []byte, meta Meta) error {
	if err := os.WriteFile(mediaPath(dir, id, ".bin"), data, 0o640); err != nil {
		return err
	}
	raw, err := json.Marshal(meta)
	if err != nil {
		return err
	}
	return os.WriteFile(mediaPath(dir, id, ".json"), raw, 0o640)
}

func Read(dir string, id int64) (Meta, []byte, error) {
	meta := ReadMeta(dir, id)
	if meta.Size == 0 {
		return Meta{}, nil, os.ErrNotExist
	}
	data, err := os.ReadFile(mediaPath(dir, id, ".bin"))
	return meta, data, err
}

func Remove(dir string, id int64) {
	_ = os.Remove(mediaPath(dir, id, ".bin"))
	_ = os.Remove(mediaPath(dir, id, ".json"))
}
