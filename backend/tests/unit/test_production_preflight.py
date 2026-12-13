"""The production preflight must be read-only and must fail on stale deployments."""

import importlib.util
import pathlib
import sys

SCRIPT = pathlib.Path(__file__).resolve().parents[2] / "scripts" / "production_preflight.py"
spec = importlib.util.spec_from_file_location("production_preflight", SCRIPT)
assert spec and spec.loader
preflight = importlib.util.module_from_spec(spec)
# dataclasses resolve their module through sys.modules during class creation.
sys.modules[spec.name] = preflight
spec.loader.exec_module(preflight)


def probe(status=200, body=None, headers=None, error=None, text=None):
    return preflight.Probe("https://example.test", status, body, headers or {}, error, text)


def _statuses(checks):
    return {check.name: check.status for check in checks}


def test_healthy_current_deployment_passes():
    probes = {
        "live": probe(body={"data": {"status": "ok", "commit": "abc1234"}}),
        "ready": probe(body={"data": {"status": "ready"}}),
        "qa_status": probe(body={"data": {"available": True, "provider": "gemini"}}),
        "voice_status": probe(body={"data": {"available": True}}),
        "auth_config": probe(body={"data": {"dev_auth_enabled": False}}),
        "cors": probe(headers={"access-control-allow-origin": "https://infotrust.ng"}),
        "metrics": probe(status=404),
        "web": probe(headers={"content-type": "text/html"}),
    }
    checks = preflight.evaluate(probes, expected_commit="abc1234", expected_origin="https://infotrust.ng")
    assert not [check for check in checks if check.status == preflight.FAIL]


def test_missing_commit_field_is_a_failure_for_a_stale_api():
    probes = {"live": probe(body={"data": {"status": "ok"}}), "ready": probe(body={"data": {"status": "ready"}})}
    checks = preflight.evaluate(probes, expected_commit=None, expected_origin=None)
    statuses = _statuses(checks)
    assert statuses["api_liveness"] == preflight.FAIL
    assert any("stale deployment" in check.detail for check in checks if check.status == preflight.FAIL)


def test_wrong_commit_is_a_failure():
    probes = {"live": probe(body={"data": {"status": "ok", "commit": "deadbee"}}), "ready": probe()}
    checks = preflight.evaluate(probes, expected_commit="abc1234", expected_origin=None)
    assert _statuses(checks)["api_liveness"] == preflight.FAIL


def test_dev_auth_enabled_is_a_failure():
    probes = {
        "live": probe(body={"data": {"status": "ok", "commit": "abc1234"}}),
        "ready": probe(),
        "auth_config": probe(body={"data": {"dev_auth_enabled": True}}),
    }
    checks = preflight.evaluate(probes, expected_commit=None, expected_origin=None)
    assert _statuses(checks)["auth_config"] == preflight.FAIL


def test_public_metrics_is_a_warning_not_a_pass():
    probes = {
        "live": probe(body={"data": {"status": "ok", "commit": "abc1234"}}),
        "ready": probe(),
        "metrics": probe(status=200),
    }
    checks = preflight.evaluate(probes, expected_commit=None, expected_origin=None)
    assert _statuses(checks)["ops_surface"] == preflight.WARN


def test_zoom_locked_frontend_is_a_failure():
    web = probe(headers={"content-type": "text/html"},
                text="<meta name='viewport' content='user-scalable=no'>")
    probes = {
        "live": probe(body={"data": {"status": "ok", "commit": "abc1234"}}),
        "ready": probe(),
        "web": web,
    }
    checks = preflight.evaluate(probes, expected_commit=None, expected_origin=None)
    assert _statuses(checks)["web_shell"] == preflight.FAIL


def test_script_is_read_only_by_construction():
    source = SCRIPT.read_text(encoding="utf-8")
    for forbidden in ("\".post(\"", "\".put(\"", "\".delete(\"", "\".patch(\"", "requests."):
        assert forbidden not in source, f"preflight must stay read-only: found {forbidden}"
