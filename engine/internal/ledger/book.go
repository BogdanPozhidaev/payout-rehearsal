package ledger

import (
	"fmt"
	"maps"
	"time"

	"github.com/BogdanPozhidaev/payout-rehearsal/engine/internal/domain"
)

type Book struct {
	balances map[domain.BalanceKey]int64
	postings []domain.Posting
}

func New(opening map[domain.BalanceKey]int64) *Book {
	return &Book{balances: maps.Clone(opening)}
}

func (b *Book) Apply(id string, at time.Time, intent domain.IntentID, merchant domain.MerchantID, amount domain.Money, reversal bool, evidence []string) error {
	key := domain.BalanceKey{Merchant: merchant, Currency: amount.Currency}
	current, exists := b.balances[key]
	if !exists {
		return fmt.Errorf("opening balance missing for payout currency")
	}
	payable := "merchant-payable/" + string(merchant) + "/" + string(amount.Currency)
	clearing := "clearing-cash/" + string(amount.Currency)
	debit, credit := payable, clearing
	var next int64
	var err error
	if reversal {
		next, err = domain.Add(current, amount.Minor)
		debit, credit = clearing, payable
	} else {
		next, err = domain.Subtract(current, amount.Minor)
	}
	if err != nil {
		return err
	}
	b.balances[key] = next
	b.postings = append(b.postings, domain.Posting{
		ID: id, Effective: at, Intent: intent, Debit: debit, Credit: credit, Amount: amount, Evidence: evidence,
	})
	return nil
}

func (b *Book) Snapshot() (map[domain.BalanceKey]int64, []domain.Posting) {
	return b.balances, b.postings
}
