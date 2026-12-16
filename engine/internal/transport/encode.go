package transport

import (
	"slices"
	"sort"

	"github.com/BogdanPozhidaev/payout-rehearsal/engine/internal/domain"
	pb "github.com/BogdanPozhidaev/payout-rehearsal/engine/internal/gen/rehearsal/v1"
	"google.golang.org/protobuf/types/known/timestamppb"
)

func toMoney(amount domain.Money) *pb.Money {
	return &pb.Money{MinorUnits: &amount.Minor, Currency: string(amount.Currency)}
}

func toIntent(id domain.IntentID) *pb.PayoutIntentId {
	if id == "" {
		return nil
	}
	return &pb.PayoutIntentId{Value: string(id)}
}

func encode(result domain.Result) *pb.RunResult {
	output := &pb.RunResult{Status: pb.RunStatus(result.Status), Baseline: encodeSnapshot(result.Baseline), Candidate: encodeSnapshot(result.Candidate)}
	for _, f := range result.Findings {
		item := &pb.Finding{Code: pb.FindingCode(f.Code), Side: pb.FindingSide(f.Side), RuleId: f.Rule, EvidenceIds: f.Evidence, FinancialEffectId: f.Effect}
		if f.Delta != nil {
			item.AmountDelta = toMoney(*f.Delta)
		}
		switch {
		case f.Intent != "":
			item.Subject = &pb.Finding_PayoutIntentId{PayoutIntentId: toIntent(f.Intent)}
		case f.Merchant != "":
			item.Subject = &pb.Finding_MerchantId{MerchantId: string(f.Merchant)}
		case f.Source != "":
			item.Subject = &pb.Finding_SourceId{SourceId: f.Source}
		}
		output.Findings = append(output.Findings, item)
	}
	return output
}

func encodeSnapshot(snapshot domain.Snapshot) *pb.ReplayResult {
	result := &pb.ReplayResult{}
	keys := make([]domain.BalanceKey, 0, len(snapshot.Balances))
	for key := range snapshot.Balances {
		keys = append(keys, key)
	}
	sort.Slice(keys, func(i, j int) bool {
		if keys[i].Merchant != keys[j].Merchant {
			return keys[i].Merchant < keys[j].Merchant
		}
		return keys[i].Currency < keys[j].Currency
	})
	for _, key := range keys {
		amount := domain.Money{Minor: snapshot.Balances[key], Currency: key.Currency}
		result.ClosingBalances = append(result.ClosingBalances, &pb.Balance{MerchantId: string(key.Merchant), Amount: toMoney(amount)})
	}
	ids := make([]domain.IntentID, 0, len(snapshot.Outcomes))
	for id := range snapshot.Outcomes {
		ids = append(ids, id)
	}
	slices.Sort(ids)
	for _, id := range ids {
		outcome := snapshot.Outcomes[id]
		result.Outcomes = append(result.Outcomes, &pb.PayoutOutcome{PayoutIntentId: toIntent(id), State: pb.PayoutState(outcome.State),
			NetPaid: toMoney(outcome.Net), SettledTransferCount: &outcome.SettledCount})
	}
	for _, posting := range snapshot.Postings {
		result.Postings = append(result.Postings, &pb.Posting{PostingId: posting.ID, PayoutIntentId: toIntent(posting.Intent),
			EffectiveAt: timestamppb.New(posting.Effective), DebitAccountId: posting.Debit, CreditAccountId: posting.Credit,
			Amount: toMoney(posting.Amount), EvidenceIds: posting.Evidence})
	}
	for _, decision := range snapshot.Decisions {
		result.Decisions = append(result.Decisions, &pb.Decision{RuleId: decision.Rule, PayoutIntentId: toIntent(decision.Intent),
			ObservedAt: timestamppb.New(decision.Observed), Code: pb.DecisionCode(decision.Code), EvidenceIds: decision.Evidence})
	}
	return result
}
