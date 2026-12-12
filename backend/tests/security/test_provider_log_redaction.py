import io
import json
import logging

import pytest

from app.core.logging import JSONFormatter, protect_provider_logs


@pytest.mark.parametrize("formatter", [JSONFormatter(), logging.Formatter("%(message)s")])
def test_api_and_worker_formatter_redact_after_exception_rendering(formatter):
    stream = io.StringIO()
    logger = logging.Logger("provider-log-test")
    handler = logging.StreamHandler(stream)
    handler.setFormatter(formatter)
    logger.addHandler(handler)
    marker = "unit-test-provider-credential"
    protect_provider_logs(logger, (marker, ""))
    try:
        raise RuntimeError("https://provider.invalid/model?key=legacy-secret&status=429")
    except RuntimeError:
        logger.exception("upstream rejected credential %s", marker)
    output = stream.getvalue()
    assert marker not in output and "legacy-secret" not in output
    assert "upstream rejected" in output and "status=429" in output
    if isinstance(formatter, JSONFormatter):
        assert "RuntimeError" in json.loads(output)["exception"]


def test_redacting_quoted_url_and_line_break_preserves_json():
    stream = io.StringIO()
    logger = logging.Logger("provider-log-json")
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JSONFormatter())
    logger.addHandler(handler)
    protect_provider_logs(logger, ())
    logger.warning('URL "https://example.invalid/?key=legacy"\n?key=other\nnext line')
    assert json.loads(stream.getvalue())["message"] == (
        'URL "https://example.invalid/?key=[REDACTED]"\n?key=[REDACTED]\nnext line'
    )


def test_strict_gemini_failure_hides_transport_traceback():
    import traceback

    import httpx
    from app.integrations.gemini.adapter import GeminiAdapter, GeminiConfig, GeminiError
    from tests.integration.test_ai_adapters import assessment_input

    def fail(request):
        raise httpx.ConnectError("synthetic-transport-marker", request=request)

    config = GeminiConfig(api_key="unit-only", mock_mode=False, fallback_on_error=False, max_retries=0)
    with httpx.Client(transport=httpx.MockTransport(fail)) as client:
        with pytest.raises(GeminiError) as error:
            GeminiAdapter(config, client).assess(assessment_input())
    assert "synthetic-transport-marker" not in "".join(traceback.format_exception(error.value))
