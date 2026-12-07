// [INPUT]: Temporary account markers and a synthetic Cubox API.
// [OUTPUT]: Regression coverage for recursive rules and write preflight.
// [POS]: CLI folder protection tests.
// [PROTOCOL]: Update this contract and cmd/AGENTS.md together.
package cmd

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/OLCUBO/cubox-cli/internal/client"
)

func TestProtectionFollowsIDAndNewDescendants(t *testing.T) {
	base := t.TempDir()
	parent, root, child := "parent", "root", "child"
	folders := []client.Folder{
		{ID: "inbox", Uncategorized: true, NestedName: "Uncategorized"},
		{ID: parent, NestedName: "A"},
		{ID: root, ParentID: &parent, NestedName: "A/B"},
		{ID: "other", ParentID: &parent, NestedName: "A/BB"},
	}
	load := func() *protection {
		t.Helper()
		p, err := readProtection(base, "example.org", folders)
		if err != nil {
			t.Fatal(err)
		}
		if err := p.resolve(); err != nil {
			t.Fatal(err)
		}
		return p
	}
	p := load()
	if p.change("missing", true) == nil {
		t.Fatal("unknown root accepted")
	}
	if err := p.change(root, true); err != nil {
		t.Fatal(err)
	}
	folders[2].NestedName = "A/renamed"
	folders = append(folders, client.Folder{ID: child, ParentID: &root, NestedName: "A/renamed/C"},
		client.Folder{ID: "leaf", ParentID: &child, NestedName: "A/renamed/C/D"})
	p = load()
	if len(p.covered) != 3 || p.checkFolder(parent, true) == nil || p.checkFolder("other", true) != nil ||
		p.checkPath(" A / renamed / new ") == nil || p.checkPath("A/renamed copy") != nil ||
		p.checkCard("x", nil) == nil || p.checkCard("x", &client.Folder{ID: "unknown"}) == nil {
		t.Fatalf("unexpected policy: %+v", p)
	}
	if err := p.change(child, true); err != nil {
		t.Fatal(err)
	}
	if err := p.change(root, false); err != nil {
		t.Fatal(err)
	}
	p = load()
	if len(p.covered) != 2 || !p.covered["leaf"] || p.covered[root] {
		t.Fatal("nested rule lost")
	}
	folders[0].ID = "other-account"
	if len(load().covered) != 0 {
		t.Fatal("rule leaked between accounts")
	}
	folders[0].ID = "inbox"
	if err := load().change(child, false); err != nil {
		t.Fatal(err)
	}
	if len(load().covered) != 0 {
		t.Fatal("rule survived removal")
	}
	folders[1].ParentID = &root
	if p, err := readProtection(base, "example.org", folders); err != nil || p.resolve() == nil {
		t.Fatal("cyclic hierarchy accepted")
	}
}

func TestProtectedMixedBatchAndIndirectTag(t *testing.T) {
	p := &protection{folders: map[string]client.Folder{"a": {ID: "a"}, "b": {ID: "b"}}, covered: map[string]bool{"b": true}}
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var data any
		switch r.URL.Path {
		case "/c/api/cli/card/detail":
			id := r.URL.Query().Get("id")
			data = client.CardDetail{ID: id, Folder: &client.Folder{ID: id}}
		case "/c/api/cli/tag/list":
			data = []client.Tag{{ID: "tag", NestedName: "top"}, {ID: "sub", NestedName: "top/sub"}}
		case "/c/api/cli/card/filter":
			var req client.CardFilterRequest
			if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
				t.Error(err)
			}
			data = []client.Card{}
			if *req.Archived && req.TagFilters[0] == "sub" {
				data = []client.Card{{ID: "x", Folder: &client.Folder{ID: "b"}}}
			}
		default:
			t.Errorf("unexpected write %s", r.URL.Path)
		}
		_ = json.NewEncoder(w).Encode(map[string]any{"code": 200, "data": data})
	}))
	defer server.Close()
	c := client.New(server.URL, "test")
	if err := p.checkCards(c, []string{"a", "b"}); err == nil || !strings.Contains(err.Error(), "card b:") {
		t.Fatalf("mixed cards: %v", err)
	}
	if err := p.checkTags(c, []string{"tag"}); err == nil || !strings.Contains(err.Error(), "card x:") {
		t.Fatalf("tag subtree: %v", err)
	}
	for _, path := range []string{"update", "archive", "unarchive", "delete", "card tag", "card move", "folder move", "folder delete", "folder archive", "folder rename", "tag merge", "tag delete"} {
		cmd, _, err := rootCmd.Find(strings.Fields(path))
		if err != nil || cmd.PreRunE == nil || cmd.Flags().Lookup("allow-protected") == nil {
			t.Errorf("unguarded %s", path)
		}
	}
	for _, path := range []string{"card list", "card detail", "card batch", "card rag"} {
		cmd, _, err := rootCmd.Find(strings.Fields(path))
		if err != nil || cmd.PreRunE != nil {
			t.Errorf("read guarded: %s", path)
		}
	}
	if err := updateCmd.Flags().Set("allow-protected", "true"); err != nil {
		t.Fatal(err)
	}
	defer updateCmd.Flags().Set("allow-protected", "false")
	if guard, err := writeProtection(updateCmd, c, "example.org"); err != nil || guard != nil {
		t.Fatal("manual override blocked", err)
	}
}
