package transport

import (
	"fmt"
	"slices"
	"strings"
	"time"

	"github.com/BogdanPozhidaev/payout-rehearsal/engine/internal/domain"
	pb "github.com/BogdanPozhidaev/payout-rehearsal/engine/internal/gen/rehearsal/v1"
	"google.golang.org/protobuf/types/known/timestamppb"
)

func validID(value string) bool {
	return value != "" && len(value) <= 128 && strings.TrimSpace(value) == value
}

func timestamp(value *timestamppb.Timestamp) (time.Time, error) {
	if value == nil || value.CheckValid() != nil || value.GetNanos()%1000 != 0 {
		return time.Time{}, fmt.Errorf("timestamp must be present, valid and precise to microseconds")
	}
	return value.AsTime(), nil
}

func money(raw *pb.Money, positive bool) (domain.Money, error) {
	if raw == nil || raw.MinorUnits == nil || (positive && raw.GetMinorUnits() <= 0) {
		return domain.Money{}, fmt.Errorf("money amount is missing or invalid")
	}
	switch raw.GetCurrency() {
	case "RUB", "EUR", "USD":
		return domain.Money{Minor: raw.GetMinorUnits(), Currency: domain.Currency(raw.GetCurrency())}, nil
	default:
		return domain.Money{}, fmt.Errorf("unsupported currency")
	}
}

func route(provider, account string) (domain.Route, error) {
	if !validID(provider) || !validID(account) {
		return domain.Route{}, fmt.Errorf("invalid provider route")
	}
	return domain.Route{Provider: domain.ProviderID(provider), Account: account}, nil
}

func transfer(raw *pb.TransferRef) (domain.TransferRef, error) {
	if !validID(raw.GetTransferId()) {
		return domain.TransferRef{}, fmt.Errorf("invalid transfer id")
	}
	r, err := route(raw.GetProviderId(), raw.GetProviderAccountId())
	return domain.TransferRef{Route: r, ID: raw.GetTransferId()}, err
}

func dispatch(raw *pb.AttemptDispatched) (domain.Dispatched, error) {
	intent, attempt := raw.GetPayoutIntentId().GetValue(), raw.GetAttemptId().GetValue()
	if !validID(intent) || !validID(attempt) {
		return domain.Dispatched{}, fmt.Errorf("invalid intent or attempt id")
	}
	r, err := route(raw.GetProviderId(), raw.GetProviderAccountId())
	return domain.Dispatched{Intent: domain.IntentID(intent), Attempt: domain.AttemptID(attempt), Route: r}, err
}

func body(raw *pb.Event) (domain.EventBody, error) {
	switch value := raw.GetBody().(type) {
	case *pb.Event_PayoutRequested:
		req := value.PayoutRequested
		intent, merchant := req.GetPayoutIntentId().GetValue(), req.GetMerchantId()
		if !validID(intent) || !validID(merchant) {
			return nil, fmt.Errorf("invalid intent or merchant id")
		}
		amount, err := money(req.GetAmount(), true)
		return domain.Requested{Intent: domain.IntentID(intent), Merchant: domain.MerchantID(merchant), Amount: amount}, err
	case *pb.Event_AttemptDispatched:
		return dispatch(value.AttemptDispatched)
	case *pb.Event_RetryOpportunity:
		attempt, err := dispatch(value.RetryOpportunity)
		return domain.RetryOpportunity{Dispatch: attempt}, err
	case *pb.Event_ProviderObservation:
		obs := value.ProviderObservation
		if !validID(obs.GetAttemptId().GetValue()) {
			return nil, fmt.Errorf("invalid attempt id")
		}
		if obs.GetStatus() < pb.ProviderStatus_PROVIDER_STATUS_ACCEPTED || obs.GetStatus() > pb.ProviderStatus_PROVIDER_STATUS_UNMAPPED {
			return nil, fmt.Errorf("invalid provider status")
		}
		var ref domain.TransferRef
		var err error
		if obs.GetTransfer() != nil {
			ref, err = transfer(obs.GetTransfer())
		}
		return domain.ProviderObserved{Attempt: domain.AttemptID(obs.GetAttemptId().GetValue()), Transfer: ref, Status: domain.ProviderStatus(obs.GetStatus()), RawStatus: obs.GetRawStatus()}, err
	case *pb.Event_SettlementConfirmed:
		item := value.SettlementConfirmed
		ref, err := transfer(item.GetTransfer())
		if err != nil {
			return nil, err
		}
		if !validID(item.GetSettlementRef()) {
			return nil, fmt.Errorf("invalid settlement reference")
		}
		amount, err := money(item.GetAmount(), true)
		return domain.Settled{Transfer: ref, Reference: item.GetSettlementRef(), Amount: amount}, err
	case *pb.Event_ReturnConfirmed:
		item := value.ReturnConfirmed
		ref, err := transfer(item.GetTransfer())
		if err != nil {
			return nil, err
		}
		if !validID(item.GetSettlementRef()) || !validID(item.GetReturnRef()) {
			return nil, fmt.Errorf("invalid settlement or return reference")
		}
		amount, err := money(item.GetAmount(), true)
		return domain.Returned{Transfer: ref, Settlement: item.GetSettlementRef(), Reference: item.GetReturnRef(), Amount: amount}, err
	default:
		return nil, fmt.Errorf("event body is required")
	}
}

func plans(spec *pb.ReplaySpec) (domain.Plan, domain.Plan, error) {
	if sim := spec.GetSimulation(); sim != nil {
		baseline, candidate := domain.Policy(sim.GetBaselinePolicyVersion()), domain.Policy(sim.GetCandidatePolicyVersion())
		if (baseline != domain.Preserve && baseline != domain.RetryUnknown) || (candidate != domain.Preserve && candidate != domain.RetryUnknown) {
			return domain.Plan{}, domain.Plan{}, fmt.Errorf("unknown simulation policy")
		}
		return domain.Plan{Stream: string(baseline), Policy: baseline}, domain.Plan{Stream: string(candidate), Policy: candidate}, nil
	}
	if obs := spec.GetObserved(); obs != nil && validID(obs.GetBaselineStreamId()) && validID(obs.GetCandidateStreamId()) && obs.GetBaselineStreamId() != obs.GetCandidateStreamId() {
		return domain.Plan{Stream: obs.GetBaselineStreamId()}, domain.Plan{Stream: obs.GetCandidateStreamId()}, nil
	}
	return domain.Plan{}, domain.Plan{}, fmt.Errorf("valid replay mode is required")
}

func decode(request *pb.RunRequest) (domain.Input, error) {
	spec := request.GetSpec()
	switchAt, err := timestamp(spec.GetSwitchAt())
	if err != nil {
		return domain.Input{}, fmt.Errorf("invalid switch time")
	}
	reportAt, err := timestamp(spec.GetReportAt())
	if err != nil || reportAt.Before(switchAt) {
		return domain.Input{}, fmt.Errorf("invalid report time")
	}
	baseline, candidate, err := plans(spec)
	if err != nil {
		return domain.Input{}, err
	}
	grace := 24 * time.Hour
	if spec.PendingGraceSeconds != nil {
		grace = time.Duration(spec.GetPendingGraceSeconds()) * time.Second
	}
	input := domain.Input{Switch: switchAt, Report: reportAt, PendingGrace: grace, Baseline: baseline, Candidate: candidate,
		Opening: make(map[domain.BalanceKey]int64), Expected: make(map[domain.IntentID]domain.Outcome)}
	if !validID(request.GetManifest().GetDatasetId()) || len(request.GetEvents()) == 0 {
		return domain.Input{}, fmt.Errorf("dataset identifier and events are required")
	}

	sourceKinds := make(map[string]pb.SourceKind)
	for index, source := range request.GetManifest().GetSources() {
		id := source.GetSourceId()
		from, fromErr := timestamp(source.GetFromInclusive())
		through, throughErr := timestamp(source.GetThroughInclusive())
		kind, coverage := source.GetKind(), source.GetStatus()
		if !validID(id) || fromErr != nil || throughErr != nil || through.Before(from) ||
			kind < pb.SourceKind_SOURCE_KIND_APPLICATION || kind > pb.SourceKind_SOURCE_KIND_SETTLEMENT ||
			(coverage != pb.CoverageStatus_COVERAGE_STATUS_COMPLETE && coverage != pb.CoverageStatus_COVERAGE_STATUS_PARTIAL) {
			return domain.Input{}, fmt.Errorf("invalid manifest source at index %d", index)
		}
		if _, exists := sourceKinds[id]; exists {
			return domain.Input{}, fmt.Errorf("duplicate manifest source")
		}
		sourceKinds[id] = kind
		input.Coverage = append(input.Coverage, domain.Coverage{Source: id, From: from, Through: through,
			Complete: coverage == pb.CoverageStatus_COVERAGE_STATUS_COMPLETE, Settlement: kind == pb.SourceKind_SOURCE_KIND_SETTLEMENT})
	}

	for _, balance := range request.GetOpeningBalances() {
		amount, err := money(balance.GetAmount(), false)
		if !validID(balance.GetMerchantId()) || err != nil {
			return domain.Input{}, fmt.Errorf("invalid opening balance")
		}
		key := domain.BalanceKey{Merchant: domain.MerchantID(balance.GetMerchantId()), Currency: amount.Currency}
		if _, found := input.Opening[key]; found {
			return domain.Input{}, fmt.Errorf("duplicate opening balance")
		}
		input.Opening[key] = amount.Minor
	}

	eventIDs := make(map[string]struct{}, len(request.GetEvents()))
	for index, raw := range request.GetEvents() {
		event, err := decodeEvent(raw, sourceKinds, baseline, candidate)
		if err != nil {
			return domain.Input{}, fmt.Errorf("event %d: %w", index, err)
		}
		if item, ok := event.Body.(domain.Requested); ok {
			if _, found := input.Opening[domain.BalanceKey{Merchant: item.Merchant, Currency: item.Amount.Currency}]; !found {
				return domain.Input{}, fmt.Errorf("opening balance required for payout merchant and currency")
			}
		}
		eventIDs[event.ID] = struct{}{}
		input.Events = append(input.Events, event)
	}
	for _, link := range request.GetConfirmedLinks() {
		id := link.GetPayoutIntentId().GetValue()
		ref, refErr := transfer(link.GetTransfer())
		at, timeErr := timestamp(link.GetObservedAt())
		if !validID(id) || refErr != nil || timeErr != nil || len(link.GetEvidenceIds()) == 0 {
			return domain.Input{}, fmt.Errorf("invalid confirmed link")
		}
		for _, evidence := range link.GetEvidenceIds() {
			if _, exists := eventIDs[evidence]; !exists {
				return domain.Input{}, fmt.Errorf("unknown confirmed-link evidence")
			}
		}
		input.Links = append(input.Links, domain.Link{Intent: domain.IntentID(id), Transfer: ref, Observed: at, Evidence: slices.Clone(link.GetEvidenceIds())})
	}
	for _, actual := range request.GetExpectedOutcomes() {
		id := domain.IntentID(actual.GetPayoutIntentId().GetValue())
		amount, err := money(actual.GetNetPaid(), false)
		if !validID(string(id)) || err != nil || amount.Minor < 0 || actual.SettledTransferCount == nil ||
			actual.GetState() < pb.PayoutState_PAYOUT_STATE_PENDING || actual.GetState() > pb.PayoutState_PAYOUT_STATE_INDETERMINATE {
			return domain.Input{}, fmt.Errorf("invalid expected outcome")
		}
		if _, exists := input.Expected[id]; exists {
			return domain.Input{}, fmt.Errorf("duplicate expected outcome")
		}
		input.Expected[id] = domain.Outcome{State: domain.PayoutState(actual.GetState()), Net: amount, SettledCount: actual.GetSettledTransferCount()}
	}
	return input, nil
}

func decodeEvent(raw *pb.Event, kinds map[string]pb.SourceKind, baseline, candidate domain.Plan) (domain.Event, error) {
	pos := raw.GetSource()
	id, stream, source, record := raw.GetEventId(), raw.GetStreamId(), pos.GetSourceId(), pos.GetRecordId()
	kind, knows := kinds[source]
	if !validID(id) || !validID(record) || !knows || (stream != "" && stream != baseline.Stream && stream != candidate.Stream) {
		return domain.Event{}, fmt.Errorf("invalid event identity, source or stream")
	}
	occurred, firstErr := timestamp(raw.GetOccurredAt())
	observed, secondErr := timestamp(raw.GetObservedAt())
	if firstErr != nil || secondErr != nil || observed.Before(occurred) {
		return domain.Event{}, fmt.Errorf("invalid occurrence or observation time")
	}
	payload, err := body(raw)
	if err != nil {
		return domain.Event{}, err
	}
	switch payload.(type) {
	case domain.Settled, domain.Returned:
		if kind != pb.SourceKind_SOURCE_KIND_SETTLEMENT {
			return domain.Event{}, fmt.Errorf("movement requires an independent settlement source")
		}
	case domain.RetryOpportunity:
		if baseline.Policy == "" || stream != "" {
			return domain.Event{}, fmt.Errorf("retry opportunity must be a shared simulation event")
		}
	}
	return domain.Event{ID: id, Stream: stream, Source: source, Record: record, Sequence: pos.Sequence,
		Occurred: occurred, Observed: observed, Body: payload}, nil
}
