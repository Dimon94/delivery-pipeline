package main

import (
	"runtime"

	"github.com/egoist/mygo"
)

const (
	surfaceModeGlass = "glass"
	surfaceModeSolid = "solid"
)

// SurfaceState describes whether native window vibrancy is active and whether
// OS accessibility preferences require opaque/high-contrast surfaces.
type SurfaceState struct {
	Vibrancy           bool   `json:"vibrancy"`
	ReduceTransparency bool   `json:"reduce_transparency"`
	HighContrast       bool   `json:"high_contrast"`
	ReduceMotion       bool   `json:"reduce_motion"`
	Surface            string `json:"surface"`
}

func windowOptions() mygo.WindowOptions {
	return mygo.WindowOptions{
		Title:       "Pipeline",
		Width:       1100,
		Height:      850,
		MinWidth:    480,
		MinHeight:   620,
		URL:         "/",
		Transparent: true,
		Vibrancy:    mygo.VibrancyGlass,
	}
}

func defaultVibrancyActive() bool {
	return runtime.GOOS == "darwin" || runtime.GOOS == "windows"
}

func resolveSurfaceState(vibrancy bool, prefs mygo.ThemePreferences) SurfaceState {
	mode := surfaceModeSolid
	if vibrancy && !prefs.ReduceTransparency && !prefs.HighContrast {
		mode = surfaceModeGlass
	}
	return SurfaceState{
		Vibrancy:           vibrancy,
		ReduceTransparency: prefs.ReduceTransparency,
		HighContrast:       prefs.HighContrast,
		ReduceMotion:       prefs.ReduceMotion,
		Surface:            mode,
	}
}
