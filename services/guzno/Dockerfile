FROM golang:1.24-alpine AS builder

ARG TARGETOS=linux
ARG TARGETARCH=amd64

WORKDIR /src
COPY go.mod go.sum ./
RUN go mod download
COPY main.go ./
COPY internal ./internal
RUN CGO_ENABLED=0 GOOS=${TARGETOS} GOARCH=${TARGETARCH} \
    go build -trimpath -buildvcs=false \
    -ldflags="-s -w -buildid=" -o /out/skudik .

FROM alpine:3.21

RUN apk add --no-cache ca-certificates

COPY --from=builder /out/skudik /usr/local/bin/skudik
COPY front /usr/share/skudik/front

EXPOSE 8081
ENTRYPOINT ["/usr/local/bin/skudik"]
