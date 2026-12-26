package main

import (
	"errors"
	"log"
	"net/http"
	"os"
	"strings"
	"time"

	"ctf.local/skudik/internal/server"
	"ctf.local/skudik/internal/store"
)

func main() {
	dsn := strings.TrimSpace(os.Getenv("DATABASE_DSN"))
	if dsn == "" {
		log.Fatal("DATABASE_DSN is required")
	}
	db, err := store.Open(dsn, 45*time.Second)
	if err != nil {
		log.Fatalf("cannot connect to database: %v", err)
	}
	defer db.Close()

	srv, err := server.New(db)
	if err != nil {
		log.Fatalf("cannot start server: %v", err)
	}
	log.Printf("Skudik listening on %s", srv.Addr)
	if err := srv.ListenAndServe(); !errors.Is(err, http.ErrServerClosed) {
		log.Fatal(err)
	}
}
