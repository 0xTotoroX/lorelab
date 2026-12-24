package cmd

import (
	"encoding/json"
	"fmt"
	"strings"

	"github.com/OLCUBO/cubox-cli/internal/client"
	"github.com/OLCUBO/cubox-cli/internal/config"
	"github.com/spf13/cobra"
)

var (
	saveFolder    string
	saveTags      []string
	saveTitle     string
	saveDesc      string
	saveJSON      string
	saveSkipExist bool
	saveVerify    bool
)

// saveBatchSize is the server-side batch cap: the /c/api/cli/cards/save
// endpoint silently truncates larger batches (verified live). Keep every
// request at or below this.
const saveBatchSize = 20

var saveCmd = &cobra.Command{
	Use:   "save [urls...]",
	Short: "Save web pages as bookmarks",
	Long: `Save one or more web pages to your Cubox collection.

Three input modes:

1. URL arguments (simple — just URLs):
   cubox-cli save https://example.com https://another.com

2. Single card with metadata:
   cubox-cli save https://example.com --title "Example" --desc "A description"

3. Batch via JSON (full control):
   cubox-cli save --json '[{"url":"https://a.com","title":"A"},{"url":"https://b.com"}]'

All modes support --folder and --tag flags. Folders and tags are
specified by name (including nested paths like "parent/child"),
not by ID.

Examples:
  cubox-cli save https://example.com
  cubox-cli save https://a.com https://b.com --folder "Reading List"
  cubox-cli save https://example.com --title "My Page" --desc "Interesting read"
  cubox-cli save --json '[{"url":"https://a.com","title":"Title A"}]' --tag tech,AI/LLM`,
	RunE: runSave,
}

func init() {
	saveCmd.Flags().StringVar(&saveFolder, "folder", "", "target folder name (e.g. \"Reading List\" or \"parent/child\")")
	saveCmd.Flags().StringSliceVar(&saveTags, "tag", nil, "tag names (comma-separated, supports nested like \"parent/child\")")
	saveCmd.Flags().StringVar(&saveTitle, "title", "", "title for the saved page (single URL mode)")
	saveCmd.Flags().StringVar(&saveDesc, "desc", "", "description for the saved page (single URL mode)")
	saveCmd.Flags().StringVar(&saveJSON, "json", "", `batch card entries as JSON array: [{"url":"...","title":"...","description":"..."}]`)
	saveCmd.Flags().BoolVar(&saveSkipExist, "skip-existing", false, "skip URLs already saved outside protected folders")
	saveCmd.Flags().BoolVar(&saveVerify, "verify", false, "after saving, audit every URL to confirm it actually landed (slower)")

	rootCmd.AddCommand(saveCmd)
}

func runSave(cmd *cobra.Command, args []string) error {
	cards, err := buildSaveCards(args)
	if err != nil {
		return err
	}

	cfg, err := config.Load()
	if err != nil {
		return err
	}
	c := client.New(cfg.BaseURL(), cfg.Token)

	protection, err := writeProtection(cmd, c, cfg.Server)
	if err != nil {
		return err
	}
	nested := strings.Contains(saveFolder, "/")
	if protection != nil {
		if err := protection.checkPath(saveFolder); err != nil {
			return err
		}
		if nested {
			// The API stages saves to nested destinations in Uncategorized.
			if err := protection.checkPath(""); err != nil {
				return err
			}
		}
	}

	if saveSkipExist {
		var skipped int
		cards, skipped, err = filterExisting(c, protection, cards)
		if err != nil {
			return err
		}
		fmt.Printf("Skipping %d already-saved card(s); %d to save.\n", skipped, len(cards))
		if len(cards) == 0 {
			fmt.Println("Nothing to save.")
			return nil
		}
	}

	// Track cards already present so readback and nested moves only use new IDs.
	var before map[string]map[string]client.Card
	expected := make(map[string]int)
	if nested || saveVerify {
		before = make(map[string]map[string]client.Card)
		for _, card := range cards {
			expected[card.URL]++
			if _, ok := before[card.URL]; ok {
				continue
			}
			matches, err := savedURLMatches(c, card.URL)
			if err != nil {
				return fmt.Errorf("check existing bookmarks for %q: %w", card.URL, err)
			}
			before[card.URL] = matches
		}
	}

	req := &client.SaveCardsRequest{
		Cards:          cards,
		TagNestedNames: saveTags,
	}

	// Nested --folder support: the server treats "a/b" as a flat folder name
	// containing a slash. Resolve the path level by level (creating missing
	// folders), save without a folder, then move the saved cards into the
	// deepest folder. For large batches prefer `cubox-cli import bookmarks`.
	nestedTarget := ""
	if nested {
		web, err := webClient(cfg)
		if err != nil {
			return err
		}
		nestedTarget, err = ensureFolderPath(web, saveFolder)
		if err != nil {
			return err
		}
	} else {
		req.FolderNestedName = saveFolder
	}

	// Batched save: the server truncates >20-entry batches silently.
	saved := 0
	for i := 0; i < len(cards); i += saveBatchSize {
		end := i + saveBatchSize
		if end > len(cards) {
			end = len(cards)
		}
		req.Cards = cards[i:end]
		if _, err := c.SaveCards(req); err != nil {
			return fmt.Errorf("batch %d-%d failed: %w — stopping; %d/%d card(s) saved before failure", i+1, end, err, saved, len(cards))
		}
		saved += end - i
		if len(cards) > saveBatchSize {
			fmt.Printf("  batch done: %d/%d saved\n", saved, len(cards))
		}
	}

	if nestedTarget == "" && !saveVerify {
		fmt.Printf("Saved %d card(s) successfully.\n", len(cards))
		return nil
	}

	var web *client.Client
	if nestedTarget != "" {
		web, err = webClient(cfg)
		if err != nil {
			return err
		}
	}
	resolved, missing := 0, 0
	for _, card := range cards {
		old, ok := before[card.URL]
		if !ok {
			continue
		}
		delete(before, card.URL)
		ids, err := newBookmarkIDs(c, protection, card.URL, old, expected[card.URL])
		if err == nil && web != nil {
			_, err = web.WebCardsMove(ids, nestedTarget)
		}
		if err != nil {
			missing += expected[card.URL]
			fmt.Printf("  WARNING unresolved: %s (%v)\n", card.URL, err)
			continue
		}
		resolved += len(ids)
	}
	if web != nil {
		fmt.Printf("Saved %d card(s); moved %d into %q.\n", saved, resolved, saveFolder)
	} else {
		fmt.Printf("Saved %d card(s); verified %d.\n", saved, resolved)
	}
	if missing > 0 {
		fmt.Printf("WARNING: %d card(s) could not be resolved or moved. Check Cubox before retrying to avoid duplicates.\n", missing)
	}
	return nil
}

func buildSaveCards(args []string) ([]client.SaveCardEntry, error) {
	hasJSON := saveJSON != ""
	hasArgs := len(args) > 0
	hasMeta := saveTitle != "" || saveDesc != ""

	if hasJSON && hasArgs {
		return nil, fmt.Errorf("cannot use both --json and URL arguments")
	}
	if hasJSON && hasMeta {
		return nil, fmt.Errorf("cannot use --title/--desc with --json")
	}
	if !hasJSON && !hasArgs {
		return nil, fmt.Errorf("provide URLs as arguments, or use --json for batch input")
	}

	if hasJSON {
		var cards []client.SaveCardEntry
		if err := json.Unmarshal([]byte(saveJSON), &cards); err != nil {
			return nil, fmt.Errorf("invalid --json: %w", err)
		}
		for i, c := range cards {
			if c.URL == "" {
				return nil, fmt.Errorf("--json entry %d: url is required", i)
			}
		}
		return cards, nil
	}

	if hasMeta && len(args) > 1 {
		return nil, fmt.Errorf("--title/--desc apply to a single URL; pass one URL or use --json for batch")
	}

	cards := make([]client.SaveCardEntry, 0, len(args))
	for _, u := range args {
		cards = append(cards, client.SaveCardEntry{
			URL:         u,
			Title:       saveTitle,
			Description: saveDesc,
		})
	}
	return cards, nil
}

// filterExisting removes entries whose URL is already saved. It pages through
// the whole library once (cursor pagination) and builds a URL set locally —
// the server has no batch URL lookup and no dedup of its own.
func filterExisting(c *client.Client, protection *protection, cards []client.SaveCardEntry) ([]client.SaveCardEntry, int, error) {
	seen := map[string]bool{}
	last := ""
	for {
		found, err := c.FilterCards(&client.CardFilterRequest{Limit: 50, LastCardID: last})
		if err != nil {
			return nil, 0, fmt.Errorf("listing library for --skip-existing: %w", err)
		}
		if len(found) == 0 {
			break
		}
		for _, fc := range found {
			last = fc.ID
			if protection != nil && fc.Folder != nil && protection.covered[fc.Folder.ID] {
				continue
			}
			seen[fc.URL] = true
		}
		if len(found) < 50 {
			break
		}
	}
	kept := make([]client.SaveCardEntry, 0, len(cards))
	skipped := 0
	for _, card := range cards {
		if seen[card.URL] {
			skipped++
			continue
		}
		kept = append(kept, card)
	}
	return kept, skipped, nil
}

func savedURLMatches(c *client.Client, url string) (map[string]client.Card, error) {
	const limit = 50
	matches := make(map[string]client.Card)
	for page := 1; ; page++ {
		cards, err := c.FilterCards(&client.CardFilterRequest{UrlFilter: url, Limit: limit, Page: page})
		if err != nil {
			return nil, err
		}
		for _, card := range cards {
			if card.URL != url {
				continue
			}
			if _, seen := matches[card.ID]; card.ID == "" || seen {
				return nil, fmt.Errorf("URL lookup returned a missing or repeated card ID")
			}
			matches[card.ID] = card
		}
		if len(cards) < limit {
			return matches, nil
		}
	}
}

func newBookmarkIDs(c *client.Client, protection *protection, url string, before map[string]client.Card, expected int) ([]string, error) {
	matches, err := savedURLMatches(c, url)
	if err != nil {
		return nil, err
	}
	ids := make([]string, 0, expected)
	for id, match := range matches {
		if _, old := before[id]; old {
			continue
		}
		if protection != nil {
			if err := protection.checkCard(id, match.Folder); err != nil {
				return nil, err
			}
		}
		ids = append(ids, id)
	}
	if len(ids) != expected {
		return nil, fmt.Errorf("found %d new bookmarks, expected %d", len(ids), expected)
	}
	return ids, nil
}
