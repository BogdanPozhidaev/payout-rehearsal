package domain

import (
	"fmt"
	"math"
	"time"
)

type IntentID string
type AttemptID string
type MerchantID string
type ProviderID string
type Currency string

type Money struct {
	Minor    int64
	Currency Currency
}

func Add(left, right int64) (int64, error) {
	if (right > 0 && left > math.MaxInt64-right) || (right < 0 && left < math.MinInt64-right) {
		return 0, fmt.Errorf("monetary sum exceeds int64")
	}
	return left + right, nil
}

func Subtract(left, right int64) (int64, error) {
	if (right > 0 && left < math.MinInt64+right) || (right < 0 && left > math.MaxInt64+right) {
		return 0, fmt.Errorf("monetary difference exceeds int64")
	}
	return left - right, nil
}

type BalanceKey struct {
	Merchant MerchantID
	Currency Currency
}
type Route struct {
	Provider ProviderID
	Account  string
}
type TransferRef struct {
	Route Route
	ID    string
}

type Event struct {
	ID, Stream, Source, Record string
	Sequence                   *uint64
	Occurred, Observed         time.Time
	Body                       EventBody
}

type EventBody interface{ eventBody() }

type Requested struct {
	Intent   IntentID
	Merchant MerchantID
	Amount   Money
}
type Dispatched struct {
	Intent  IntentID
	Attempt AttemptID
	Route   Route
}
type RetryOpportunity struct{ Dispatch Dispatched }
type ProviderObserved struct {
	Attempt   AttemptID
	Transfer  TransferRef
	Status    ProviderStatus
	RawStatus string
}
type Settled struct {
	Transfer  TransferRef
	Reference string
	Amount    Money
}
type Returned struct {
	Transfer              TransferRef
	Settlement, Reference string
	Amount                Money
}

func (Requested) eventBody()        {}
func (Dispatched) eventBody()       {}
func (RetryOpportunity) eventBody() {}
func (ProviderObserved) eventBody() {}
func (Settled) eventBody()          {}
func (Returned) eventBody()         {}

type ProviderStatus uint8

const (
	Accepted ProviderStatus = iota + 1
	Rejected
	ExpectedSettlement
	ProviderFailed
	Unmapped
)

type PayoutState uint8

const (
	Pending PayoutState = iota + 1
	Paid
	Reversed
	Failed
	Indeterminate
)

type Policy string

const (
	Preserve     Policy = "preserve-attempt-v1"
	RetryUnknown Policy = "retry-unknown-v1"
)

type Plan struct {
	Stream string
	Policy Policy
}

type Link struct {
	Intent   IntentID
	Transfer TransferRef
	Observed time.Time
	Evidence []string
}

type Coverage struct {
	Source        string
	From, Through time.Time
	Complete      bool
	Settlement    bool
}

type Input struct {
	Switch, Report      time.Time
	PendingGrace        time.Duration
	Baseline, Candidate Plan
	Opening             map[BalanceKey]int64
	Events              []Event
	Links               []Link
	Coverage            []Coverage
	Expected            map[IntentID]Outcome
}

type Outcome struct {
	State        PayoutState
	Net          Money
	SettledCount uint32
	Evidence     []string
}

type Posting struct {
	ID            string
	Intent        IntentID
	Effective     time.Time
	Debit, Credit string
	Amount        Money
	Evidence      []string
}

type DecisionCode uint8

const (
	Dispatch DecisionCode = iota + 1
	WaitForEvidence
	ApplySettlement
	ApplyReturn
	IgnoreDuplicate
)

type Decision struct {
	Rule     string
	Intent   IntentID
	Observed time.Time
	Code     DecisionCode
	Evidence []string
}

type FindingCode uint8

const (
	DuplicateSettlement FindingCode = iota + 1
	PayoutMismatch
	BalanceMismatch
	InsufficientEvidence
	ConflictingEvent
	OverduePayout
)

type Side uint8

const (
	Baseline Side = iota + 1
	Candidate
	Comparison
)

type Finding struct {
	Code     FindingCode
	Side     Side
	Rule     string
	Intent   IntentID
	Merchant MerchantID
	Source   string
	Evidence []string
	Delta    *Money
	Effect   string
}

type Snapshot struct {
	Outcomes  map[IntentID]Outcome
	Balances  map[BalanceKey]int64
	Postings  []Posting
	Decisions []Decision
	Findings  []Finding
}

type RunStatus uint8

const (
	NoFindings RunStatus = iota + 1
	Discrepancy
	Incomplete
)

type Result struct {
	Status              RunStatus
	Baseline, Candidate Snapshot
	Findings            []Finding
}
