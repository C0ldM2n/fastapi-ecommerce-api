from pathlib import Path
import re
from typing import Any

import yaml

COMPOSE = Path(__file__).parent.parent / "compose.yaml"
MAKEFILE = Path(__file__).parent.parent / "Makefile"
PROMETHEUS = Path(__file__).parent.parent / "observability" / "prometheus.yml"
OBSERVABILITY = {"otel-collector", "tempo", "loki", "prometheus", "grafana"}
# APP_PORT is not published by compose: `make run` listens on it, Prometheus scrapes it.
PORT_VARIABLES = {
    "POSTGRES_PORT": 5432,
    "REDIS_PORT": 6379,
    "OTLP_PORT": 4318,
    "PROMETHEUS_PORT": 9090,
    "GRAFANA_PORT": 3000,
}


def _services() -> dict[str, dict[str, Any]]:
    services: dict[str, dict[str, Any]] = yaml.safe_load(COMPOSE.read_text())["services"]
    return services


def test_default_profile_runs_only_the_dependencies() -> None:
    default = {name for name, service in _services().items() if "profiles" not in service}

    assert default == {"postgres", "redis"}


def test_observability_services_are_profile_only() -> None:
    services = _services()
    profiled = {
        name
        for name, service in services.items()
        if service.get("profiles") == ["observability"]
    }
    other_profiles = {
        name
        for name, service in services.items()
        if service.get("profiles") not in (None, ["observability"])
    }

    assert profiled == OBSERVABILITY
    assert not other_profiles


def test_published_ports_are_loopback_only_and_movable_by_env() -> None:
    ports = [
        str(port) for service in _services().values() for port in service.get("ports", [])
    ]
    pattern = re.compile(r"127\.0\.0\.1:\$\{(\w+):-(\d+)\}:(\d+)")

    # Each default is the port the container listens on, so a plain `up` is unchanged.
    published = {}
    for port in ports:
        match = pattern.fullmatch(port)
        assert match, port
        name, default, container_port = match.groups()
        assert default == container_port, port
        published[name] = int(default)

    assert published == PORT_VARIABLES


def test_grafana_redirect_follows_the_published_port() -> None:
    grafana = _services()["grafana"]

    assert (
        grafana["environment"]["GF_SERVER_ROOT_URL"]
        == "http://127.0.0.1:${GRAFANA_PORT:-3000}/"
    )
    # Inside the container the port never changes.
    assert "http://127.0.0.1:3000/api/health" in grafana["healthcheck"]["test"]


def test_prometheus_scrapes_the_app_on_the_published_port() -> None:
    compose = yaml.safe_load(COMPOSE.read_text())
    prometheus = yaml.safe_load(PROMETHEUS.read_text())
    service = compose["services"]["prometheus"]

    targets = [c["content"] for c in compose["configs"].values()]
    mounted = {mount["source"]: mount["target"] for mount in service["configs"]}

    assert any("host.docker.internal:${APP_PORT:-8000}" in content for content in targets)
    assert set(mounted) == set(compose["configs"])
    assert "8000" not in PROMETHEUS.read_text()
    # A missing file_sd file is no error: Prometheus would just have no target.
    file_sd = prometheus["scrape_configs"][0]["file_sd_configs"]
    assert [f for entry in file_sd for f in entry["files"]] == list(mounted.values())
    # Compose hashes a config's source and target, not its content: without the value
    # in the service itself, a new APP_PORT would not recreate a running Prometheus.
    assert service["labels"]["app-port"] == "${APP_PORT:-8000}"


def test_make_run_listens_on_app_port() -> None:
    makefile = MAKEFILE.read_text()

    assert "APP_PORT ?= 8000" in makefile
    assert "--port $(APP_PORT)" in makefile


def test_images_have_an_explicit_tag_that_is_not_latest() -> None:
    unpinned = []
    for name, service in _services().items():
        image: str = service["image"]
        if "@" in image:  # pinned by digest
            continue
        # Only the last path segment can carry a tag: a registry port is not one.
        _, has_tag, tag = image.rsplit("/", 1)[-1].partition(":")
        if not has_tag or tag in ("", "latest"):
            unpinned.append(name)

    assert not unpinned


def test_makefile_names_every_observability_service() -> None:
    # obs-down lists the services; one it does not know would keep running after it.
    makefile = MAKEFILE.read_text()

    assert {name for name in OBSERVABILITY if name not in makefile} == set()
