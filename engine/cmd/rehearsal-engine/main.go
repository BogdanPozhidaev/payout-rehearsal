package main

import (
	"context"
	"crypto/subtle"
	"encoding/json"
	"fmt"
	"io"
	"log"
	"net"
	"os"
	"time"

	pb "github.com/BogdanPozhidaev/payout-rehearsal/engine/internal/gen/rehearsal/v1"
	"github.com/BogdanPozhidaev/payout-rehearsal/engine/internal/transport"
	"google.golang.org/grpc"
	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/health"
	healthpb "google.golang.org/grpc/health/grpc_health_v1"
	"google.golang.org/grpc/metadata"
	"google.golang.org/grpc/status"
)

const serviceName = "rehearsal.v1.RehearsalService"

func authorize(secret string) grpc.UnaryServerInterceptor {
	return func(ctx context.Context, req any, _ *grpc.UnaryServerInfo, next grpc.UnaryHandler) (any, error) {
		values := metadata.ValueFromIncomingContext(ctx, "rehearsal-session")
		if len(values) != 1 || subtle.ConstantTimeCompare([]byte(values[0]), []byte(secret)) != 1 {
			return nil, status.Error(codes.Unauthenticated, "invalid engine session")
		}
		return next(ctx, req)
	}
}

func serve(secret string) error {
	listener, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		return err
	}
	defer listener.Close()
	server := grpc.NewServer(
		grpc.UnaryInterceptor(authorize(secret)),
		grpc.MaxRecvMsgSize(16<<20),
		grpc.MaxSendMsgSize(32<<20),
	)
	healthServer := health.NewServer()
	healthpb.RegisterHealthServer(server, healthServer)
	pb.RegisterRehearsalServiceServer(server, transport.New())
	healthServer.SetServingStatus(serviceName, healthpb.HealthCheckResponse_SERVING)

	if err := json.NewEncoder(os.Stdout).Encode(map[string]string{"address": listener.Addr().String()}); err != nil {
		return err
	}
	go func() {
		_, _ = io.Copy(io.Discard, os.Stdin)
		healthServer.Shutdown()
		timer := time.AfterFunc(2*time.Second, server.Stop)
		defer timer.Stop()
		server.GracefulStop()
	}()
	return server.Serve(listener)
}

func main() {
	if len(os.Args) != 2 || os.Args[1] != "serve" {
		fmt.Fprintln(os.Stderr, "usage: rehearsal-engine serve")
		os.Exit(2)
	}
	secret := os.Getenv("REHEARSAL_SESSION")
	if len(secret) < 32 {
		log.Fatal("engine session configuration is missing")
	}
	if err := serve(secret); err != nil {
		log.Fatal(err)
	}
}
