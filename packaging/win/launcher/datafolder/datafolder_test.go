package datafolder

import (
	"os"
	"path/filepath"
	"testing"
)

func TestKeptOrNew(t *testing.T) {
	parent := t.TempDir()
	if got := KeptOrNew(parent, "meshpool", "Meshpool"); got != filepath.Join(parent, "meshpool") {
		t.Fatalf("new install: %s", got)
	}
	if err := os.Mkdir(filepath.Join(parent, "Meshpool"), 0o755); err != nil {
		t.Fatal(err)
	}
	if got := KeptOrNew(parent, "meshpool", "Meshpool"); got != filepath.Join(parent, "Meshpool") {
		t.Fatalf("older install: %s", got)
	}
	if got := KeptOrNew(filepath.Join(parent, "missing"), "meshpool", "Meshpool"); got != filepath.Join(parent, "missing", "meshpool") {
		t.Fatalf("no parent: %s", got)
	}
}
