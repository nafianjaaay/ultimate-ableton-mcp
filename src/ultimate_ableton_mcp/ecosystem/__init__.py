"""P2 ecosystem helpers: hardware surfaces, multi-agent roles, local KB, event bus, SDK probe, dashboard."""

from .live_ui import create_studio_server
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
    "create_studio_server",
    "probe_extensions_sdk",
    "render_studio_dashboard_html",
    "search_producer_kb",
]
