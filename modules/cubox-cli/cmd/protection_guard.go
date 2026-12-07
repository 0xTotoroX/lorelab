// [INPUT]: Mutation arguments, live card membership and account protection.
// [OUTPUT]: Preflight whole requests before writes, including indirect changes.
// [POS]: Cobra write boundary. Read-only commands never need this guard.
// [PROTOCOL]: Update this contract and cmd/AGENTS.md together.
package cmd

import (
	"fmt"
	"os"
	"strings"

	"github.com/OLCUBO/cubox-cli/internal/client"
	"github.com/OLCUBO/cubox-cli/internal/config"
	"github.com/spf13/cobra"
)

func init() {
	for _, cmd := range []*cobra.Command{
		updateCmd, archiveCmd, unarchiveCmd, deleteCmd, cardMoveCmd, cardTagCmd, cardStarCmd, cardReadCmd,
		folderMoveCmd, folderRenameCmd, folderDeleteCmd, folderArchiveCmd, folderNewCmd,
		tagUpdateCmd, tagDeleteCmd, tagMergeCmd, tagMoveCmd,
	} {
		cmd.PreRunE = guardMutation
		addOverride(cmd)
	}
	addOverride(saveCmd)
}

func addOverride(cmd *cobra.Command) {
	cmd.Flags().Bool("allow-protected", false, "explicit manual override for this invocation only")
}

func writeProtection(cmd *cobra.Command, c *client.Client, server string) (*protection, error) {
	if override, _ := cmd.Flags().GetBool("allow-protected"); override {
		return nil, nil
	}
	base, err := protectionDir()
	if err != nil {
		return nil, err
	}
	if _, err := os.Stat(base); os.IsNotExist(err) {
		return nil, nil
	} else if err != nil {
		return nil, err
	}
	folders, err := c.ListFolders()
	if err != nil {
		return nil, err
	}
	p, err := readProtection(base, server, folders)
	if err != nil || len(p.roots) == 0 {
		return nil, err
	}
	if err := p.resolve(); err != nil {
		return nil, err
	}
	for root := range p.roots {
		if _, ok := p.folders[root]; !ok {
			return nil, fmt.Errorf("protected folder %s unresolved; check folder protected", root)
		}
	}
	return p, nil
}

func guardMutation(cmd *cobra.Command, args []string) error {
	if dry, _ := cmd.Flags().GetBool("dry-run"); dry {
		return nil
	}
	cfg, err := config.Load()
	if err != nil {
		return err
	}
	c := client.New(cfg.BaseURL(), cfg.Token)
	p, err := writeProtection(cmd, c, cfg.Server)
	if err != nil || p == nil {
		return err
	}
	switch cmd {
	case updateCmd:
		if cmd.Flags().Changed("folder") {
			if err := p.checkPath(updateFolder); err != nil {
				return err
			}
		}
		return p.checkCards(c, []string{updateID})
	case archiveCmd:
		return p.checkCards(c, archiveIDs)
	case unarchiveCmd:
		if err := p.checkPath(unarchiveFolder); err != nil {
			return err
		}
		return p.checkCards(c, unarchiveIDs)
	case deleteCmd:
		return p.checkCards(c, deleteIDs)
	case cardMoveCmd:
		if err := p.checkFolder(moveTarget, false); err != nil {
			return err
		}
		return p.checkCards(c, batchIDs)
	case cardTagCmd, cardStarCmd, cardReadCmd:
		return p.checkCards(c, batchIDs)
	case folderNewCmd:
		if newParent != "" && !strings.Contains(newName, "/") {
			return p.checkFolder(newParent, false)
		}
		return p.checkPath(newName)
	case folderMoveCmd:
		if movePar != "" {
			if err := p.checkFolder(movePar, false); err != nil {
				return err
			}
		}
		return p.checkFolder(moveID, true)
	case folderRenameCmd:
		return p.checkFolder(renameID, true)
	case folderDeleteCmd, folderArchiveCmd:
		ids, err := cmd.Flags().GetStringSlice("id")
		if err != nil {
			return err
		}
		for _, id := range ids {
			if err := p.checkFolder(id, true); err != nil {
				return err
			}
		}
		return nil
	case tagDeleteCmd:
		return p.checkTags(c, tagDeleteIDs)
	case tagMergeCmd:
		return p.checkTags(c, tagMergeSourceIDs)
	case tagUpdateCmd:
		return p.checkTags(c, []string{tagUpdateID})
	case tagMoveCmd:
		return p.checkTags(c, []string{tagMoveID})
	}
	return fmt.Errorf("no protection check for %s", cmd.CommandPath())
}

func (p *protection) checkFolder(id string, subtree bool) error {
	if _, ok := p.folders[id]; !ok {
		return fmt.Errorf("cannot verify folder %q", id)
	}
	if p.covered[id] || (subtree && p.ancestors[id]) {
		return fmt.Errorf("operation affects protected folder or descendants: %s", id)
	}
	return nil
}

func (p *protection) checkPath(path string) error {
	parts := strings.Split(path, "/")
	for i := range parts {
		parts[i] = strings.TrimSpace(parts[i])
	}
	path = strings.Join(parts, "/")
	for id := range p.covered {
		f := p.folders[id]
		if (path == "" && f.Uncategorized) || path == f.NestedName || strings.HasPrefix(path, f.NestedName+"/") {
			return fmt.Errorf("destination is inside protected folder %s", id)
		}
	}
	return nil
}

func (p *protection) checkCard(id string, f *client.Folder) error {
	if f == nil {
		return fmt.Errorf("cannot verify folder for card %s", id)
	}
	if err := p.checkFolder(f.ID, false); err != nil {
		return fmt.Errorf("card %s: %w", id, err)
	}
	return nil
}

func (p *protection) checkCards(c *client.Client, ids []string) error {
	for _, raw := range ids {
		id := strings.TrimSpace(raw)
		if id == "" {
			return fmt.Errorf("empty card ID")
		}
		card, err := c.GetCardDetail(id)
		if err != nil {
			return err
		}
		if card.ID != id {
			return fmt.Errorf("cannot verify card %s", id)
		}
		if err := p.checkCard(id, card.Folder); err != nil {
			return err
		}
	}
	return nil
}

// Renaming, merging or deleting a tag can also affect cards carrying child tags.
func (p *protection) checkTags(c *client.Client, ids []string) error {
	tags, err := c.ListTags()
	if err != nil {
		return err
	}
	affected := map[string]bool{}
	for _, id := range ids {
		affected[id] = true
	}
	for _, tag := range tags {
		if !affected[tag.ID] {
			continue
		}
		for _, child := range tags {
			if strings.HasPrefix(child.NestedName, tag.NestedName+"/") {
				affected[child.ID] = true
			}
		}
	}
	for id := range affected {
		if err := p.checkMatches(c, client.CardFilterRequest{TagFilters: []string{id}}); err != nil {
			return err
		}
	}
	return nil
}

// A save may reuse an existing URL. Check every match, including archived cards.
func (p *protection) checkMatches(c *client.Client, req client.CardFilterRequest) error {
	req.Limit = 50
	for _, archived := range []bool{false, true} {
		req.Archived = &archived
		req.LastCardID = ""
		if req.UrlFilter != "" {
			req.Page = 1
		}
		seen := map[string]bool{}
		for {
			cards, err := c.FilterCards(&req)
			if err != nil {
				return err
			}
			for _, card := range cards {
				if card.ID == "" || seen[card.ID] {
					return fmt.Errorf("card filter returned missing or repeated ID")
				}
				seen[card.ID] = true
				if err := p.checkCard(card.ID, card.Folder); err != nil {
					return err
				}
			}
			if len(cards) < req.Limit {
				break
			}
			if req.UrlFilter != "" {
				req.Page++
			} else {
				req.LastCardID = cards[len(cards)-1].ID
			}
		}
	}
	return nil
}
