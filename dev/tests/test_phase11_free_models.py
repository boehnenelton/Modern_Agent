# Domains: [global, python, testing]
"""
test_phase11_free_models.py | Free OpenRouter model puller: filter rules, fail-loud shapes, retry, atomic write, launcher exit codes (offline, recorded sample) | 10106 | 2026-11-21 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 9a3d5c18-7be2-4f40-a6c1-0d84e2b7f539
"""
import io
import json
import shutil
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path

PROJECT_ROOT_PATH = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT_PATH))
sys.dont_write_bytecode = True

from agent_core import lib_bejson_modern_agent_errors as errors  # noqa: E402
from agent_core.provider.lib_bejson_modern_agent_free_models import (  # noqa: E402
    extract_free_models, is_free_model, pull_free_models,
)

ARCH = {"input_modalities": ["text", "image"], "output_modalities": ["text"]}
SAMPLE = {"data": [
    {"id": "liquid/lfm-2.5-2.6b:free", "name": "LFM Free", "context_length": 32768, "created": 1700000000, "architecture": ARCH,
     "pricing": {"prompt": "0", "completion": "0"}, "supported_parameters": ["tools", "temperature"]},
    {"id": "openai/gpt-5", "name": "GPT-5", "context_length": 400000, "pricing": {"prompt": "0.000001", "completion": "0.00001"}},
    {"id": "openrouter/auto", "name": "Auto Router", "pricing": {"prompt": "-1", "completion": "-1"}},
    {"id": "acme/preview-model", "name": "Preview", "context_length": 8000, "pricing": {"prompt": "0", "completion": "0", "request": "0"}},
    {"id": "acme/free-with-request-fee", "name": "Fee", "pricing": {"prompt": "0", "completion": "0", "request": "0.01"}},
    {"id": "acme/no-pricing", "name": "None"},
    {"id": "x/weird:free", "name": "Weird", "pricing": {"prompt": "-1", "completion": "-1"}},
    {"id": "liquid/lfm-2.5-2.6b:free", "name": "Duplicate", "pricing": {"prompt": "0", "completion": "0"}},
    {"id": "acme/bad-price", "name": "Bad", "pricing": {"prompt": "abc", "completion": "0"}},
]}


def serve(payload):
    return lambda url, timeout: json.dumps(payload).encode("utf-8")


class FilterTests(unittest.TestCase):
    def test_free_rules(self):
        free_ids = [row[0] for row in extract_free_models(SAMPLE)]
        self.assertEqual(free_ids, ["acme/preview-model", "liquid/lfm-2.5-2.6b:free"])

    def test_routers_and_unknown_pricing_are_never_free(self):
        for record in SAMPLE["data"]:
            if record["id"] in ("openrouter/auto", "acme/no-pricing", "x/weird:free", "acme/bad-price", "openai/gpt-5", "acme/free-with-request-fee"):
                self.assertFalse(is_free_model(record), record["id"])

    def test_row_fields(self):
        row = next(r for r in extract_free_models(SAMPLE) if r[0].endswith(":free"))
        self.assertEqual(row, ["liquid/lfm-2.5-2.6b:free", "LFM Free", "liquid", 32768, "text,image", "text", "tools,temperature", True, 1700000000])

    def test_bad_shapes_fail_loudly(self):
        for payload in ({}, {"data": "x"}, [], {"data": [{"name": "no id"}]}, {"data": ["str"]}):
            with self.assertRaises(errors.AgentError) as raised:
                extract_free_models(payload)
            self.assertEqual(raised.exception.code, errors.E_AGENT_FREE_MODELS_BAD_RESPONSE)


class PullTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.out = self.tmp / "sub" / "free.105a.bejson"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_writes_valid_105a_document(self):
        result = pull_free_models(self.out, fetcher=serve(SAMPLE))
        self.assertEqual((result["free_count"], result["total_models"]), (2, 9))
        document = json.loads(self.out.read_text())
        self.assertEqual((document["Format"], document["Format_Version"], document["Free_Count"]), ("BEJSON", "105a", 2))
        self.assertTrue(all(len(row) == len(document["Fields"]) + 1 for row in document["Values"]))
        self.assertEqual(list(self.out.parent.glob("*.tmp")), [])

    def test_bad_json_and_bad_shape_write_nothing(self):
        for fetcher in (lambda u, t: b"<html>not json</html>", serve({"oops": 1})):
            with self.assertRaises(errors.AgentError) as raised:
                pull_free_models(self.out, fetcher=fetcher)
            self.assertEqual(raised.exception.code, errors.E_AGENT_FREE_MODELS_BAD_RESPONSE)
        self.assertFalse(self.out.exists())

    def test_failed_pull_keeps_the_previous_file(self):
        pull_free_models(self.out, fetcher=serve(SAMPLE))
        before = self.out.read_text()
        with self.assertRaises(errors.AgentError):
            pull_free_models(self.out, fetcher=serve({"data": [{"name": "x"}]}))
        self.assertEqual(self.out.read_text(), before)

    def test_transient_errors_retry_then_succeed(self):
        calls = []

        def flaky(url, timeout):
            calls.append(1)
            if len(calls) < 3:
                raise urllib.error.HTTPError(url, 503, "busy", {}, io.BytesIO(b""))
            return json.dumps(SAMPLE).encode()

        self.assertEqual(pull_free_models(self.out, fetcher=flaky, backoff_seconds=0)["free_count"], 2)
        self.assertEqual(len(calls), 3)

    def test_network_failure_exhausts_with_fetch_error(self):
        def down(url, timeout):
            raise urllib.error.URLError("no route")

        with self.assertRaises(errors.AgentError) as raised:
            pull_free_models(self.out, fetcher=down, backoff_seconds=0)
        self.assertEqual(raised.exception.code, errors.E_AGENT_FREE_MODELS_FETCH_FAILED)
        self.assertFalse(self.out.exists())

    def test_non_retryable_status_fails_at_once(self):
        calls = []

        def forbidden(url, timeout):
            calls.append(1)
            raise urllib.error.HTTPError(url, 404, "nf", {}, io.BytesIO(b""))

        with self.assertRaises(errors.AgentError) as raised:
            pull_free_models(self.out, fetcher=forbidden, backoff_seconds=0)
        self.assertEqual((raised.exception.code, len(calls)), (errors.E_AGENT_FREE_MODELS_FETCH_FAILED, 1))


class LauncherTests(unittest.TestCase):
    def test_flag_exit_codes_map_to_environment_and_schema(self):
        import run_agent
        from unittest import mock
        with mock.patch("agent_core.provider.lib_bejson_modern_agent_free_models.pull_free_models",
                        side_effect=errors.AgentError("down", errors.E_AGENT_FREE_MODELS_FETCH_FAILED)):
            self.assertEqual(run_agent.pull_free_models_command(), errors.EXIT_ENVIRONMENT_FAILURE)
        with mock.patch("agent_core.provider.lib_bejson_modern_agent_free_models.pull_free_models",
                        side_effect=errors.AgentError("bad", errors.E_AGENT_FREE_MODELS_BAD_RESPONSE)):
            self.assertEqual(run_agent.pull_free_models_command(), errors.EXIT_SCHEMA_VALIDATION_FAILURE)


if __name__ == "__main__":
    unittest.main()
