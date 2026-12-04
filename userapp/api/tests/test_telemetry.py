"""When OpenTelemetry export is switched on. No collector is needed: only the
decision is tested, not the export."""

import pytest

from userapp import telemetry


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    monkeypatch.delenv("OTEL_SDK_DISABLED", raising=False)
    return monkeypatch


def test_off_without_an_endpoint():
    assert not telemetry.telemetry_configured()


def test_on_with_an_endpoint(clean_env):
    clean_env.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4318")
    assert telemetry.telemetry_configured()


@pytest.mark.parametrize("value", ["true", "TRUE", " True "])
def test_sdk_disabled_wins_over_the_endpoint(clean_env, value):
    clean_env.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4318")
    clean_env.setenv("OTEL_SDK_DISABLED", value)
    assert not telemetry.telemetry_configured()


@pytest.mark.parametrize("value", ["false", "", "0"])
def test_anything_but_true_leaves_it_on(clean_env, value):
    clean_env.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4318")
    clean_env.setenv("OTEL_SDK_DISABLED", value)
    assert telemetry.telemetry_configured()


def test_setup_does_nothing_when_disabled(clean_env):
    clean_env.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4318")
    clean_env.setenv("OTEL_SDK_DISABLED", "true")
    telemetry.setup_telemetry(app=None)  # would fail on a None app if it got past the check
    assert not telemetry.telemetry_enabled()
