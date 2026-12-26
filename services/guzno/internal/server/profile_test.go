package server

import (
	"bytes"
	"mime/multipart"
	"net/http"
	"net/http/httptest"
	"testing"

	"ctf.local/skudik/internal/model"
)

func TestAvatarUpload(t *testing.T) {
	server := Server{avatarDir: t.TempDir()}
	session := Session{User: model.User{ID: 1}}

	upload := func(size int, want int) {
		t.Helper()
		var body bytes.Buffer
		form := multipart.NewWriter(&body)
		file, err := form.CreateFormFile("image", "avatar.png")
		if err != nil {
			t.Fatal(err)
		}
		data := make([]byte, size)
		copy(data, "\x89PNG\r\n\x1a\n")
		if _, err := file.Write(data); err != nil {
			t.Fatal(err)
		}
		if err := form.Close(); err != nil {
			t.Fatal(err)
		}

		req := httptest.NewRequest(http.MethodPost, "/api/session/avatar", &body)
		req.Header.Set("Content-Type", form.FormDataContentType())
		response := httptest.NewRecorder()
		server.avatar(response, req, session)
		if response.Code != want {
			t.Fatalf("upload %d bytes: got %d, want %d", size, response.Code, want)
		}
	}

	const limit = 2 << 20
	upload(limit, http.StatusOK)
	upload(limit+1, http.StatusBadRequest)
	upload(0, http.StatusBadRequest)

	req := httptest.NewRequest(http.MethodGet, "/api/session/avatar", nil)
	response := httptest.NewRecorder()
	server.avatar(response, req, session)
	if response.Code != http.StatusOK || response.Body.Len() != limit || response.Header().Get("Content-Type") != "image/png" {
		t.Fatal("failed uploads must leave the previous avatar intact")
	}
}
