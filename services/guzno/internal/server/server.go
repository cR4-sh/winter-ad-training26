package server

import (
	"fmt"
	"log"
	"net/http"
	"os"
	"path/filepath"
	"sync"
	"time"

	"ctf.local/skudik/internal/model"
	"ctf.local/skudik/internal/store"
)

type Server struct {
	db         *store.Store
	avatarDir  string
	previewDir string

	frameMu sync.RWMutex
	frames  map[int64][]byte

	archiveMu      sync.RWMutex
	archiveConfig  model.ArchiveConfig
	archiveUpdates chan archiveUpdate
}

func New(db *store.Store) (*http.Server, error) {
	root := envOr("STORAGE_ROOT", "/var/lib/skudik")
	app := &Server{
		db:             db,
		avatarDir:      envOr("AVATAR_DIR", filepath.Join(root, "avatars")),
		previewDir:     envOr("PREVIEW_DIR", filepath.Join(root, "previews")),
		frames:         make(map[int64][]byte),
		archiveUpdates: make(chan archiveUpdate, 8),
	}
	archiveDir := envOr("ARCHIVE_DIR", filepath.Join(root, "archive"))
	for _, dir := range []string{archiveDir, app.avatarDir, app.previewDir} {
		if err := os.MkdirAll(dir, 0o750); err != nil {
			log.Printf("cannot create %s: %v", dir, err)
		}
	}

	config, err := db.ReadArchiveConfig()
	if err != nil {
		return nil, fmt.Errorf("cannot load archive settings: %w", err)
	}
	app.archiveConfig = config
	go app.processArchiveUpdates()
	internal := &http.Server{
		Addr:              envOr("INTERNAL_LISTEN_ADDR", "127.0.0.1:8082"),
		Handler:           app.internalRoutes(),
		ReadHeaderTimeout: 5 * time.Second,
	}
	go func() {
		log.Printf("Skudik internal avatar link listening on %s", internal.Addr)
		if err := internal.ListenAndServe(); err != nil {
			log.Printf("internal avatar link stopped: %v", err)
		}
	}()

	webRoot := envOr("WEB_ROOT", "/usr/share/skudik/front")
	return &http.Server{
		Addr:              envOr("LISTEN_ADDR", ":8081"),
		Handler:           requestLog(app.routes(webRoot)),
		ReadHeaderTimeout: 5 * time.Second,
		IdleTimeout:       60 * time.Second,
	}, nil
}

func envOr(name, fallback string) string {
	if value := os.Getenv(name); value != "" {
		return value
	}
	return fallback
}
