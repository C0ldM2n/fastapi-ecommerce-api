from pathlib import Path
from typing import Any

import yaml

COMPOSE = Path(__file__).parent.parent / "compose.yaml"
MAKEFILE = Path(__file__).parent.parent / "Makefile"
OBSERVABILITY = {"otel-collector", "tempo", "loki", "prometheus", "grafana"}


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


def test_published_ports_are_loopback_only() -> None:
    ports = [
        port for service in _services().values() for port in service.get("ports", [])
    ]

    assert ports
    assert all(str(port).startswith("127.0.0.1:") for port in ports)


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
