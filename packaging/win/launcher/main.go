// Meshpool.exe: starts the meshpool app (bundled Python, no console) and exits.
package main

import (
	"errors"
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
		msg("meshpool is missing some of its files. Security software sometimes removes them. Please reinstall meshpool; if it happens again, ask your IT team to allow meshpool.")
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
		msg(startFailure(err))
		return
	}
}

// startFailure says in plain words why the app did not start. 1260 and 4551 are Windows saying a program is
// blocked by a company rule (AppLocker, Windows Defender Application Control); 225 and 226 are antivirus. Nothing
// the user did wrong, and nothing meshpool can change from here, so the message names who can.
func startFailure(err error) string {
	var errno syscall.Errno
	if errors.As(err, &errno) {
		switch errno {
		case 1260, 4551, 225, 226:
			return "Windows or your company's security software stopped meshpool from starting. This is a rule on this computer, not a problem with your files. Please ask your IT team to allow meshpool, then open it again."
		}
	}
	return "meshpool could not start: " + err.Error()
}
