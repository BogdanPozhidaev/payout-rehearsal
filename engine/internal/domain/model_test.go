package domain

import (
	"math"
	"testing"
)

func TestMonetaryArithmeticChecksBothBoundaries(t *testing.T) {
	for _, check := range []struct {
		op          func(int64, int64) (int64, error)
		left, right int64
	}{
		{Add, math.MaxInt64, 1}, {Add, math.MinInt64, -1},
		{Subtract, math.MinInt64, 1}, {Subtract, math.MaxInt64, -1},
	} {
		if _, err := check.op(check.left, check.right); err == nil {
			t.Errorf("amount outside int64 was accepted for %d and %d", check.left, check.right)
		}
	}
	if result, err := Subtract(-1, math.MinInt64); err != nil || result != math.MaxInt64 {
		t.Fatalf("valid subtraction at boundary: %d %v", result, err)
	}
}
