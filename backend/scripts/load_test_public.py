#!/usr/bin/env python3
"""Read-only load test for public InfoTrust endpoints.

GET-only. Never calls POST /api/v1/qa/ask, auth, review, admin or voice routes.
Remote hosts require --allow-remote; defaults to localhost.
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

DEFAULT_ENDPOINTS = (
    "/api/v1/health/live",
    "/api/v1/health/ready",
    "/api/v1/qa/status",
    "/api/v1/feed?limit=20",
)
USER_AGENT = "InfoTrust-public-load-test/1.0"


def percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * fraction
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    weight = position - low
    return ordered[low] * (1 - weight) + ordered[high] * weight


def is_loopback_host(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def validate_base_url(base_url: str, allow_remote: bool) -> str:
    parsed = urlsplit(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("base URL must be an absolute http(s) URL")
    if parsed.query or parsed.fragment:
        raise ValueError("base URL must not contain a query string or fragment")
    if not allow_remote and not is_loopback_host(parsed.hostname or ""):
        raise ValueError("remote hosts require --allow-remote")
    return base_url.rstrip("/")


def validate_endpoint(endpoint: str) -> str:
    if not endpoint.startswith("/") or endpoint.startswith("//"):
        raise ValueError("endpoint must be a path beginning with a single '/'")
    return endpoint


def request_once(url: str, timeout: float) -> tuple[int | None, float, str | None]:
    request = Request(
        url,
        method="GET",
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    started = time.perf_counter()
    try:
        with urlopen(request, timeout=timeout) as response:
            response.read()
            status = response.status
    except HTTPError as error:
        status = error.code
        error.close()
    except (URLError, TimeoutError, OSError) as error:
        return None, (time.perf_counter() - started) * 1000, type(error).__name__
    return status, (time.perf_counter() - started) * 1000, None


def run_endpoint(
    base_url: str,
    endpoint: str,
    count: int,
    concurrency: int,
    timeout: float,
    warmup: bool,
) -> dict[str, Any]:
    url = f"{base_url}{endpoint}"
    warmup_result = None
    if warmup:
        status, latency_ms, error = request_once(url, timeout)
        warmup_result = {
            "status": status,
            "ms": round(latency_ms, 2),
            "error": error,
        }

    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        results = list(
            pool.map(lambda _: request_once(url, timeout), range(count))
        )
    wall_seconds = time.perf_counter() - started

    statuses: dict[str, int] = {}
    latencies: list[float] = []
    errors: dict[str, int] = {}
    for status, latency_ms, error in results:
        if error is not None:
            errors[error] = errors.get(error, 0) + 1
            continue
        assert status is not None
        statuses[str(status)] = statuses.get(str(status), 0) + 1
        latencies.append(latency_ms)

    failures = sum(errors.values()) + sum(
        total for code, total in statuses.items() if not code.startswith(("2", "3"))
    )
    return {
        "endpoint": endpoint,
        "warmup": warmup_result,
        "count": count,
        "ok": len(latencies) - sum(
            total for code, total in statuses.items() if not code.startswith(("2", "3"))
        ),
        "failures": failures,
        "status_counts": statuses,
        "errors": errors,
        "rps": round(count / wall_seconds, 2) if wall_seconds > 0 else None,
        "wall_seconds": round(wall_seconds, 3),
        "p50_ms": round(percentile(latencies, 0.50), 2) if latencies else None,
        "p95_ms": round(percentile(latencies, 0.95), 2) if latencies else None,
        "p99_ms": round(percentile(latencies, 0.99), 2) if latencies else None,
        "max_ms": round(max(latencies), 2) if latencies else None,
        "mean_ms": round(statistics.fmean(latencies), 2) if latencies else None,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="GET-only load test for public InfoTrust endpoints."
    )
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument(
        "--endpoint",
        action="append",
        dest="endpoints",
        help="Endpoint path to test; repeat to test multiple paths.",
    )
    parser.add_argument("--count", type=int, default=20)
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--timeout", type=float, default=20.0)
    parser.add_argument("--no-warmup", action="store_true")
    parser.add_argument("--allow-remote", action="store_true")
    parser.add_argument("--json-out", type=Path)
    args = parser.parse_args(argv)
    if args.count < 1:
        parser.error("--count must be at least 1")
    if args.concurrency < 1:
        parser.error("--concurrency must be at least 1")
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        base_url = validate_base_url(args.base_url, args.allow_remote)
        endpoints = [
            validate_endpoint(endpoint)
            for endpoint in (args.endpoints or list(DEFAULT_ENDPOINTS))
        ]
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    results = []
    for endpoint in endpoints:
        result = run_endpoint(
            base_url,
            endpoint,
            args.count,
            args.concurrency,
            args.timeout,
            warmup=not args.no_warmup,
        )
        results.append(result)
        print(
            f"{endpoint}: ok={result['ok']}/{result['count']} "
            f"failures={result['failures']} rps={result['rps']} "
            f"p50={result['p50_ms']}ms p95={result['p95_ms']}ms "
            f"p99={result['p99_ms']}ms max={result['max_ms']}ms"
        )
        if result["warmup"] is not None:
            print(
                f"  warmup: status={result['warmup']['status']} "
                f"ms={result['warmup']['ms']} error={result['warmup']['error']}"
            )
        if result["errors"]:
            print(f"  errors: {result['errors']}")

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "base_url": base_url,
        "count_per_endpoint": args.count,
        "concurrency": args.concurrency,
        "timeout_seconds": args.timeout,
        "endpoints": results,
    }
    if args.json_out:
        args.json_out.write_text(json.dumps(report, indent=2) + "\n")
    return 0 if all(result["failures"] == 0 for result in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
