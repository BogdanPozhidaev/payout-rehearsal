package application

import (
	"context"

	"github.com/BogdanPozhidaev/payout-rehearsal/engine/internal/domain"
	"github.com/BogdanPozhidaev/payout-rehearsal/engine/internal/reconcile"
	"github.com/BogdanPozhidaev/payout-rehearsal/engine/internal/replay"
)

func Run(ctx context.Context, input domain.Input) (domain.Result, error) {
	baseline, err := replay.Run(ctx, input, input.Baseline)
	if err != nil {
		return domain.Result{}, err
	}
	candidate, err := replay.Run(ctx, input, input.Candidate)
	if err != nil {
		return domain.Result{}, err
	}
	return reconcile.Compare(ctx, input, baseline, candidate)
}
