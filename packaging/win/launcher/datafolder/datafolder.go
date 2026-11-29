// Package datafolder picks the data folder's name, the same way the app does (config.kept_or_new in
// app/meshpool_harness/config.py).
package datafolder

import (
	"os"
	"path/filepath"
)

// KeptOrNew returns parent\newName for a new install, and parent\oldName when an older install already made a folder
// spelled oldName there. The folder is never renamed: chats and settings hold absolute paths under it. Only the exact
// spelling counts: Windows ignores case, so a Stat of newName would also find oldName.
func KeptOrNew(parent, newName, oldName string) string {
	if entries, err := os.ReadDir(parent); err == nil {
		for _, e := range entries {
			if e.Name() == oldName {
				return filepath.Join(parent, oldName)
			}
		}
	}
	return filepath.Join(parent, newName)
}
