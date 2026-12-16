package replay

import (
	"context"
	"fmt"
	"slices"
	"sort"
	"strings"
	"time"

	"github.com/BogdanPozhidaev/payout-rehearsal/engine/internal/domain"
	"github.com/BogdanPozhidaev/payout-rehearsal/engine/internal/ledger"
)

type payout struct {
	request     domain.Requested
	requestedAt time.Time
	attempts    []domain.AttemptID
	count       uint32
	net         int64
	evidence    []string
	uncertain   bool
}

type attempt struct {
	route    domain.Route
	intent   domain.IntentID
	status   domain.ProviderStatus
	transfer domain.TransferRef
}

type transfer struct {
	intent   domain.IntentID
	settled  domain.Settled
	returned int64
}

type movementKey struct {
	route     domain.Route
	reference string
}

type machine struct {
	book        *ledger.Book
	payouts     map[domain.IntentID]*payout
	attempts    map[domain.AttemptID]attempt
	links       map[domain.TransferRef]domain.Link
	transfers   map[domain.TransferRef]transfer
	settlements map[movementKey]domain.Settled
	returns     map[movementKey]domain.Returned
	deferred    []domain.Event
	seen        map[string]domain.Event
	decisions   []domain.Decision
	findings    []domain.Finding
}

func Run(ctx context.Context, input domain.Input, plan domain.Plan) (domain.Snapshot, error) {
	m := &machine{
		book: ledger.New(input.Opening), payouts: make(map[domain.IntentID]*payout),
		attempts: make(map[domain.AttemptID]attempt), links: make(map[domain.TransferRef]domain.Link),
		transfers: make(map[domain.TransferRef]transfer), settlements: make(map[movementKey]domain.Settled),
		returns: make(map[movementKey]domain.Returned), seen: make(map[string]domain.Event),
	}
	events := make([]domain.Event, 0, len(input.Events))
	for _, event := range input.Events {
		if err := ctx.Err(); err != nil {
			return domain.Snapshot{}, err
		}
		if !event.Observed.After(input.Report) && (event.Stream == "" || event.Stream == plan.Stream) {
			events = append(events, event)
		}
	}
	visible := make(map[string]domain.Event, len(events))
	for _, event := range events {
		if previous, exists := visible[event.ID]; !exists || event.Observed.Before(previous.Observed) {
			visible[event.ID] = event
		}
	}
	sort.SliceStable(events, func(i, j int) bool { return eventLess(events[i], events[j]) })
	links := slices.Clone(input.Links)
	sort.SliceStable(links, func(i, j int) bool { return links[i].Observed.Before(links[j].Observed) })
	linkIndex := 0

	applyLinks := func(cutoff time.Time) error {
		for linkIndex < len(links) && !links[linkIndex].Observed.After(cutoff) {
			if err := ctx.Err(); err != nil {
				return err
			}
			link := links[linkIndex]
			ready := true
			for _, id := range link.Evidence {
				fact, seen := visible[id]
				if !seen || fact.Observed.After(link.Observed) {
					ready = false
					break
				}
			}
			if ready {
				m.attach(link)
			}
			if err := m.flush(ctx, links[linkIndex].Observed); err != nil {
				return err
			}
			linkIndex++
		}
		return nil
	}
	ambiguous := ambiguousEvents(events)
	for offset, event := range events {
		if err := ctx.Err(); err != nil {
			return domain.Snapshot{}, err
		}
		if err := applyLinks(event.Observed); err != nil {
			return domain.Snapshot{}, err
		}
		if ambiguous[offset] {
			m.note(domain.InsufficientEvidence, "ambiguous-observation-order", "", event.Source, []string{event.ID})
			continue
		}
		if existing, seen := m.seen[event.ID]; seen {
			if existing.Body != event.Body || !existing.Occurred.Equal(event.Occurred) {
				m.note(domain.ConflictingEvent, "event-identity-conflict", "", event.Source, []string{event.ID})
			} else {
				m.decide(domain.IgnoreDuplicate, "event-delivered-again", "", event.Observed, event.ID)
			}
			continue
		}
		m.seen[event.ID] = event
		if err := m.apply(event, input.Switch, plan.Policy); err != nil {
			return domain.Snapshot{}, err
		}
		if err := m.flush(ctx, event.Observed); err != nil {
			return domain.Snapshot{}, err
		}
	}
	if err := applyLinks(input.Report); err != nil {
		return domain.Snapshot{}, err
	}
	if err := m.flush(ctx, input.Report); err != nil {
		return domain.Snapshot{}, err
	}
	for _, event := range m.deferred {
		m.note(domain.InsufficientEvidence, "unresolved-movement", "", event.Source, []string{event.ID})
	}
	snapshot := domain.Snapshot{Outcomes: make(map[domain.IntentID]domain.Outcome), Decisions: m.decisions}
	snapshot.Balances, snapshot.Postings = m.book.Snapshot()
	ids := make([]domain.IntentID, 0, len(m.payouts))
	for id := range m.payouts {
		ids = append(ids, id)
	}
	slices.Sort(ids)
	for _, id := range ids {
		p := m.payouts[id]
		outcome := domain.Outcome{State: m.state(p), Net: domain.Money{Minor: p.net, Currency: p.request.Amount.Currency}, SettledCount: p.count, Evidence: p.evidence}
		snapshot.Outcomes[id] = outcome
		if (outcome.State == domain.Pending || outcome.State == domain.Indeterminate) && input.Report.Sub(p.requestedAt) > input.PendingGrace {
			m.note(domain.OverduePayout, "pending-grace-exceeded", id, "", p.evidence)
		}
	}
	snapshot.Findings = m.findings
	return snapshot, nil
}

func ambiguousEvents(events []domain.Event) []bool {
	ambiguous := make([]bool, len(events))
	for start := 0; start < len(events); {
		end := start + 1
		for end < len(events) && events[end].Observed.Equal(events[start].Observed) {
			end++
		}
		first := events[start]
		unique := map[string]domain.Event{first.ID: first}
		orderUnknown := false
		sequences := make(map[uint64]bool)
		for _, event := range events[start:end] {
			if previous, exists := unique[event.ID]; exists && (previous.Body != event.Body || !previous.Occurred.Equal(event.Occurred)) {
				orderUnknown = true
			}
			unique[event.ID] = event
		}
		if len(unique) > 1 {
			for _, event := range unique {
				if event.Source != first.Source || event.Sequence == nil || sequences[*event.Sequence] {
					orderUnknown = true
					break
				}
				sequences[*event.Sequence] = true
			}
		}
		if orderUnknown {
			for index := start; index < end; index++ {
				ambiguous[index] = true
			}
		}
		start = end
	}
	return ambiguous
}

func eventLess(a, b domain.Event) bool {
	if !a.Observed.Equal(b.Observed) {
		return a.Observed.Before(b.Observed)
	}
	if a.Source != b.Source {
		return a.Source < b.Source
	}
	if (a.Sequence == nil) != (b.Sequence == nil) {
		return a.Sequence != nil
	}
	if a.Sequence != nil && *a.Sequence != *b.Sequence {
		return *a.Sequence < *b.Sequence
	}
	if a.Record != b.Record {
		return a.Record < b.Record
	}
	return a.ID < b.ID
}

func (m *machine) state(p *payout) domain.PayoutState {
	if p.uncertain {
		return domain.Indeterminate
	}
	for _, id := range p.attempts {
		a := m.attempts[id]
		if a.status == domain.Rejected || a.status == domain.ProviderFailed {
			continue
		}
		if _, confirmed := m.transfers[a.transfer]; !confirmed {
			return domain.Pending
		}
	}
	if p.count != 0 {
		if p.net == 0 {
			return domain.Reversed
		}
		return domain.Paid
	}
	if len(p.attempts) != 0 {
		return domain.Failed
	}
	return domain.Pending
}

func (m *machine) note(code domain.FindingCode, rule string, intent domain.IntentID, source string, evidence []string) {
	m.findings = append(m.findings, domain.Finding{Code: code, Rule: rule, Intent: intent, Source: source, Evidence: evidence})
}

func (m *machine) decide(code domain.DecisionCode, rule string, intent domain.IntentID, at time.Time, ids ...string) {
	m.decisions = append(m.decisions, domain.Decision{Code: code, Rule: rule, Intent: intent, Observed: at, Evidence: ids})
}

func (m *machine) attach(link domain.Link) {
	if present, ok := m.links[link.Transfer]; ok {
		if present.Intent != link.Intent {
			m.note(domain.ConflictingEvent, "transfer-linked-to-multiple-payouts", link.Intent, "", link.Evidence)
		}
		return
	}
	m.links[link.Transfer] = link
}

func (m *machine) dispatch(event domain.Event, body domain.Dispatched) {
	p, ok := m.payouts[body.Intent]
	if !ok {
		m.note(domain.InsufficientEvidence, "attempt-without-intent", body.Intent, "", []string{event.ID})
		return
	}
	if previous, exists := m.attempts[body.Attempt]; exists {
		if previous.intent != body.Intent || previous.route != body.Route {
			p.uncertain = true
			m.note(domain.ConflictingEvent, "attempt-identity-conflict", body.Intent, "", []string{event.ID})
		}
		return
	}
	p.attempts = append(p.attempts, body.Attempt)
	p.evidence = append(p.evidence, event.ID)
	m.attempts[body.Attempt] = attempt{intent: body.Intent, route: body.Route}
	m.decide(domain.Dispatch, "dispatch", body.Intent, event.Observed, event.ID)
}

func (m *machine) apply(event domain.Event, switchAt time.Time, policy domain.Policy) error {
	switch body := event.Body.(type) {
	case domain.Requested:
		if existing, ok := m.payouts[body.Intent]; ok {
			if existing.request != body {
				existing.uncertain = true
				m.note(domain.ConflictingEvent, "intent-identity-conflict", body.Intent, "", []string{event.ID})
			}
			return nil
		}
		m.payouts[body.Intent] = &payout{request: body, requestedAt: event.Observed, evidence: []string{event.ID}}
	case domain.Dispatched:
		m.dispatch(event, body)
	case domain.RetryOpportunity:
		p := m.payouts[body.Dispatch.Intent]
		if p == nil || event.Observed.Before(switchAt) {
			return nil
		}
		if policy == domain.RetryUnknown && m.state(p) == domain.Pending && len(p.attempts) != 0 {
			m.dispatch(event, body.Dispatch)
		} else {
			m.decide(domain.WaitForEvidence, "preserve-original-attempt", body.Dispatch.Intent, event.Observed, event.ID)
		}
	case domain.ProviderObserved:
		a, ok := m.attempts[body.Attempt]
		if !ok {
			m.note(domain.InsufficientEvidence, "status-without-attempt", "", event.Source, []string{event.ID})
			return nil
		}
		m.payouts[a.intent].evidence = append(m.payouts[a.intent].evidence, event.ID)
		if body.Transfer.ID != "" {
			if a.route != body.Transfer.Route {
				m.note(domain.ConflictingEvent, "provider-route-conflict", a.intent, "", []string{event.ID})
				return nil
			}
			if a.transfer.ID != "" && a.transfer != body.Transfer {
				m.note(domain.ConflictingEvent, "attempt-linked-to-multiple-transfers", a.intent, "", []string{event.ID})
				return nil
			}
			a.transfer = body.Transfer
			m.attach(domain.Link{Intent: a.intent, Transfer: body.Transfer, Observed: event.Observed, Evidence: []string{event.ID}})
		}
		// An older acceptance must not reopen an attempt already reported as failed.
		if a.status != domain.ProviderFailed && a.status != domain.Rejected {
			a.status = body.Status
		}
		m.attempts[body.Attempt] = a
	case domain.Settled, domain.Returned:
		m.deferred = append(m.deferred, event)
	}
	return nil
}

func (m *machine) flush(ctx context.Context, now time.Time) error {
	for len(m.deferred) != 0 {
		before := len(m.deferred)
		if err := m.flushReady(ctx, now); err != nil {
			return err
		}
		if len(m.deferred) == before {
			break
		}
	}
	return nil
}

func (m *machine) flushReady(ctx context.Context, now time.Time) error {
	remaining := m.deferred[:0]
	for _, event := range m.deferred {
		if err := ctx.Err(); err != nil {
			return err
		}
		applied, err := m.applyMovement(event, now)
		if err != nil {
			return err
		}
		if !applied {
			remaining = append(remaining, event)
		}
	}
	m.deferred = remaining
	return nil
}

func postingID(kind string, key movementKey) string {
	// Length prefixes keep IDs distinct even when source identifiers contain slashes.
	var id strings.Builder
	id.WriteString(kind)
	for _, value := range []string{string(key.route.Provider), key.route.Account, key.reference} {
		fmt.Fprintf(&id, "/%d:%s", len(value), value)
	}
	return id.String()
}

func (m *machine) applyMovement(event domain.Event, now time.Time) (bool, error) {
	var ref domain.TransferRef
	var amount domain.Money
	switch body := event.Body.(type) {
	case domain.Settled:
		ref, amount = body.Transfer, body.Amount
	case domain.Returned:
		ref, amount = body.Transfer, body.Amount
	}
	link, linked := m.links[ref]
	p := m.payouts[link.Intent]
	if !linked || p == nil {
		return false, nil
	}
	ids := append([]string{event.ID}, link.Evidence...)
	if p.request.Amount.Currency != amount.Currency {
		p.uncertain = true
		m.note(domain.ConflictingEvent, "movement-currency-mismatch", link.Intent, "", ids)
		return true, nil
	}
	switch body := event.Body.(type) {
	case domain.Settled:
		key := movementKey{ref.Route, body.Reference}
		if previous, exists := m.settlements[key]; exists {
			if previous != body {
				m.note(domain.ConflictingEvent, "settlement-reference-conflict", link.Intent, "", ids)
			}
			return true, nil
		}
		if _, exists := m.transfers[ref]; exists {
			m.note(domain.ConflictingEvent, "multiple-settlements-for-transfer", link.Intent, "", ids)
			return true, nil
		}
		next, err := domain.Add(p.net, amount.Minor)
		if err != nil {
			return false, err
		}
		if err := m.book.Apply(postingID("settlement", key), event.Occurred, link.Intent, p.request.Merchant, amount, false, ids); err != nil {
			return false, err
		}
		p.net, p.count = next, p.count+1
		m.transfers[ref], m.settlements[key] = transfer{intent: link.Intent, settled: body}, body
		m.decide(domain.ApplySettlement, "independent-settlement", link.Intent, now, ids...)
	case domain.Returned:
		movement, exists := m.transfers[ref]
		if !exists {
			return false, nil
		}
		key := movementKey{ref.Route, body.Reference}
		if previous, exists := m.returns[key]; exists {
			if previous != body {
				m.note(domain.ConflictingEvent, "return-reference-conflict", link.Intent, "", ids)
			}
			return true, nil
		}
		returned, err := domain.Add(movement.returned, amount.Minor)
		if err != nil {
			return false, err
		}
		if body.Settlement != movement.settled.Reference || returned > movement.settled.Amount.Minor {
			p.uncertain = true
			m.note(domain.ConflictingEvent, "return-mismatches-settlement", link.Intent, "", ids)
			return true, nil
		}
		next, err := domain.Subtract(p.net, amount.Minor)
		if err != nil {
			return false, err
		}
		if err := m.book.Apply(postingID("return", key), event.Occurred, link.Intent, p.request.Merchant, amount, true, ids); err != nil {
			return false, err
		}
		p.net, movement.returned = next, returned
		m.transfers[ref], m.returns[key] = movement, body
		m.decide(domain.ApplyReturn, "independent-return", link.Intent, now, ids...)
	}
	p.evidence = append(p.evidence, ids...)
	return true, nil
}
