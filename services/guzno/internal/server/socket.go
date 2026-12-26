package server

import (
	"bufio"
	"crypto/sha1"
	"encoding/base64"
	"encoding/binary"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"strings"
)

const (
	textFrame   = 0x1
	closeFrame  = 0x8
	pingFrame   = 0x9
	pongFrame   = 0xA
	mediaServer = "ws_sysserver"
)

type socket struct {
	conn       net.Conn
	reader     *bufio.Reader
	subscribed bool
	streams    map[int64]streamState
}

const websocketMagic = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

func upgradeSocket(w http.ResponseWriter, r *http.Request) (*socket, error) {
	if !strings.EqualFold(r.Header.Get("Upgrade"), "websocket") ||
		!strings.Contains(strings.ToLower(r.Header.Get("Connection")), "upgrade") {
		jsonError(w, http.StatusBadRequest, "websocket upgrade required")
		return nil, errors.New("not a websocket upgrade")
	}
	key := r.Header.Get("Sec-WebSocket-Key")
	if key == "" || r.Header.Get("Sec-WebSocket-Version") != "13" {
		jsonError(w, http.StatusBadRequest, "unsupported websocket handshake")
		return nil, errors.New("bad websocket handshake")
	}
	hijacker, ok := w.(http.Hijacker)
	if !ok {
		jsonError(w, http.StatusInternalServerError, "connection upgrade unavailable")
		return nil, errors.New("hijacking unsupported")
	}
	conn, rw, err := hijacker.Hijack()
	if err != nil {
		return nil, err
	}
	digest := sha1.Sum([]byte(key + websocketMagic))
	accept := base64.StdEncoding.EncodeToString(digest[:])
	_, err = fmt.Fprintf(rw, "HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: %s\r\n\r\n", accept)
	if err == nil {
		err = rw.Flush()
	}
	if err != nil {
		conn.Close()
		return nil, err
	}
	return &socket{conn: conn, reader: rw.Reader, streams: make(map[int64]streamState)}, nil
}

func (sock *socket) readFrame() ([]byte, byte, error) {
	header := make([]byte, 2)
	if _, err := io.ReadFull(sock.reader, header); err != nil {
		return nil, 0, err
	}
	if header[0]&0x80 == 0 {
		return nil, 0, errors.New("fragmented websocket messages are unsupported")
	}
	opcode := header[0] & 0x0f
	masked := header[1]&0x80 != 0
	if !masked {
		return nil, 0, errors.New("client websocket frame is not masked")
	}
	length := uint64(header[1] & 0x7f)
	if length == 126 {
		var raw uint16
		if err := binary.Read(sock.reader, binary.BigEndian, &raw); err != nil {
			return nil, 0, err
		}
		length = uint64(raw)
	} else if length == 127 {
		if err := binary.Read(sock.reader, binary.BigEndian, &length); err != nil {
			return nil, 0, err
		}
	}
	if length > 2<<20 {
		return nil, 0, errors.New("websocket message exceeds limit")
	}
	mask := make([]byte, 4)
	if _, err := io.ReadFull(sock.reader, mask); err != nil {
		return nil, 0, err
	}
	payload := make([]byte, int(length))
	if _, err := io.ReadFull(sock.reader, payload); err != nil {
		return nil, 0, err
	}
	for i := range payload {
		payload[i] ^= mask[i%4]
	}
	return payload, opcode, nil
}

func (sock *socket) writeFrame(opcode byte, payload []byte) error {
	header := []byte{0x80 | opcode}
	switch {
	case len(payload) < 126:
		header = append(header, byte(len(payload)))
	case len(payload) <= 65535:
		header = append(header, 126)
		header = binary.BigEndian.AppendUint16(header, uint16(len(payload)))
	default:
		header = append(header, 127)
		header = binary.BigEndian.AppendUint64(header, uint64(len(payload)))
	}
	if _, err := sock.conn.Write(header); err != nil {
		return err
	}
	_, err := sock.conn.Write(payload)
	return err
}

func (sock *socket) writeJSON(value any) error {
	payload, err := json.Marshal(value)
	if err != nil {
		return err
	}
	return sock.writeFrame(textFrame, payload)
}

func (sock *socket) writeEvent(status string, fields map[string]any) error {
	message := map[string]any{"status": status}
	for key, value := range fields {
		message[key] = value
	}
	return sock.writeJSON(map[string]any{"from": mediaServer, "message": message})
}

func (sock *socket) writeProblem(message string) error {
	return sock.writeEvent("camera_message", map[string]any{"message": message})
}
