package server

import "testing"

func TestCameraStream(t *testing.T) {
	sock := socket{streams: make(map[int64]streamState)}
	if sock.checkCommand("camera_live_init", 1) == nil {
		t.Fatal("camera opened without a subscription")
	}
	sock.subscribed = true
	for _, step := range []struct {
		command string
		id      int64
		allowed bool
	}{
		{"camera_ack", 1, false},
		{"camera_live_init", 1, true},
		{"camera_photo", 1, false},
		{"camera_ack", 1, true},
		{"camera_photo", 1, true},
		{"camera_photo", 2, false},
		{"camera_live_init", 1, true},
		{"camera_photo", 1, false},
		{"camera_live_close", 1, true},
		{"camera_ack", 1, false},
	} {
		err := sock.checkCommand(step.command, step.id)
		if (err == nil) != step.allowed {
			t.Fatalf("%s on camera %d: allowed=%v, got error %v", step.command, step.id, step.allowed, err)
		}
		if err == nil {
			sock.updateStream(step.command, step.id)
		}
	}
}
