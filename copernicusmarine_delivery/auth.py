from __future__ import annotations

import time
from typing import TYPE_CHECKING

from copernicusmarine_delivery.core_functions.domain import (
    GetConfigResponse,
    GetPushingEntityConfigResponse,
)
from copernicusmarine_delivery.environment_variables import (
    get_copernicusmarine_credentials,
)
from copernicusmarine_delivery.http_client import AuthHttpClient
from copernicusmarine_delivery.logger import logger
from delivery_common.domain import InvalidDeliveryIdsError

if TYPE_CHECKING:
    import requests

    from copernicusmarine_delivery.context import ServiceContext

_token_cache: dict = {}

OIDC_DISCOVERY_URL = "https://{oidc_provider_url}/.well-known/openid-configuration"


class AuthenticationError(Exception):
    """Raised when authentication fails, for example because of wrong credentials.

    See :doc:`Credentials </credentials>`.
    """


def _keycloak_error_message(response: requests.Response) -> str:
    """Keycloak explains the failure in the body, e.g. `Invalid user credentials`."""
    try:
        reason = response.json().get("error_description")
    except ValueError:
        reason = None
    return (
        f"Could not get a token from {response.url} "
        f"(HTTP {response.status_code}): {reason or 'no details provided'}. "
        "Please check your COPERNICUSMARINE_SERVICE_USERNAME and "
        "COPERNICUSMARINE_SERVICE_PASSWORD."
    )


def fetch_keycloak_token(ctx: ServiceContext) -> str:
    """Gets the Keycloak token necessary to operate with OPDV using username nd password.
    Small cache built to reuse token whenever possible"""
    config = ctx.config
    now = time.time()
    if _token_cache.get("access_token") and now < _token_cache["access_expires_at"] - 30:
        logger.debug("Keycloak Token -> Reusing from cache")
        return _token_cache["access_token"]
    with AuthHttpClient() as http_client:
        discovery_response = http_client.get(
            OIDC_DISCOVERY_URL.format(oidc_provider_url=config.oidc_config.oidc_provider_url)
        )
        discovery_response.raise_for_status()

        token_endpoint = discovery_response.json()["token_endpoint"]

        if _token_cache.get("refresh_token") and now < _token_cache["refresh_expires_at"] - 30:
            logger.debug("Keycloak Token -> Fetching from refresh token")
            data = {
                "grant_type": "refresh_token",
                "client_id": config.oidc_config.oidc_client_id,
                "refresh_token": _token_cache["refresh_token"],
            }
        else:
            logger.debug("Keycloak Token -> Fetching new access token")
            username, password = get_copernicusmarine_credentials()
            data = {
                "grant_type": config.oidc_config.grant_type,
                "client_id": config.oidc_config.oidc_client_id,
                "username": username,
                "password": password,
                "scope": config.oidc_config.scope,
            }
        token_response = http_client.post(token_endpoint, data=data)
        if token_response.status_code >= 400:
            raise AuthenticationError(_keycloak_error_message(token_response))
    token_response_json = token_response.json()
    _token_cache.update(
        access_token=token_response_json["access_token"],
        access_expires_at=now + token_response_json["expires_in"],
        refresh_token=token_response_json["refresh_token"],
        refresh_expires_at=now + token_response_json["refresh_expires_in"],
    )
    return token_response_json["access_token"]


def get_config(ingestion_service_url: str) -> GetConfigResponse:
    with AuthHttpClient() as http_client:
        config_response = http_client.get(f"{ingestion_service_url}/.well-known/config")
        config_response.raise_for_status()
    return GetConfigResponse.model_validate_json(config_response.content)


def get_pushing_entity_config(ctx: ServiceContext, product_id: str, dataset_id: str) -> GetPushingEntityConfigResponse:
    params = {"product_id": product_id, "dataset_id": dataset_id}
    if ctx.on_behalf_of:
        params["on_behalf_of"] = ctx.on_behalf_of
    with AuthHttpClient() as http_client:
        pushing_entity_config_response = http_client.get(
            f"{ctx.ingestion_service_url}/.well-known/pushing-entity-config",
            params=params,
            headers={"Authorization": f"Bearer {fetch_keycloak_token(ctx)}"},
        )
        if pushing_entity_config_response.status_code == 404:
            try:
                detail = pushing_entity_config_response.json()["detail"]
            except (ValueError, KeyError):
                pushing_entity_config_response.raise_for_status()
            else:
                raise InvalidDeliveryIdsError(detail)
        pushing_entity_config_response.raise_for_status()
    return GetPushingEntityConfigResponse.model_validate_json(pushing_entity_config_response.content)
