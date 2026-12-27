def configure_sentry(dsn: str, environment: str, traces_sample_rate: float) -> bool:
    if not dsn:
        return False
    if not 0 <= traces_sample_rate <= 1:
        raise ValueError("SENTRY_TRACES_SAMPLE_RATE must be between 0 and 1.")

    import sentry_sdk
    from sentry_sdk.integrations.celery import CeleryIntegration
    from sentry_sdk.integrations.django import DjangoIntegration

    sentry_sdk.init(
        dsn=dsn,
        environment=environment,
        integrations=[DjangoIntegration(), CeleryIntegration()],
        send_default_pii=False,
        traces_sample_rate=traces_sample_rate,
    )
    return True
