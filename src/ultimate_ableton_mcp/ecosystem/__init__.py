"""P2 ecosystem helpers: hardware surfaces, multi-agent roles, local KB, event bus, SDK probe, dashboard."""

from .profiles import (
    CONTROL_SURFACE_PROFILES,
    PRODUCER_ROLES,
    SessionEventBus,
    check_optional_modality,
    probe_extensions_sdk,
    render_studio_dashboard_html,
    search_producer_kb,
)

__all__ = [
    "CONTROL_SURFACE_PROFILES",
    "PRODUCER_ROLES",
    "SessionEventBus",
    "check_optional_modality",
    "probe_extensions_sdk",
    "render_studio_dashboard_html",
    "search_producer_kb",
]
