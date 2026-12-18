# ADR-0011: Observability stack under a compose profile

- **Date:** 2026-12-17
- **Status:** Accepted

## Context

The app exports traces and logs over OTLP and serves Prometheus metrics at `/metrics` ([ADR-0010](0010-prometheus-metrics-endpoint.md)), but nothing in the repository receives them, so the correlation between a log line, its trace and the metrics could only be described, not seen. The repository needs a local stack that shows it.

Two facts shape the stack. The app runs on the host (`make run`, with hot reload), not in compose: compose holds only the dependencies. And the default start has to stay light: `make up` and `docker compose up` start PostgreSQL and Redis, because most work (tests, API changes) needs nothing else.

## Decision

The stack lives in `compose.yaml` under the profile `observability`: OpenTelemetry Collector, Tempo, Loki, Prometheus and Grafana, with their configs in `observability/`. `make obs-up` starts it, `make obs-down` removes only it, and `make down` removes everything (`--profile "*"`, because a plain `docker compose down` ignores profile services).

- The app has one OTLP/HTTP endpoint, the collector. The collector sends traces to Tempo over OTLP gRPC and logs to Loki's native OTLP endpoint (`/otlp`). A backend can be swapped in the collector config without an app change.
- Loki ingests OTLP natively: `service_name` is the only index label, and `trace_id`, `span_id`, `severity_text` and the event attributes are structured metadata.
- Tempo runs in monolithic mode (`-target=all`, no Kafka).
- Metrics are pulled: Prometheus scrapes `/metrics` of the host app (`host.docker.internal:8000`). They do not go through the collector.
- Grafana is provisioned from files: datasources with fixed uids, the link from a log line to its trace on `trace_id` and back, and one dashboard. Every published port is bound to `127.0.0.1`, and Grafana answers only to that host name.

## Consequences

**Positive:**

- The default start is unchanged, and `tests/test_compose.py` fails if a stack service loses its profile or a port is published beyond loopback.
- One endpoint in the app configuration. Traces, logs and metrics meet in Grafana with a click from a log line to its trace and back.
- No agent reads container logs and no label mapping is needed: the OTLP log records already carry the trace id.

**Negative:**

- There are no named volumes: data is dropped when the containers are removed (`make obs-down`), and Prometheus data, on a tmpfs, is gone when its container restarts.
- Grafana runs with anonymous Admin access. Loopback ports keep other machines out, and `GF_SERVER_ENFORCE_DOMAIN` makes Grafana answer only to the host name `127.0.0.1`, which closes DNS rebinding from a page in the local browser (simulated in Chromium through a proxy that forwards the page's Host header), except that `/api/health` answers any Host and shows Grafana's version and commit. Prometheus (read-only) and the collector accept any Host header. The setup must not be reused on a shared host.
- The stack is pinned to the versions in `compose.yaml`. The configs use names of the pinned collector (`otlp_grpc`, `otlp_http`, `queue_batch`), and Grafana 13.4 already warns that the anonymous Admin role is deprecated.
- The collector is one more hop that can lose data. It queues in memory under a `memory_limiter`, so a long outage of Tempo or Loki can drop data. A 31 s outage of Tempo and a 67 s outage of Loki lost nothing; longer ones were not run.
- On Linux, `host-gateway` is the address of the default bridge `docker0` (`172.17.0.1`), so a dev server on loopback is not reachable from the Prometheus container (checked on Docker Engine 29.1.3: the target is `down`). It has to listen on that address (`make run BIND_HOST=172.17.0.1`; a request from the Mac hosting the VM to the VM's network address on that port was refused, and reaching `172.17.0.1` through a static route was not checked) or on `0.0.0.0`, which exposes the dev server and `/metrics` to the local network. Docker Desktop for Mac was not run.
- Only Prometheus and Grafana have healthchecks (the other images have no shell), so `make obs-up` cannot see a collector, Tempo or Loki that exits right after the start.

**Neutral:**

- The first start pulls five images, and Tempo search lags 10 to 40 s behind a new trace.

## Alternatives Considered

1. **Grafana Alloy or Promtail reading container logs.** Rejected: the app runs on the host, so there are no container logs to read, and the OTLP logs already carry `trace_id`, so there is nothing to parse or match.
2. **The stack in the default compose, without a profile.** Rejected: five more containers on every `make up`, for work that does not need them.
3. **OTLP metrics through the collector, or Prometheus remote write.** OTLP metrics: rejected, see [ADR-0010](0010-prometheus-metrics-endpoint.md); metrics are pulled from `/metrics` and work without a collector. Remote write, which ADR-0010 does not discuss: rejected because Prometheus is in the stack and already scrapes `/metrics`, so pushing the same samples would add a sender between the app and Prometheus for nothing a scrape does not give.
