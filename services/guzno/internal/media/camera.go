package media

import (
	"bytes"
	"errors"
	"fmt"
	"io"
	"net/http"
	"time"
)

func FetchFrame(address string) ([]byte, error) {
	client := &http.Client{Timeout: 8 * time.Second}
	req, err := http.NewRequest(http.MethodGet, address, nil)
	if err != nil {
		return nil, err
	}
	req.SetBasicAuth("admin", "admin")
	req.Header.Set("User-Agent", "Skudik-MediaProbe/3")
	resp, err := client.Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		return nil, fmt.Errorf("upstream returned %s", resp.Status)
	}
	return readFirstJPEG(resp.Body, 2<<20)
}

func readFirstJPEG(reader io.Reader, limit int) ([]byte, error) {
	buf := make([]byte, 0, 64*1024)
	chunk := make([]byte, 4096)
	for len(buf) < limit {
		n, err := reader.Read(chunk)
		buf = append(buf, chunk[:n]...)
		if frame := firstImage(buf); frame != nil {
			return frame, nil
		}
		if errors.Is(err, io.EOF) {
			break
		}
		if err != nil {
			return nil, err
		}
	}
	return nil, errors.New("image markers were not observed")
}

func firstImage(data []byte) []byte {
	if frame := firstJPEG(data); frame != nil {
		return frame
	}
	return firstPNG(data)
}

func firstJPEG(data []byte) []byte {
	start := bytes.Index(data, []byte{0xff, 0xd8})
	if start < 0 {
		return nil
	}
	data = data[start:]
	end := bytes.Index(data, []byte{0xff, 0xd9})
	if end < 0 {
		return nil
	}
	return bytes.Clone(data[:end+2])
}

func firstPNG(data []byte) []byte {
	signature := []byte{0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a}
	start := bytes.Index(data, signature)
	if start < 0 {
		return nil
	}
	end := bytes.Index(data[start:], []byte("IEND"))
	if end < 0 || start+end+8 > len(data) {
		return nil
	}
	return bytes.Clone(data[start : start+end+8])
}
