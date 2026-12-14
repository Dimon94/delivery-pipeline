package main

import (
	"encoding/json"
	"fmt"
	"image"
	"image/color"
	"image/draw"
	"image/png"
	"math"
	"os"
	"path/filepath"
	"testing"
)

func saveTestPNG(t *testing.T, path string, img image.Image) {
	t.Helper()
	f, err := os.Create(path)
	if err != nil {
		t.Fatal(err)
	}
	encodeErr := png.Encode(f, img)
	closeErr := f.Close()
	if encodeErr != nil {
		t.Fatal(encodeErr)
	}
	if closeErr != nil {
		t.Fatal(closeErr)
	}
}

// drawSyntheticGlyphs draws thin L-shaped glyph strokes inside pr so
// textStrokePixels recognizes real glyph-like strokes (not solid rectangles).
func drawSyntheticGlyphs(img *image.RGBA, pr pixelRect, ink color.RGBA) {
	y0 := pr.Y + max(2, pr.H/4)
	glyphH := min(12, max(6, pr.H/2))
	for i := 0; i < 6; i++ {
		x0 := pr.X + 4 + i*10
		if x0+6 >= pr.X+pr.W {
			break
		}
		for dy := 0; dy < glyphH; dy++ {
			img.SetRGBA(x0, y0+dy, ink)
		}
		for dx := 0; dx < 5; dx++ {
			img.SetRGBA(x0+dx, y0+glyphH-1, ink)
		}
	}
}

func TestContrastRatioMath(t *testing.T) {
	black := color.NRGBA{R: 0, G: 0, B: 0, A: 255}
	white := color.NRGBA{R: 255, G: 255, B: 255, A: 255}
	if got := contrastRatio(black, white); math.Abs(got-21.0) > 0.01 {
		t.Fatalf("black/white contrast = %.3f, want 21.0", got)
	}
	if got := contrastRatio(white, white); math.Abs(got-1.0) > 0.01 {
		t.Fatalf("white/white contrast = %.3f, want 1.0", got)
	}
	// Verify dark glass ink (#EDEDF1) on dark card (#1B2026) exceeds WCAG AA 4.5:1.
	darkInk := color.NRGBA{R: 0xED, G: 0xED, B: 0xF1, A: 255}
	darkCard := color.NRGBA{R: 0x1B, G: 0x20, B: 0x26, A: 255}
	if got := contrastRatio(darkInk, darkCard); got < 10.0 {
		t.Fatalf("dark ink/card contrast = %.2f, want >= 10.0", got)
	}
	// Verify light glass ink (#1C1C21) on light card (#FFFFFF) exceeds WCAG AA 4.5:1.
	lightInk := color.NRGBA{R: 0x1C, G: 0x1C, B: 0x21, A: 255}
	lightCard := color.NRGBA{R: 0xFF, G: 0xFF, B: 0xFF, A: 255}
	if got := contrastRatio(lightInk, lightCard); got < 12.0 {
		t.Fatalf("light ink/card contrast = %.2f, want >= 12.0", got)
	}
}

func TestGlassEvidencePassOnHighContrastGlyphs(t *testing.T) {
	locator := defaultGlassSamplingLocator()
	outDir := t.TempDir()

	for _, view := range glassEvidenceViews {
		regions := regionsForView(locator, view)
		for _, bg := range glassEvidenceBackgrounds {
			for _, ap := range glassEvidenceAppearances {
				img := image.NewRGBA(image.Rect(0, 0, 1100, 850))
				fill := color.RGBA{R: 0xF4, G: 0xF4, B: 0xF6, A: 255}
				ink := color.RGBA{R: 0x1C, G: 0x1C, B: 0x21, A: 255}
				if ap == "dark" {
					fill = color.RGBA{R: 0x14, G: 0x19, B: 0x1F, A: 255}
					ink = color.RGBA{R: 0xED, G: 0xED, B: 0xF1, A: 255}
				}
				draw.Draw(img, img.Bounds(), image.NewUniform(fill), image.Point{}, draw.Src)
				for _, r := range regions {
					drawSyntheticGlyphs(img, resolvePixelRect(img.Bounds(), r.Rect), ink)
				}
				fileName := fmt.Sprintf("%s__%s__%s.png", view, bg, ap)
				saveTestPNG(t, filepath.Join(outDir, fileName), img)
			}
		}
	}

	manifest, err := evaluateGlassEvidenceDir(outDir)
	if err != nil {
		t.Fatalf("evaluateGlassEvidenceDir failed: %v", err)
	}
	if !manifest.Pass {
		t.Fatalf("manifest.Pass = false, want true")
	}
	wantEntries := len(glassEvidenceViews) * len(glassEvidenceBackgrounds) * len(glassEvidenceAppearances)
	if len(manifest.Entries) != wantEntries {
		t.Fatalf("manifest entries = %d, want %d", len(manifest.Entries), wantEntries)
	}
	raw, err := os.ReadFile(filepath.Join(outDir, "manifest.json"))
	if err != nil {
		t.Fatalf("read manifest.json: %v", err)
	}
	var decoded glassEvidenceManifest
	if err := json.Unmarshal(raw, &decoded); err != nil {
		t.Fatalf("unmarshal manifest.json: %v", err)
	}
	if !decoded.Pass || len(decoded.Entries) != wantEntries {
		t.Fatalf("decoded manifest unexpected: pass=%v entries=%d", decoded.Pass, len(decoded.Entries))
	}
}

func TestGlassEvidenceFailsClosedOnLowContrastAndRectangles(t *testing.T) {
	locator := defaultGlassSamplingLocator()
	outDir := t.TempDir()

	for _, view := range glassEvidenceViews {
		regions := regionsForView(locator, view)
		for _, bg := range glassEvidenceBackgrounds {
			for _, ap := range glassEvidenceAppearances {
				img := image.NewRGBA(image.Rect(0, 0, 1100, 850))
				draw.Draw(img, img.Bounds(), image.NewUniform(color.Gray{Y: 128}), image.Point{}, draw.Src)
				for _, r := range regions {
					pr := resolvePixelRect(img.Bounds(), r.Rect)
					// Solid rectangle should be rejected as non-text (INVALID).
					box := image.Rect(pr.X+4, pr.Y+4, pr.X+24, pr.Y+18)
					draw.Draw(img, box, image.Black, image.Point{}, draw.Src)
				}
				fileName := fmt.Sprintf("%s__%s__%s.png", view, bg, ap)
				saveTestPNG(t, filepath.Join(outDir, fileName), img)
			}
		}
	}

	manifest, err := evaluateGlassEvidenceDir(outDir)
	if err == nil {
		t.Fatalf("expected rectangle-only captures to fail closed, got pass=%v", manifest.Pass)
	}
	if manifest.Pass {
		t.Fatalf("manifest.Pass = true on non-text captures, want false")
	}
	for _, entry := range manifest.Entries {
		for _, s := range entry.Samples {
			if s.Status != "INVALID" {
				t.Fatalf("%s:%s status = %q, want INVALID", entry.File, s.Region, s.Status)
			}
		}
	}
}

func TestPipelineGlassContrastAnalyze(t *testing.T) {
	dir := os.Getenv("PIPELINE_GLASS_EVIDENCE_DIR")
	if dir == "" {
		t.Skip("PIPELINE_GLASS_EVIDENCE_DIR is not set")
	}
	manifest, err := evaluateGlassEvidenceDir(dir)
	if err != nil {
		t.Fatal(err)
	}
	if !manifest.Pass {
		t.Fatalf("manifest.Pass = false")
	}
}
