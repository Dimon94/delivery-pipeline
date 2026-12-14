package main

import (
	"github.com/egoist/mygo"
	"log"
)

func main() {
	mygo.Bind(installedHost())
	mygo.App.WhenReady(func() {
		mygo.NewWindow(windowOptions())
	})
	if err := mygo.App.Run(); err != nil {
		log.Fatal(err)
	}
}
