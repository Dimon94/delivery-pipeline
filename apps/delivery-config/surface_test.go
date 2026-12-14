package main

import (
	"testing"

	"github.com/egoist/mygo"
)

func TestWindowOptionsEnablesVibrancyGlass(t *testing.T) {
	opts := windowOptions()
	if opts.Title != "Pipeline" {
		t.Fatalf("Title = %q, want %q", opts.Title, "Pipeline")
	}
	if opts.Width != 1100 || opts.Height != 850 || opts.MinWidth != 480 || opts.MinHeight != 620 {
		t.Fatalf("unexpected window dimensions: %+v", opts)
	}
	if opts.URL != "/" {
		t.Fatalf("URL = %q, want %q", opts.URL, "/")
	}
	if !opts.Transparent {
		t.Fatalf("Transparent = false, want true")
	}
	if opts.Vibrancy != mygo.VibrancyGlass {
		t.Fatalf("Vibrancy = %q, want %q", opts.Vibrancy, mygo.VibrancyGlass)
	}
}

func TestHostSurfaceStateFallbackMatrix(t *testing.T) {
	cases := []struct {
		name     string
		vibrancy bool
		prefs    mygo.ThemePreferences
		want     string
	}{
		{
			name:     "vibrancy_active_default_uses_glass",
			vibrancy: true,
			prefs:    mygo.ThemePreferences{},
			want:     surfaceModeGlass,
		},
		{
			name:     "reduce_transparency_falls_back_to_solid",
			vibrancy: true,
			prefs:    mygo.ThemePreferences{ReduceTransparency: true},
			want:     surfaceModeSolid,
		},
		{
			name:     "high_contrast_falls_back_to_solid",
			vibrancy: true,
			prefs:    mygo.ThemePreferences{HighContrast: true},
			want:     surfaceModeSolid,
		},
		{
			name:     "reduce_motion_only_keeps_glass",
			vibrancy: true,
			prefs:    mygo.ThemePreferences{ReduceMotion: true},
			want:     surfaceModeGlass,
		},
		{
			name:     "vibrancy_unavailable_uses_solid",
			vibrancy: false,
			prefs:    mygo.ThemePreferences{},
			want:     surfaceModeSolid,
		},
	}

	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			h := &Host{
				vibrancyActive: func() bool { return tc.vibrancy },
				surfacePrefs:   func() mygo.ThemePreferences { return tc.prefs },
			}
			got := h.SurfaceState()
			if got.Surface != tc.want {
				t.Fatalf("Surface = %q, want %q (full=%+v)", got.Surface, tc.want, got)
			}
			if got.Vibrancy != tc.vibrancy ||
				got.ReduceTransparency != tc.prefs.ReduceTransparency ||
				got.HighContrast != tc.prefs.HighContrast ||
				got.ReduceMotion != tc.prefs.ReduceMotion {
				t.Fatalf("SurfaceState fields mismatch: got %+v", got)
			}
		})
	}
}

func TestDefaultVibrancyActiveMatchesPlatform(t *testing.T) {
	got := defaultVibrancyActive()
	if got && (resolveSurfaceState(true, mygo.ThemePreferences{}).Surface != surfaceModeGlass) {
		t.Fatalf("expected glass surface when vibrancy is active")
	}
	if !got && (resolveSurfaceState(false, mygo.ThemePreferences{}).Surface != surfaceModeSolid) {
		t.Fatalf("expected solid surface when vibrancy is inactive")
	}
}
