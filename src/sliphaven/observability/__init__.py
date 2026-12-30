"""What an operator needs to see while the tool runs unattended.

A marina office runs the billing run from cron and keeps the database on a
machine nobody watches. This package answers the two questions that come up
then: is the tool healthy, and what is it doing (health and metrics), and what
happened when it crashed (error reporting).
"""

from sliphaven.observability.health import Check, HealthReport, check_health
from sliphaven.observability.metrics import collect_metrics, render_prometheus

__all__ = [
    "Check",
    "HealthReport",
    "check_health",
    "collect_metrics",
    "render_prometheus",
]
