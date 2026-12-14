# Contributing

Start with the [architecture](ARCHITECTURE.md) and [protocol](PROTOCOL.md). Use synthetic data for public fixtures and discussion.

- Document a scenario's expected financial outcome independently of the replay engine.
- Keep provider-specific parsing in Python and financial state transitions in Go.
- For a Protobuf change, explain field presence, compatibility and migration impact. Retired tags and names must be reserved.
- Run the contract check from the [README](README.md) before opening a PR.
- Use the issue forms for design proposals and reproducible discrepancies. Follow [SECURITY.md](SECURITY.md) for private data or security concerns.
