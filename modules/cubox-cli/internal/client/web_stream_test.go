package client

import (
	"net/http"
	"strings"
	"testing"
)

func TestWebStreamsRejectErrorResponses(t *testing.T) {
	for _, operation := range []string{"insight", "ask"} {
		t.Run(operation, func(t *testing.T) {
			c := batchClient(func(r *http.Request) (*http.Response, error) {
				return batchResponse(http.StatusTooManyRequests, "data: private error text\n")
			})
			fail := func(string) { t.Fatal("error response delivered as a stream") }
			var err error
			if operation == "ask" {
				err = c.WebAIAsk("question", "", "", fail)
			} else {
				err = c.WebInsightGenerateStream("card", fail)
			}
			if err == nil || !strings.Contains(err.Error(), "429") || strings.Contains(err.Error(), "private") {
				t.Fatalf("expected a status-only error, got %v", err)
			}
		})
	}
}
