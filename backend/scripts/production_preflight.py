#!/usr/bin/env python3
"""Read-only production preflight for InfoTrust.

Run this before (and after) an authorised deployment. It performs **only GET/OPTIONS
requests** against the public deployment: it never authenticates as a reviewer, never
writes data, never changes configuration and never touches DNS or providers.

    python backend/scripts/production_preflight.py \
        --api-base https://api.infotrust.ng \
        --web-base https://infotrust.ng \
        --expected-commit "$(git rev-parse origin/main)" \
        --origin https://infotrust.ng \
        --json-out /tmp/infotrust-preflight.json

Exit code 0 = all FAIL-free (warnings allowed), 1 = at least one FAIL, 2 = usage/connection error.
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass
from typing import Any

try:  # httpx ships with the backend runtime; the script is stdlib-friendly otherwise
    import httpx
except ImportError:  # pragma: no cover - operator convenience
    httpx = None  # type: ignore[assignment]

PASS = "PASS"
WARN = "WARN"
FAIL = "FAIL"


@dataclass(frozen=True)
class Check:
    name: str
    status: str
    detail: str


@dataclass
class Probe:
    """A single HTTP observation, kept serialisable for evidence."""

    url: str
    status_code: int | None
    json_body: dict[str, Any] | None
    headers: dict[str, str]
    error: str | None = None
    text: str | None = None


def evaluate(probes: dict[str, Probe], *, expected_commit: str | None,
             expected_origin: str | None) -> list[Check]:
    """Turn read-only observations into PASS/WARN/FAIL checks (no network here)."""
    checks: list[Check] = []

    def probe(name: str) -> Probe | None:
        return probes.get(name)

    live = probe("live")
    if live is None or live.status_code != 200:
        checks.append(Check("api_liveness", FAIL, f"GET /health/live not 200: {live.error or live.status_code if live else 'missing'}"))
    else:
        data = (live.json_body or {}).get("data") or {}
        commit = data.get("commit")
        if not commit:
            checks.append(Check(
                "api_liveness", FAIL,
                "health/live has no commit field: the deployed API predates build-provenance reporting (stale deployment)",
            ))
        elif expected_commit:
            if str(commit).lower() == expected_commit.lower()[:40]:
                checks.append(Check("api_liveness", PASS, f"live and reports commit {commit}"))
            elif str(commit) == "unknown":
                checks.append(Check("api_liveness", WARN, "health/live reports commit 'unknown'; set GIT_COMMIT/RENDER_GIT_COMMIT on the service"))
            else:
                checks.append(Check("api_liveness", FAIL, f"deployed commit {commit} != expected {expected_commit}"))
        else:
            checks.append(Check("api_liveness", WARN, f"live commit {commit!r} not compared (no --expected-commit)"))

    ready = probe("ready")
    if ready is None or ready.status_code != 200:
        checks.append(Check("api_readiness", FAIL, f"GET /health/ready not 200: {ready.error or ready.status_code if ready else 'missing'}"))
    else:
        checks.append(Check("api_readiness", PASS, "readiness OK (database reachable and schema migrated)"))

    qa = probe("qa_status")
    if qa is None or qa.status_code != 200:
        checks.append(Check("grounded_qa", WARN, "qa/status unavailable; demo answers may not work"))
    else:
        data = (qa.json_body or {}).get("data") or {}
        if data.get("available"):
            checks.append(Check("grounded_qa", PASS, f"grounded QA available via {data.get('provider')} ({data.get('model')})"))
        else:
            checks.append(Check(
                "grounded_qa", WARN,
                f"grounded QA not configured ({data.get('code')}): the site must present the honest unavailable state",
            ))

    voice = probe("voice_status")
    if voice is None or voice.status_code != 200:
        checks.append(Check("voice", WARN, "voice/status unavailable; voice feature will be reported as not deployed"))
    else:
        data = (voice.json_body or {}).get("data") or {}
        if data.get("available"):
            checks.append(Check(
                "voice", WARN,
                "voice provider configured; a genuine online round-trip must still be demonstrated (this probe only checks status)",
            ))
        else:
            checks.append(Check("voice", WARN, f"voice unavailable ({data.get('code')}): tell the demo audience plainly"))

    auth = probe("auth_config")
    if auth is None or auth.status_code != 200:
        checks.append(Check("auth_config", WARN, "auth/config unavailable; cannot confirm dev-auth is disabled"))
    else:
        data = (auth.json_body or {}).get("data") or {}
        if data.get("dev_auth_enabled"):
            checks.append(Check("auth_config", FAIL, "development authentication is ENABLED on the public deployment"))
        else:
            checks.append(Check("auth_config", PASS, "development authentication is disabled"))

    cors = probe("cors")
    if cors is None:
        checks.append(Check("cors", WARN, "CORS preflight not performed"))
    else:
        allow = cors.headers.get("access-control-allow-origin")
        if expected_origin and allow == expected_origin:
            checks.append(Check("cors", PASS, f"preflight allows {expected_origin}"))
        elif cors.status_code == 200 and allow:
            checks.append(Check("cors", WARN, f"preflight allows {allow} (expected {expected_origin})"))
        else:
            checks.append(Check("cors", FAIL, "product origin is not allowed by CORS preflight"))

    metrics = probe("metrics")
    if metrics is not None and metrics.status_code == 200:
        checks.append(Check("ops_surface", WARN, "/metrics is publicly readable; consider EXPOSE_OPS=false"))
    else:
        checks.append(Check("ops_surface", PASS, "metrics/docs surface is not publicly exposed"))

    web = probe("web")
    if web is None or web.status_code != 200:
        checks.append(Check("web_shell", FAIL, f"frontend not 200: {web.error or web.status_code if web else 'missing'}"))
    elif web.text and "user-scalable=no" in web.text:
        checks.append(Check("web_shell", FAIL, "frontend viewport disables zoom (WCAG 1.4.4 regression)"))
    else:
        checks.append(Check("web_shell", PASS, "frontend shell serves HTML and does not disable zoom"))

    return checks


def _get(client, url: str, headers: dict[str, str] | None = None) -> Probe:
    try:
        response = client.get(url, headers=headers or {}, timeout=20.0)
        try:
            body = response.json()
        except ValueError:
            body = None
        text = response.text if "text/html" in response.headers.get("content-type", "") else None
        return Probe(url, response.status_code, body, dict(response.headers), text=text)
    except Exception as exc:  # noqa: BLE001 - a failed probe is a finding, not a crash
        return Probe(url, None, None, {}, error=f"{type(exc).__name__}: {exc}")


def collect(api_base: str, web_base: str, origin: str | None) -> dict[str, Probe]:
    if httpx is None:  # pragma: no cover
        raise SystemExit("httpx is required: pip install -e './backend[dev]'")
    api = api_base.rstrip("/")
    with httpx.Client() as client:
        probes = {
            "live": _get(client, f"{api}/api/v1/health/live"),
            "ready": _get(client, f"{api}/api/v1/health/ready"),
            "qa_status": _get(client, f"{api}/api/v1/qa/status"),
            "voice_status": _get(client, f"{api}/api/v1/voice/status"),
            "auth_config": _get(client, f"{api}/api/v1/auth/config"),
            "metrics": _get(client, f"{api}/metrics"),
            "web": _get(client, web_base.rstrip("/") + "/"),
        }
        if origin:
            try:
                response = client.options(
                    f"{api}/api/v1/health/live",
                    headers={"Origin": origin, "Access-Control-Request-Method": "GET"},
                    timeout=20.0,
                )
                probes["cors"] = Probe(
                    f"{api}/api/v1/health/live (OPTIONS)", response.status_code, None, dict(response.headers)
                )
            except Exception as exc:  # noqa: BLE001
                probes["cors"] = Probe("cors", None, None, {}, error=f"{type(exc).__name__}: {exc}")
    return probes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only InfoTrust production preflight")
    parser.add_argument("--api-base", default="https://api.infotrust.ng")
    parser.add_argument("--web-base", default="https://infotrust.ng")
    parser.add_argument("--origin", default="https://infotrust.ng")
    parser.add_argument("--expected-commit", default=None,
                        help="Commit the deployment should run (e.g. $(git rev-parse origin/main))")
    parser.add_argument("--json-out", default=None)
    args = parser.parse_args(argv)

    probes = collect(args.api_base, args.web_base, args.origin)
    checks = evaluate(probes, expected_commit=args.expected_commit, expected_origin=args.origin)

    report = {
        "performed": "read-only GET/OPTIONS probes; no authentication, writes, deploys or configuration changes",
        "api_base": args.api_base,
        "web_base": args.web_base,
        "expected_commit": args.expected_commit,
        "checks": [asdict(check) for check in checks],
        "probes": {
            name: {
                "url": probe.url, "status_code": probe.status_code,
                "headers": {k: v for k, v in probe.headers.items()
                            if k.lower() in {"content-type", "access-control-allow-origin", "strict-transport-security"}},
                "error": probe.error,
            }
            for name, probe in probes.items()
        },
        "failures": [asdict(check) for check in checks if check.status == FAIL],
        "warnings": [asdict(check) for check in checks if check.status == WARN],
    }
    for check in checks:
        print(f"[{check.status:4}] {check.name}: {check.detail}")
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as handle:
            json.dump(report, handle, indent=2)
        print(f"\nReport written to {args.json_out}")
    print(f"\n{len(report['failures'])} failure(s), {len(report['warnings'])} warning(s)")
    return 1 if report["failures"] else 0


if __name__ == "__main__":
    sys.exit(main())
