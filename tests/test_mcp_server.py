"""Tests for MCPServer tool registration, profiles, privacy gate, and doctor."""

from __future__ import annotations

import pytest

from ultimate_ableton_mcp.bridge import run_doctor
from ultimate_ableton_mcp.config import Settings
from ultimate_ableton_mcp.ears import PrivacyConsentError, check_cloud_audio_allowed
from ultimate_ableton_mcp.server import create_server


@pytest.mark.asyncio
async def test_mcp_server_profiles_register_expected_tools(tmp_path):
    cfg_default = Settings(profile="default", data_dir=tmp_path)
    srv_default = create_server(cfg_default)
    tools_default = await srv_default.list_tools()
    names_default = {t.name for t in tools_default}
    assert {"doctor", "get_session_overview", "listen_audio_file", "hear_audio_diff", "critique_mix_session", "query_live_graph"}.issubset(names_default)

    cfg_full = Settings(profile="full", data_dir=tmp_path)
    srv_full = create_server(cfg_full)
    tools_full = await srv_full.list_tools()
    names_full = {t.name for t in tools_full}
    assert len(names_full) > len(names_default)
    assert {"generate_vst3_rack", "export_makam_tuning", "lom_get", "check_cloud_audio_privacy"}.issubset(names_full)


def test_cloud_audio_privacy_gate_fails_closed(tmp_path):
    cfg_off = Settings(allow_cloud_audio=False, data_dir=tmp_path)
    with pytest.raises(PrivacyConsentError):
        check_cloud_audio_allowed(5.0, user_consent=True, settings=cfg_off)

    cfg_on = Settings(allow_cloud_audio=True, max_cloud_audio_seconds=15.0, data_dir=tmp_path)
    with pytest.raises(PrivacyConsentError):
        check_cloud_audio_allowed(5.0, user_consent=False, settings=cfg_on)
    with pytest.raises(ValueError, match="exceeds"):
        check_cloud_audio_allowed(20.0, user_consent=True, settings=cfg_on)
    check_cloud_audio_allowed(10.0, user_consent=True, settings=cfg_on)


def test_doctor_reports_real_machine_facts():
    import sys

    report = run_doctor()
    assert report["remote_script_source_hash"] is not None
    if sys.platform == "win32":
        assert report["windows_build"] >= 20438
        assert report["wasapi_process_loopback_supported"] is True
        assert len(report["candidate_targets"]) >= 1
    else:
        assert report["windows_build"] == 0
        assert report["wasapi_process_loopback_supported"] is False
