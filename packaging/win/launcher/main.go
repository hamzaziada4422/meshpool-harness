// Meshpool.exe: starts the meshpool app (bundled Python, no console) and exits.
package main

import (
	"os"
	"os/exec"
	"path/filepath"
	"syscall"
	"unsafe"

	"meshpool/launcher/datafolder"
)

func msg(text string) {
	u := syscall.NewLazyDLL("user32.dll").NewProc("MessageBoxW")
	t, _ := syscall.UTF16PtrFromString(text)
	c, _ := syscall.UTF16PtrFromString("meshpool")
	u.Call(0, uintptr(unsafe.Pointer(t)), uintptr(unsafe.Pointer(c)), 0x10)
}

func main() {
	exe, err := os.Executable()
	if err != nil {
		msg("meshpool could not find its own folder.")
		return
	}
	dir := filepath.Dir(exe)
	py := filepath.Join(dir, "runtime", "pythonw.exe")
	if _, err := os.Stat(py); err != nil {
		msg("meshpool is missing files (" + py + "). Please reinstall meshpool.")
		return
	}
	appdata := os.Getenv("APPDATA")
	if appdata == "" {
		appdata = filepath.Join(os.Getenv("USERPROFILE"), "AppData", "Roaming")
	}
	// "meshpool" on a new install, the "Meshpool" an older install made otherwise (never renamed: see datafolder)
	home := datafolder.KeptOrNew(appdata, "meshpool", "Meshpool")
	os.MkdirAll(filepath.Join(home, "runs"), 0o755)
	logf, _ := os.OpenFile(filepath.Join(home, "runs", "app.log"), os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0o644)

	cmd := exec.Command(py, "-m", "meshpool_harness", "app")
	cmd.Dir = dir
	env := os.Environ()
	env = append(env,
		"MESHPOOL_HOME="+home,
		"PYTHONPATH="+filepath.Join(dir, "app"),
		"PYTHONUTF8=1", "PYTHONIOENCODING=utf-8", "PYTHONNOUSERSITE=1",
		"PYTHONDONTWRITEBYTECODE=1",
		"MESHPOOL_CLI="+filepath.Join(dir, "bin", "meshpool.cmd"), // its own folder on PATH, so `meshpool` never finds Meshpool.exe
		"PATH="+filepath.Join(dir, "runtime")+";"+filepath.Join(dir, "runtime", "Scripts")+";"+os.Getenv("PATH"),
	)
	cmd.Env = env
	if logf != nil {
		cmd.Stdout, cmd.Stderr = logf, logf
	}
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000 | 0x00000200}
	if err := cmd.Start(); err != nil {
		msg("meshpool could not start: " + err.Error())
		return
	}
}
