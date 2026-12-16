package transport

import (
	"context"
	"strings"

	"github.com/BogdanPozhidaev/payout-rehearsal/engine/internal/application"
	pb "github.com/BogdanPozhidaev/payout-rehearsal/engine/internal/gen/rehearsal/v1"
	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/status"
)

const Revision uint32 = 1
const Version = "0.1.0"

type Server struct {
	pb.UnimplementedRehearsalServiceServer
	active chan struct{}
}

func New() *Server {
	return &Server{active: make(chan struct{}, 1)}
}

func (s *Server) Run(ctx context.Context, request *pb.RunRequest) (*pb.RunResponse, error) {
	if request.GetContractRevision() != Revision {
		return nil, status.Error(codes.FailedPrecondition, "unsupported contract revision")
	}
	if strings.TrimSpace(request.GetRequestId()) == "" || len(request.GetRequestId()) > 128 {
		return nil, status.Error(codes.InvalidArgument, "invalid request id")
	}
	select {
	case s.active <- struct{}{}:
		defer func() { <-s.active }()
	default:
		return nil, status.Error(codes.ResourceExhausted, "engine already has an active run")
	}
	if err := ctx.Err(); err != nil {
		return nil, status.FromContextError(err).Err()
	}
	input, err := decode(request)
	if err != nil {
		return nil, status.Error(codes.InvalidArgument, err.Error())
	}
	result, err := application.Run(ctx, input)
	if ctx.Err() != nil {
		return nil, status.FromContextError(ctx.Err()).Err()
	}
	if err != nil {
		return nil, status.Error(codes.OutOfRange, "replay monetary calculation exceeds its supported range")
	}
	return &pb.RunResponse{RequestId: request.GetRequestId(), ContractRevision: Revision, EngineVersion: Version, Result: encode(result)}, nil
}
