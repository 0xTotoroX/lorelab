// [INPUT]: Current account's folder tree and local root ID markers.
// [OUTPUT]: folder protect, unprotect and protected, including inherited IDs.
// [POS]: CLI policy shared by card, folder, topic and tag writes.
// [PROTOCOL]: Update this contract and cmd/AGENTS.md together.
package cmd

import (
	"encoding/hex"
	"fmt"
	"os"
	"path/filepath"
	"sort"
	"strings"

	"github.com/OLCUBO/cubox-cli/internal/client"
	"github.com/OLCUBO/cubox-cli/internal/config"
	"github.com/spf13/cobra"
)

func init() {
	for _, action := range []struct{ name, help string }{
		{"protect", "Protect a folder and all descendants from automated changes"},
		{"unprotect", "Remove one explicit protection rule"},
		{"protected", "List protected roots and all currently covered folder IDs"},
	} {
		cmd := &cobra.Command{Use: action.name, Short: action.help, Args: cobra.NoArgs, RunE: runProtection}
		if action.name != "protected" {
			cmd.Flags().String("id", "", "folder ID (required)")
			_ = cmd.MarkFlagRequired("id")
		}
		folderCmd.AddCommand(cmd)
	}
}

type protection struct {
	dir       string
	folders   map[string]client.Folder
	roots     map[string]bool
	covered   map[string]bool
	ancestors map[string]bool
}

func protectionDir() (string, error) {
	base, err := config.Dir()
	if err != nil {
		return "", err
	}
	return filepath.Join(base, "protected-folders"), nil
}

// The system folder is account-specific and stays stable across token renewal.
// Each rule has its own marker, so concurrent additions cannot overwrite each other.
func readProtection(base, server string, folders []client.Folder) (*protection, error) {
	p := &protection{folders: map[string]client.Folder{}, roots: map[string]bool{}}
	account := ""
	for _, f := range folders {
		if f.ID == "" {
			return nil, fmt.Errorf("empty folder ID")
		}
		p.folders[f.ID] = f
		if f.Uncategorized {
			if account != "" {
				return nil, fmt.Errorf("ambiguous account folder")
			}
			account = f.ID
		}
	}
	if account == "" {
		return nil, fmt.Errorf("cannot identify account from folder list")
	}
	key := strings.ToLower(server) + "\x00" + account
	p.dir = filepath.Join(base, hex.EncodeToString([]byte(key)))
	entries, err := os.ReadDir(p.dir)
	if err != nil && !os.IsNotExist(err) {
		return nil, err
	}
	for _, entry := range entries {
		if entry.Name() == ".DS_Store" {
			continue
		}
		id, err := hex.DecodeString(entry.Name())
		if err != nil || len(id) == 0 || !entry.IsDir() {
			return nil, fmt.Errorf("invalid folder protection marker in %s", p.dir)
		}
		p.roots[string(id)] = true
	}
	return p, nil
}

func parentOf(f client.Folder) string {
	if f.ParentID == nil {
		return ""
	}
	return *f.ParentID
}

func (p *protection) resolve() error {
	p.covered = map[string]bool{}
	p.ancestors = map[string]bool{}
	for id := range p.folders {
		seen := map[string]bool{}
		for current := id; current != ""; current = parentOf(p.folders[current]) {
			if _, ok := p.folders[current]; !ok || seen[current] {
				return fmt.Errorf("unknown or cyclic folder ancestry for %s at %s", id, current)
			}
			seen[current] = true
			if p.roots[current] {
				p.covered[id] = true
			}
			if p.roots[id] && current != id {
				p.ancestors[current] = true
			}
		}
	}
	return nil
}

func (p *protection) change(id string, enable bool) error {
	if id == "" {
		return fmt.Errorf("folder ID is required")
	}
	path := filepath.Join(p.dir, hex.EncodeToString([]byte(id)))
	if enable {
		if _, ok := p.folders[id]; !ok {
			return fmt.Errorf("folder %s not found", id)
		}
		if err := os.MkdirAll(path, 0700); err != nil {
			return err
		}
		p.roots[id] = true
	} else {
		if !p.roots[id] {
			return fmt.Errorf("no explicit protection for %s; check inherited protection with folder protected", id)
		}
		if err := os.Remove(path); err != nil && !os.IsNotExist(err) {
			return err
		}
		delete(p.roots, id)
	}
	return nil
}

func runProtection(cmd *cobra.Command, args []string) error {
	cfg, err := config.Load()
	if err != nil {
		return err
	}
	base, err := protectionDir()
	if err != nil {
		return err
	}
	folders, err := client.New(cfg.BaseURL(), cfg.Token).ListFolders()
	if err != nil {
		return err
	}
	p, err := readProtection(base, cfg.Server, folders)
	if err != nil {
		return err
	}
	if cmd.Name() != "protected" {
		id, _ := cmd.Flags().GetString("id")
		if err := p.change(strings.TrimSpace(id), cmd.Name() == "protect"); err != nil {
			return err
		}
	}
	if err := p.resolve(); err != nil {
		return err
	}
	roots := []client.Folder{}
	ids := []string{}
	missing := []string{}
	for _, f := range folders {
		if p.roots[f.ID] {
			roots = append(roots, f)
		}
		if p.covered[f.ID] {
			ids = append(ids, f.ID)
		}
	}
	for id := range p.roots {
		if _, ok := p.folders[id]; !ok {
			missing = append(missing, id)
		}
	}
	sort.Strings(missing)
	if outputFormat == "text" {
		for _, f := range roots {
			fmt.Printf("%s  [%s]\n", f.NestedName, f.ID)
		}
		for _, id := range missing {
			fmt.Printf("unresolved [%s]\n", id)
		}
		fmt.Printf("%d protected folders including descendants\n", len(ids))
		return nil
	}
	printJSON(map[string]any{"roots": roots, "folder_ids": ids, "missing_ids": missing})
	return nil
}
