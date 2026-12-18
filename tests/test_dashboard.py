from collections.abc import Iterator
import json
from pathlib import Path
import re
from typing import Any

from prometheus_client import REGISTRY

# Importing registers the app's metric families in the default registry.
import ecommerce.core.observability.metrics  # noqa: F401

DASHBOARD = (
    Path(__file__).parent.parent / "observability/grafana/dashboards/ecommerce-api.json"
)
DATASOURCE_UIDS = {"prometheus", "tempo", "loki"}
# Series names a family exposes, as suffixes of its name; a query on any other suffix
# matches nothing.
SERIES_SUFFIXES = {
    "counter": ("_total",),
    "gauge": ("",),
    "histogram": ("_bucket", "_sum", "_count"),
}
LABELS = {"method", "path", "status", "le"}
# PromQL functions with an underscore, which would pass for metric names.
FUNCTIONS = {"histogram_quantile"}


def _panels(panels: list[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    for panel in panels:
        yield panel
        yield from _panels(panel.get("panels", []))  # a collapsed row nests its panels


def _dashboard() -> dict[str, Any]:
    dashboard: dict[str, Any] = json.loads(DASHBOARD.read_text())
    return dashboard


def _query_panels(dashboard: dict[str, Any]) -> list[dict[str, Any]]:
    return [p for p in _panels(dashboard["panels"]) if p["type"] != "row"]


def test_dashboard_is_valid_and_provisioned_uids_exist() -> None:
    dashboard = _dashboard()
    panels = _query_panels(dashboard)

    uids = {p["datasource"]["uid"] for p in panels}
    uids |= {t["datasource"]["uid"] for p in panels for t in p["targets"]}
    uids |= {v["datasource"]["uid"] for v in dashboard["templating"]["list"]}

    assert dashboard["uid"] == "ecommerce-api"
    assert panels
    assert uids - DATASOURCE_UIDS == set()


def test_prometheus_queries_use_registered_metrics() -> None:
    series = {
        family.name + suffix
        for family in REGISTRY.collect()
        for suffix in SERIES_SUFFIXES.get(family.type, ())
    }
    exprs = [
        t["expr"]
        for p in _query_panels(_dashboard())
        for t in p["targets"]
        if t["datasource"]["uid"] == "prometheus"
    ]
    names: set[str] = set()
    labels: set[str] = set()
    for expr in exprs:
        code = re.sub(r'"[^"]*"', '""', expr)  # label values are not identifiers
        names |= {
            n for n in re.findall(r"\$?[A-Za-z_]\w*", code) if "_" in n and n[0] != "$"
        }
        for matchers in re.findall(r"\{([^}]*)\}", code):
            labels |= set(re.findall(r"(\w+)\s*(?:=~|!~|!=|=)", matchers))
        for grouping in re.findall(r"\b(?:by|without)\s*\(([^)]*)\)", code):
            labels |= {label.strip() for label in grouping.split(",")}

    assert exprs
    assert names - FUNCTIONS - series == set()
    assert labels - LABELS == set()
