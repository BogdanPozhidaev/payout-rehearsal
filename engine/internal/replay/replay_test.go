package replay

import (
	"context"
	"testing"
	"time"

	"github.com/BogdanPozhidaev/payout-rehearsal/engine/internal/domain"
)

func TestUnsequencedTieIsInconclusive(t *testing.T) {
	now := time.Unix(100, 0).UTC()
	amount := domain.Money{Minor: 1200, Currency: "RUB"}
	route := domain.Route{Provider: "old", Account: "acct"}
	events := []domain.Event{
		{ID: "req", Source: "a", Observed: now, Body: domain.Requested{Intent: "p", Merchant: "m", Amount: amount}},
		{ID: "attempt", Source: "b", Observed: now, Body: domain.Dispatched{Intent: "p", Attempt: "one", Route: route}},
	}
	result, err := Run(context.Background(), domain.Input{
		Switch: now, Report: now, Events: events, Opening: map[domain.BalanceKey]int64{{Merchant: "m", Currency: "RUB"}: 1200},
	}, domain.Plan{})
	if err != nil || len(result.Postings) != 0 || len(result.Findings) != 2 {
		t.Fatalf("unordered events must remain unresolved: %#v %v", result, err)
	}
	if result.Findings[0].Rule != "ambiguous-observation-order" {
		t.Fatalf("unexpected finding: %#v", result.Findings[0])
	}
}

func TestCancellationBeforeReplay(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	_, err := Run(ctx, domain.Input{Events: []domain.Event{{}}}, domain.Plan{})
	if err != context.Canceled {
		t.Fatalf("canceled replay: %v", err)
	}
}
