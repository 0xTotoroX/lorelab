// [INPUT]: 合成的 folder/list 与书签导入进度 HTTP 响应。
// [OUTPUT]: 文件夹去重、冲突拒绝及导入任务身份检查。
// [POS]: 文件夹读取契约测试，不访问真实账号。
// [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md。
package client

import (
	"encoding/json"
	"net/http"
	"reflect"
	"strings"
	"testing"
)

func TestListFoldersDeduplicatesIdenticalRows(t *testing.T) {
	parentA, parentB := "parent", "parent"
	first := Folder{ID: "inbox", Name: "Uncategorized", NestedName: "Uncategorized", Uncategorized: true}
	child := Folder{ID: "child", Name: "Notes", ParentID: &parentA}
	duplicateChild := child
	duplicateChild.ParentID = &parentB
	input := []Folder{first, child, first, duplicateChild}
	c := batchClient(func(r *http.Request) (*http.Response, error) {
		if r.Method != http.MethodGet || r.URL.Path != "/c/api/cli/folder/list" {
			t.Fatal("unexpected folder request")
		}
		data, _ := json.Marshal(input)
		body, _ := json.Marshal(APIResponse{Code: 200, Data: data})
		return batchResponse(200, string(body))
	})
	got, err := c.ListFolders()
	if err != nil || !reflect.DeepEqual(got, []Folder{first, child}) {
		t.Fatalf("deduplication changed first occurrence or order: got=%v err=%v", got, err)
	}
}

func TestImportProgressUsesSubmittedTask(t *testing.T) {
	const id = "id+with&query=part"
	c := batchClient(func(r *http.Request) (*http.Response, error) {
		if r.Method != http.MethodGet || r.URL.Path != "/c/api/importTask/progress" ||
			r.URL.Query().Get("taskId") != id || len(r.URL.Query()) != 1 {
			t.Fatalf("wrong progress URL: %s", r.URL)
		}
		return batchResponse(200, `{"code":200,"data":{"over":true}}`)
	})
	if data, err := c.WebImportProgress(id); err != nil || string(data) != `{"over":true}` {
		t.Fatalf("progress: %s, %v", data, err)
	}
}

func TestListFoldersRejectsConflictingDuplicates(t *testing.T) {
	parent := "protected-parent"
	for _, changed := range []Folder{
		{ID: "same", Name: "GitHub"},
		{ID: "same", Name: "Notes", ParentID: &parent},
		{ID: "same", Name: "Notes", Uncategorized: true},
	} {
		c := batchClient(func(_ *http.Request) (*http.Response, error) {
			data, _ := json.Marshal([]Folder{{ID: "same", Name: "Notes"}, changed})
			body, _ := json.Marshal(APIResponse{Code: 200, Data: data})
			return batchResponse(200, string(body))
		})
		got, err := c.ListFolders()
		if got != nil || err == nil || !strings.Contains(err.Error(), "conflicting entries") {
			t.Fatalf("conflicting folder accepted: got=%v err=%v", got, err)
		}
	}
}
