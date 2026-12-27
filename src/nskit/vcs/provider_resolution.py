"""Resolve a configured VCS provider without importing repository models."""
import os
from typing import Any, Optional

from dotenv import dotenv_values
from pydantic import ValidationError

from nskit._logging import logger_factory


logger = logger_factory.get_logger(__name__)
PROVIDER_ENV_VAR = 'NSKIT_VCS_CODEBASE_VCS_PROVIDER'


def provider_name_from_env() -> Optional[str]:
    """Read the explicit provider name from the environment or ``.env``."""
    return os.environ.get(PROVIDER_ENV_VAR) or dotenv_values('.env').get(PROVIDER_ENV_VAR)


def resolve_provider(provider_enum: Any, value: Optional[Any] = None):
    """Resolve a provider enum member from an explicit value or configuration.

    Explicit values are validated directly. Without an explicit value, exactly
    one provider must be configured; an ambiguous environment is an error.
    """
    configured = {}
    if value is None:
        for provider in provider_enum:
            logger.debug(f'Trying {provider.value}, checking whether it is configured.')
            try:
                extension = provider.extension
                if extension is None:
                    raise ValueError('Extension not found')
                provider_settings = extension()
            except (ImportError, ValueError, ValidationError):
                logger.info(f'{provider.value} Not Configured.')
                continue
            if provider_settings.is_configured():
                logger.info(f'{provider.value} Configured.')
                configured[provider] = provider_settings
            else:
                logger.info(f'{provider.value} Not Configured.')
        if not configured:
            raise ValueError(
                'No VCS provider is configured. Set the provider settings or '
                f'{PROVIDER_ENV_VAR}.'
            )
        if len(configured) > 1:
            names = ', '.join(sorted(provider.value for provider in configured))
            raise ValueError(
                f'Multiple VCS providers are configured ({names}). '
                f'Set {PROVIDER_ENV_VAR} to choose one explicitly.'
            )
        return next(iter(configured))

    provider = provider_enum(value)
    try:
        extension = provider.extension
        if extension is None:
            raise ValueError('Extension Not Found')
        provider_settings = extension()
    except (ImportError, ValueError, ValidationError) as e:
        raise ValueError(f'{provider.value} is not configured: {e}') from e
    if not provider_settings.is_configured():
        raise ValueError(
            f'{provider.value} is not configured. Provide its required settings '
            'before selecting it.'
        )
    return provider
