import pytest

from apps.core.monitoring import configure_sentry


def test_sentry_is_not_initialized_without_dsn(monkeypatch):
    def unexpected_init(**kwargs):
        pytest.fail("Sentry must not initialize without a DSN.")

    monkeypatch.setattr("sentry_sdk.init", unexpected_init)

    assert configure_sentry("", "test", 0) is False


def test_sentry_uses_environment_and_privacy_safe_integrations(monkeypatch):
    calls = []
    monkeypatch.setattr("sentry_sdk.init", lambda **kwargs: calls.append(kwargs))

    assert configure_sentry("https://public@example.invalid/1", "staging", 0.1) is True
    assert len(calls) == 1
    assert calls[0]["environment"] == "staging"
    assert calls[0]["send_default_pii"] is False
    assert calls[0]["traces_sample_rate"] == 0.1
    assert {type(integration).__name__ for integration in calls[0]["integrations"]} == {
        "DjangoIntegration",
        "CeleryIntegration",
    }


@pytest.mark.parametrize("sample_rate", [-0.1, 1.1])
def test_sentry_rejects_invalid_trace_sample_rate(sample_rate):
    with pytest.raises(ValueError, match="between 0 and 1"):
        configure_sentry("https://public@example.invalid/1", "staging", sample_rate)
