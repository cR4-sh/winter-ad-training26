package media

import (
	"image"
	"image/color"
	"image/draw"
	"image/jpeg"
	"net/http"
	"strconv"
	"strings"
	"time"
)

func SimulatedFrame(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodGet {
		http.Error(w, "frame acquisition only", http.StatusMethodNotAllowed)
		return
	}
	id, _ := strconv.Atoi(strings.TrimPrefix(r.URL.Path, "/simulator/frame/"))
	if id < 1 || id > 3 {
		http.NotFound(w, r)
		return
	}
	palette := []color.RGBA{{9, 69, 92, 255}, {8, 92, 88, 255}, {16, 52, 88, 255}}
	const width, height = 640, 360
	img := image.NewRGBA(image.Rect(0, 0, width, height))
	draw.Draw(img, img.Bounds(), &image.Uniform{C: palette[id-1]}, image.Point{}, draw.Src)
	stamp := int(time.Now().UnixNano() / int64(150*time.Millisecond))
	highlight := &image.Uniform{C: color.RGBA{68, 236, 190, 90}}
	for x := 0; x < width; x += 8 {
		y := (x*7 + stamp*9 + id*31) % height
		rect := image.Rect(x, y, min(x+18, width), min(y+3, height))
		draw.Draw(img, rect, highlight, image.Point{}, draw.Src)
	}
	w.Header().Set("Content-Type", "image/jpeg")
	w.Header().Set("Cache-Control", "no-store")
	_ = jpeg.Encode(w, img, &jpeg.Options{Quality: 68})
}
