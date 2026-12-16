package reconcile

import (
	"context"
	"slices"
	"sort"

	"github.com/BogdanPozhidaev/payout-rehearsal/engine/internal/domain"
)

func Compare(ctx context.Context, input domain.Input, baseline, candidate domain.Snapshot) (domain.Result, error) {
	result := domain.Result{Baseline: baseline, Candidate: candidate, Status: domain.NoFindings}
	complete := true
	settlementSource := false
	beginning := input.Switch
	for _, event := range input.Events {
		if event.Observed.Before(beginning) {
			beginning = event.Observed
		}
	}
	for _, source := range input.Coverage {
		covered := source.Complete && !source.From.After(beginning) && !source.Through.Before(input.Report)
		if source.Settlement && covered {
			settlementSource = true
		}
		if !covered {
			complete = false
			result.Findings = append(result.Findings, domain.Finding{
				Code: domain.InsufficientEvidence, Side: domain.Comparison, Rule: "incomplete-source-window", Source: source.Source,
			})
		}
	}
	if !settlementSource {
		complete = false
		result.Findings = append(result.Findings, domain.Finding{
			Code: domain.InsufficientEvidence, Side: domain.Comparison, Rule: "independent-settlement-coverage-required",
		})
	}

	sides := []struct {
		side     domain.Side
		snapshot domain.Snapshot
	}{
		{domain.Baseline, baseline}, {domain.Candidate, candidate},
	}
	for _, side := range sides {
		inspected, err := compareOutcomes(ctx, input.Expected, side.snapshot, side.side, complete)
		if err != nil {
			return domain.Result{}, err
		}
		result.Findings = append(result.Findings, inspected...)
	}

	keys := make([]domain.BalanceKey, 0, len(input.Opening))
	for key := range input.Opening {
		keys = append(keys, key)
	}
	sort.Slice(keys, func(i, j int) bool {
		if keys[i].Merchant != keys[j].Merchant {
			return keys[i].Merchant < keys[j].Merchant
		}
		return keys[i].Currency < keys[j].Currency
	})
	for _, key := range keys {
		if err := ctx.Err(); err != nil {
			return domain.Result{}, err
		}
		delta, err := domain.Subtract(candidate.Balances[key], baseline.Balances[key])
		if err != nil {
			return domain.Result{}, err
		}
		if delta != 0 {
			var ids []string
			for _, side := range sides {
				payable := "merchant-payable/" + string(key.Merchant) + "/" + string(key.Currency)
				for _, posting := range side.snapshot.Postings {
					if posting.Debit == payable || posting.Credit == payable {
						ids = append(ids, posting.Evidence...)
					}
				}
			}
			result.Findings = append(result.Findings, domain.Finding{
				Code: domain.BalanceMismatch, Side: domain.Comparison, Rule: "closing-balance-difference",
				Merchant: key.Merchant, Delta: &domain.Money{Minor: delta, Currency: key.Currency}, Evidence: unique(ids),
			})
		}
	}
	for _, finding := range result.Findings {
		switch finding.Code {
		case domain.DuplicateSettlement, domain.PayoutMismatch:
			result.Status = domain.Discrepancy
		case domain.InsufficientEvidence, domain.ConflictingEvent, domain.OverduePayout, domain.BalanceMismatch:
			if result.Status == domain.NoFindings {
				result.Status = domain.Incomplete
			}
		}
	}
	return result, nil
}

func compareOutcomes(ctx context.Context, expected map[domain.IntentID]domain.Outcome, snapshot domain.Snapshot, side domain.Side, complete bool) ([]domain.Finding, error) {
	findings := make([]domain.Finding, 0, len(snapshot.Findings))
	for _, finding := range snapshot.Findings {
		finding.Side = side
		findings = append(findings, finding)
	}
	intents := make(map[domain.IntentID]struct{}, len(expected)+len(snapshot.Outcomes))
	for id := range expected {
		intents[id] = struct{}{}
	}
	for id := range snapshot.Outcomes {
		intents[id] = struct{}{}
	}
	ids := make([]domain.IntentID, 0, len(intents))
	for id := range intents {
		ids = append(ids, id)
	}
	slices.Sort(ids)
	for _, id := range ids {
		if err := ctx.Err(); err != nil {
			return nil, err
		}
		actual, present := snapshot.Outcomes[id]
		target, required := expected[id]
		finding := domain.Finding{Side: side, Intent: id, Evidence: unique(actual.Evidence)}
		switch {
		case !present || !required:
			finding.Code, finding.Rule = domain.InsufficientEvidence, "missing-intent-or-expectation"
		case actual.Net.Currency != target.Net.Currency:
			finding.Code, finding.Rule = domain.ConflictingEvent, "expectation-currency-mismatch"
		case actual.SettledCount > target.SettledCount:
			finding.Code, finding.Rule = domain.DuplicateSettlement, "more-confirmed-transfers-than-expected"
		case actual.Net == target.Net && actual.State == target.State && actual.SettledCount == target.SettledCount:
			continue
		case !complete || actual.State == domain.Pending || actual.State == domain.Indeterminate:
			finding.Code, finding.Rule = domain.InsufficientEvidence, "outcome-not-confirmed"
		default:
			finding.Code, finding.Rule = domain.PayoutMismatch, "confirmed-outcome-differs"
		}
		if finding.Code == domain.DuplicateSettlement || finding.Code == domain.PayoutMismatch {
			delta, err := domain.Subtract(actual.Net.Minor, target.Net.Minor)
			if err != nil {
				return nil, err
			}
			finding.Delta = &domain.Money{Minor: delta, Currency: actual.Net.Currency}
			prefix := "baseline/"
			if side == domain.Candidate {
				prefix = "candidate/"
			}
			finding.Effect = prefix + string(id)
		}
		findings = append(findings, finding)
	}
	return findings, nil
}

func unique(ids []string) []string {
	sorted := slices.Clone(ids)
	slices.Sort(sorted)
	return slices.Compact(sorted)
}
