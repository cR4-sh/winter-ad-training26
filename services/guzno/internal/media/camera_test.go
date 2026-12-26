package media

import (
	"bytes"
	"io"
	"testing"
	"testing/iotest"
)

func TestReadFirstJPEG(t *testing.T) {
	frame := []byte{0xff, 0xd8, 1, 2, 3, 0xff, 0xd9}
	input := append([]byte("header"), frame...)
	input = append(input, frame...)
	for _, reader := range []io.Reader{bytes.NewReader(input), iotest.OneByteReader(bytes.NewReader(input))} {
		got, err := readFirstJPEG(reader, len(input))
		if err != nil || !bytes.Equal(got, frame) {
			t.Fatalf("got frame %x and error %v", got, err)
		}
	}
	if _, err := readFirstJPEG(bytes.NewReader(frame[:4]), 1024); err == nil {
		t.Fatal("incomplete frame was accepted")
	}
}

func TestReadFirstPNG(t *testing.T) {
	frame := append([]byte{0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a}, []byte("bodyIEND\x00\x00\x00\x00")...)
	input := append([]byte("header"), frame...)
	got, err := readFirstJPEG(bytes.NewReader(input), len(input))
	if err != nil || !bytes.Equal(got, frame) {
		t.Fatalf("got frame %x and error %v", got, err)
	}
	if _, err := readFirstJPEG(bytes.NewReader(frame[:12]), 1024); err == nil {
		t.Fatal("incomplete PNG was accepted")
	}
}
