package server

import (
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"time"
)

type streamState int

const (
	streamClosed streamState = iota
	streamOpen
	streamReady
)

type cameraCommand struct {
	Cmd        string      `json:"Cmd"`
	DeviceID   json.Number `json:"DeviceID"`
	TemplateID json.Number `json:"TemplateID"`
	PointID    string      `json:"PointID"`
	IsStream   bool        `json:"isStream"`
	RecordID   string      `json:"RecordID"`
}

func (s *Server) webSocket(w http.ResponseWriter, r *http.Request) {
	if _, ok := s.sessionFor(r); !ok {
		jsonError(w, http.StatusUnauthorized, "control session is missing")
		return
	}
	sock, err := upgradeSocket(w, r)
	if err != nil {
		return
	}
	defer sock.conn.Close()

	_ = sock.writeJSON(map[string]any{
		"uid":     fmt.Sprintf("media-%d", time.Now().UnixNano()),
		"from":    mediaServer,
		"message": map[string]any{"status": "connected", "protocol": 3},
	})
	for {
		payload, opcode, err := sock.readFrame()
		if err != nil {
			return
		}
		switch opcode {
		case closeFrame:
			return
		case pingFrame:
			_ = sock.writeFrame(pongFrame, payload)
		case textFrame:
			s.handleMessage(sock, payload)
		}
	}
}

func (s *Server) handleMessage(sock *socket, payload []byte) {
	var subscription struct {
		Subscribe string `json:"subscribe"`
	}
	_ = json.Unmarshal(payload, &subscription)
	if subscription.Subscribe == mediaServer {
		sock.subscribed = true
		_ = sock.writeJSON(map[string]any{"from": mediaServer, "subscribe": "success"})
		return
	}

	var envelope struct {
		To      string          `json:"to"`
		Message json.RawMessage `json:"message"`
	}
	if err := json.Unmarshal(payload, &envelope); err != nil || envelope.To != mediaServer {
		_ = sock.writeProblem("routing envelope rejected")
		return
	}
	var cmd cameraCommand
	if err := json.Unmarshal(envelope.Message, &cmd); err != nil {
		_ = sock.writeProblem("media command is malformed")
		return
	}
	id, err := cmd.DeviceID.Int64()
	if err != nil {
		_ = sock.writeProblem("device identifier is invalid")
		return
	}
	if err := sock.checkCommand(cmd.Cmd, id); err != nil {
		_ = sock.writeProblem(err.Error())
		return
	}
	if err := s.runCommand(sock, cmd, id); err != nil {
		_ = sock.writeProblem("operation rejected: " + err.Error())
		return
	}
	sock.updateStream(cmd.Cmd, id)
}

func (sock *socket) checkCommand(command string, id int64) error {
	if !sock.subscribed {
		return errors.New("media bus subscription is required")
	}
	switch command {
	case "camera_ack", "camera_live_close":
		if sock.streams[id] == streamClosed {
			return errors.New("camera live stream has not been initialized")
		}
	case "camera_photo":
		if sock.streams[id] != streamReady {
			return errors.New("camera frame has not been acknowledged")
		}
	}
	return nil
}

func (s *Server) runCommand(sock *socket, cmd cameraCommand, id int64) error {
	switch cmd.Cmd {
	case "camera_live_init":
		size, err := s.openCamera(id)
		if err != nil {
			return err
		}
		s.frameMu.RLock()
		image := append([]byte(nil), s.frames[id]...)
		s.frameMu.RUnlock()
		return sock.writeEvent("camera_image", map[string]any{
			"DeviceID": id, "PointID": cmd.PointID, "bytes": size,
			"image": base64.StdEncoding.EncodeToString(image),
		})
	case "camera_ack":
		return sock.writeEvent("camera_ready", map[string]any{"DeviceID": id})
	case "camera_photo":
		name, err := s.saveSnapshot(id, cmd.RecordID)
		if err != nil {
			return err
		}
		return sock.writeEvent("camera_photo_saved", map[string]any{"DeviceID": id, "file": name})
	case "camera_live_close":
		s.closeCamera(id)
		return sock.writeEvent("camera_closed", map[string]any{"DeviceID": id})
	default:
		return errors.New("media opcode is unknown")
	}
}

func (sock *socket) updateStream(command string, id int64) {
	switch command {
	case "camera_live_init":
		sock.streams[id] = streamOpen
	case "camera_ack":
		sock.streams[id] = streamReady
	case "camera_live_close":
		delete(sock.streams, id)
	}
}
