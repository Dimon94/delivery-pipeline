package main

import (
	"encoding/json"
	"fmt"
	"image"
	"image/color"
	_ "image/png"
	"math"
	"os"
	"path/filepath"
	"sort"
)

type normalizedRect struct {
	X float64 `json:"x"`
	Y float64 `json:"y"`
	W float64 `json:"w"`
	H float64 `json:"h"`
}

type pixelRect struct {
	X int `json:"x"`
	Y int `json:"y"`
	W int `json:"w"`
	H int `json:"h"`
}

type glassSamplingRegionSpec struct {
	Name        string         `json:"name"`
	View        string         `json:"view"`
	Surface     string         `json:"surface"`
	MinContrast float64        `json:"minContrast"`
	Rect        normalizedRect `json:"rect"`
}

type glassSamplingLocator struct {
	Method          string                    `json:"method"`
	ReferenceSize   string                    `json:"referenceSize"`
	CaptureCommand  string                    `json:"captureCommand"`
	SamplingSummary string                    `json:"samplingSummary"`
	Regions         []glassSamplingRegionSpec `json:"regions"`
}

type glassRegionSample struct {
	Region        string    `json:"region"`
	View          string    `json:"view"`
	Surface       string    `json:"surface"`
	PixelRect     pixelRect `json:"pixelRect"`
	ForegroundHex string    `json:"foregroundHex,omitempty"`
	BackgroundHex string    `json:"backgroundHex,omitempty"`
	ContrastRatio float64   `json:"contrastRatio,omitempty"`
	MinContrast   float64   `json:"minContrast"`
	Status        string    `json:"status"`
	Pass          bool      `json:"pass"`
}

type glassEvidenceEntry struct {
	View       string              `json:"view"`
	Background string              `json:"background"`
	Appearance string              `json:"appearance"`
	File       string              `json:"file"`
	Width      int                 `json:"width"`
	Height     int                 `json:"height"`
	Samples    []glassRegionSample `json:"samples"`
	Pass       bool                `json:"pass"`
}

type glassEvidenceManifest struct {
	Locator glassSamplingLocator `json:"locator"`
	Pass    bool                 `json:"pass"`
	Entries []glassEvidenceEntry `json:"entries"`
}

var (
	glassEvidenceViews       = []string{"board", "settings"}
	glassEvidenceAppearances = []string{"light", "dark"}
	glassEvidenceBackgrounds = []string{
		"saturated_wallpaper",
		"photo_wallpaper",
		"white_document",
		"dark_terminal",
	}
)

func defaultGlassSamplingLocator() glassSamplingLocator {
	return glassSamplingLocator{
		Method:          "normalized_window_bounds_no_shadow",
		ReferenceSize:   "1100x850",
		CaptureCommand:  "screencapture -x -o -l <window_id> <file>",
		SamplingSummary: "在看板与设置页的文字区域取中位亮度背景，识别相邻细笔画像素簇，以第 95 百分位对比度校验 WCAG AA；未找到文字笔画时记为 INVALID。",
		Regions: []glassSamplingRegionSpec{
			{
				Name:        "board_app_bar_title",
				View:        "board",
				Surface:     "glass_chrome",
				MinContrast: 4.5,
				Rect:        normalizedRect{X: 0.012, Y: 0.012, W: 0.160, H: 0.036},
			},
			{
				Name:        "board_left_sidebar_text",
				View:        "board",
				Surface:     "glass_chrome",
				MinContrast: 4.5,
				Rect:        normalizedRect{X: 0.014, Y: 0.120, W: 0.200, H: 0.060},
			},
			{
				Name:        "board_graph_card_text",
				View:        "board",
				Surface:     "glass_card",
				MinContrast: 4.5,
				Rect:        normalizedRect{X: 0.260, Y: 0.140, W: 0.240, H: 0.080},
			},
			{
				Name:        "board_right_detail_text",
				View:        "board",
				Surface:     "glass_chrome",
				MinContrast: 4.5,
				Rect:        normalizedRect{X: 0.720, Y: 0.120, W: 0.240, H: 0.060},
			},
			{
				Name:        "settings_app_bar_title",
				View:        "settings",
				Surface:     "glass_chrome",
				MinContrast: 4.5,
				Rect:        normalizedRect{X: 0.018, Y: 0.014, W: 0.180, H: 0.036},
			},
			{
				Name:        "settings_card_text",
				View:        "settings",
				Surface:     "glass_card",
				MinContrast: 4.5,
				Rect:        normalizedRect{X: 0.060, Y: 0.220, W: 0.360, H: 0.070},
			},
		},
	}
}

func regionsForView(locator glassSamplingLocator, view string) []glassSamplingRegionSpec {
	var out []glassSamplingRegionSpec
	for _, region := range locator.Regions {
		if region.View == view {
			out = append(out, region)
		}
	}
	return out
}

func resolvePixelRect(bounds image.Rectangle, nr normalizedRect) pixelRect {
	w := bounds.Dx()
	h := bounds.Dy()
	x0 := bounds.Min.X + int(math.Floor(nr.X*float64(w)))
	y0 := bounds.Min.Y + int(math.Floor(nr.Y*float64(h)))
	x1 := bounds.Min.X + int(math.Ceil((nr.X+nr.W)*float64(w)))
	y1 := bounds.Min.Y + int(math.Ceil((nr.Y+nr.H)*float64(h)))
	if x0 < bounds.Min.X {
		x0 = bounds.Min.X
	}
	if y0 < bounds.Min.Y {
		y0 = bounds.Min.Y
	}
	if x1 > bounds.Max.X {
		x1 = bounds.Max.X
	}
	if y1 > bounds.Max.Y {
		y1 = bounds.Max.Y
	}
	if x1 <= x0 {
		x1 = x0 + 1
	}
	if y1 <= y0 {
		y1 = y0 + 1
	}
	return pixelRect{X: x0, Y: y0, W: x1 - x0, H: y1 - y0}
}

func nrgbaFromColor(c color.Color) color.NRGBA {
	return color.NRGBAModel.Convert(c).(color.NRGBA)
}

func formatColorHex(c color.NRGBA) string {
	return fmt.Sprintf("#%02X%02X%02X", c.R, c.G, c.B)
}

var srgbLuminanceLUT = func() [256]float64 {
	var lut [256]float64
	for i := 0; i < 256; i++ {
		c := float64(i) / 255.0
		if c <= 0.04045 {
			lut[i] = c / 12.92
		} else {
			lut[i] = math.Pow((c+0.055)/1.055, 2.4)
		}
	}
	return lut
}()

func srgbChannelLuminance(v uint8) float64 {
	return srgbLuminanceLUT[v]
}

func relativeLuminance(c color.NRGBA) float64 {
	return 0.2126*srgbChannelLuminance(c.R) +
		0.7152*srgbChannelLuminance(c.G) +
		0.0722*srgbChannelLuminance(c.B)
}

func compositeOver(fg, bg color.NRGBA) color.NRGBA {
	if fg.A == 255 {
		return fg
	}
	a := float64(fg.A) / 255.0
	inv := 1.0 - a
	return color.NRGBA{
		R: uint8(math.Round(float64(fg.R)*a + float64(bg.R)*inv)),
		G: uint8(math.Round(float64(fg.G)*a + float64(bg.G)*inv)),
		B: uint8(math.Round(float64(fg.B)*a + float64(bg.B)*inv)),
		A: 255,
	}
}

func contrastRatio(fg, bg color.NRGBA) float64 {
	if fg.A < 255 {
		fg = compositeOver(fg, bg)
	}
	l1 := relativeLuminance(fg)
	l2 := relativeLuminance(bg)
	if l1 < l2 {
		l1, l2 = l2, l1
	}
	return (l1 + 0.05) / (l2 + 0.05)
}

type contrastPixel struct {
	color color.NRGBA
	ratio float64
}

func sampleRegionContrast(img image.Image, spec glassSamplingRegionSpec) glassRegionSample {
	pr := resolvePixelRect(img.Bounds(), spec.Rect)
	sample := glassRegionSample{
		Region:      spec.Name,
		View:        spec.View,
		Surface:     spec.Surface,
		PixelRect:   pr,
		MinContrast: spec.MinContrast,
		Status:      "INVALID",
	}
	pixels := make([]contrastPixel, 0, pr.W*pr.H)
	for y := pr.Y; y < pr.Y+pr.H; y++ {
		for x := pr.X; x < pr.X+pr.W; x++ {
			c := nrgbaFromColor(img.At(x, y))
			pixels = append(pixels, contrastPixel{color: c, ratio: relativeLuminance(c)})
		}
	}
	if len(pixels) == 0 {
		return sample
	}
	byLuminance := append([]contrastPixel(nil), pixels...)
	sort.Slice(byLuminance, func(i, j int) bool { return byLuminance[i].ratio < byLuminance[j].ratio })
	bg := byLuminance[len(byLuminance)/2].color
	for i := range pixels {
		pixels[i].ratio = contrastRatio(pixels[i].color, bg)
	}

	strokes := textStrokePixels(pixels, pr.W, pr.H, float64(img.Bounds().Dy())/850.0)
	if len(strokes) == 0 {
		return sample
	}
	sort.Slice(strokes, func(i, j int) bool { return strokes[i].ratio < strokes[j].ratio })
	fg := strokes[int(float64(len(strokes)-1)*0.95)]
	sample.ForegroundHex = formatColorHex(fg.color)
	sample.BackgroundHex = formatColorHex(bg)
	sample.ContrastRatio = math.Round(fg.ratio*100) / 100
	sample.Pass = fg.ratio >= spec.MinContrast
	sample.Status = "FAIL"
	if sample.Pass {
		sample.Status = "PASS"
	}
	return sample
}

func textStrokePixels(pixels []contrastPixel, width, height int, scale float64) []contrastPixel {
	const minStrokeContrast = 1.2
	if scale < 0.5 {
		scale = 0.5
	}
	minHeight := max(2, int(math.Ceil(4*scale)))
	maxExtent := int(math.Ceil(24 * scale))
	visited := make([]bool, len(pixels))
	var strokes []contrastPixel
	glyphs := 0
	var queue []int
	for start, pixel := range pixels {
		if visited[start] || pixel.ratio < minStrokeContrast {
			continue
		}
		queue = append(queue[:0], start)
		visited[start] = true
		left, right := start%width, start%width
		top, bottom := start/width, start/width
		for next := 0; next < len(queue); next++ {
			x, y := queue[next]%width, queue[next]/width
			left, right = min(left, x), max(right, x)
			top, bottom = min(top, y), max(bottom, y)
			for ny := max(0, y-1); ny <= min(height-1, y+1); ny++ {
				for nx := max(0, x-1); nx <= min(width-1, x+1); nx++ {
					i := ny*width + nx
					if !visited[i] && pixels[i].ratio >= minStrokeContrast {
						visited[i] = true
						queue = append(queue, i)
					}
				}
			}
		}
		w, h := right-left+1, bottom-top+1
		if h < minHeight || h > maxExtent || w > maxExtent || (float64(w) > 2*scale && len(queue)*10 >= w*h*9) {
			continue
		}
		glyphs++
		for _, i := range queue {
			strokes = append(strokes, pixels[i])
		}
	}
	if glyphs < 3 {
		return nil
	}
	return strokes
}

func decodePNGFile(path string) (image.Image, error) {
	f, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	img, _, err := image.Decode(f)
	if err != nil {
		return nil, err
	}
	return img, nil
}

func evaluateGlassEvidenceDir(dir string) (glassEvidenceManifest, error) {
	locator := defaultGlassSamplingLocator()
	manifest := glassEvidenceManifest{
		Locator: locator,
		Pass:    true,
	}
	var failures []string
	for _, view := range glassEvidenceViews {
		regions := regionsForView(locator, view)
		for _, bg := range glassEvidenceBackgrounds {
			for _, ap := range glassEvidenceAppearances {
				fileName := fmt.Sprintf("%s__%s__%s.png", view, bg, ap)
				filePath := filepath.Join(dir, fileName)
				img, err := decodePNGFile(filePath)
				if err != nil {
					return manifest, fmt.Errorf("read %s: %w", fileName, err)
				}
				entry := glassEvidenceEntry{
					View:       view,
					Background: bg,
					Appearance: ap,
					File:       fileName,
					Width:      img.Bounds().Dx(),
					Height:     img.Bounds().Dy(),
					Pass:       true,
				}
				for _, region := range regions {
					sample := sampleRegionContrast(img, region)
					entry.Samples = append(entry.Samples, sample)
					if !sample.Pass {
						entry.Pass = false
						manifest.Pass = false
						failure := fmt.Sprintf("%s:%s=INVALID（未找到文字笔画）", fileName, region.Name)
						if sample.Status == "FAIL" {
							failure = fmt.Sprintf("%s:%s=%.2f<%.1f", fileName, region.Name, sample.ContrastRatio, region.MinContrast)
						}
						failures = append(failures, failure)
					}
				}
				manifest.Entries = append(manifest.Entries, entry)
			}
		}
	}

	raw, err := json.MarshalIndent(manifest, "", "  ")
	if err != nil {
		return manifest, err
	}
	if err := os.WriteFile(filepath.Join(dir, "manifest.json"), raw, 0o644); err != nil {
		return manifest, err
	}
	if len(failures) > 0 {
		return manifest, fmt.Errorf("glass contrast check failed: %v", failures)
	}
	return manifest, nil
}
