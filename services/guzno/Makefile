GO_CACHE := $(CURDIR)/../../work/skudik-gocache
GO_MOD_CACHE := $(CURDIR)/../../work/skudik-gomod
GO_ENV := GOCACHE=$(GO_CACHE) GOMODCACHE=$(GO_MOD_CACHE)

.PHONY: fmt test vet build player up down reset logs

fmt:
	gofmt -w main.go internal

test:
	$(GO_ENV) go test ./...

vet:
	$(GO_ENV) go vet ./...

build:
	mkdir -p dist/player
	$(GO_ENV) CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -trimpath -buildvcs=false -ldflags="-s -w -buildid=" -o dist/player/skudik .

player: build
	rm -f dist/player/README.md dist/player/SHA256SUMS

up:
	docker compose up --build -d

down:
	docker compose down

reset:
	docker compose down -v
	docker compose up --build -d

logs:
	docker compose logs -f app
