from __future__ import annotations

from datetime import datetime, timedelta, timezone
from random import randint
from typing import TYPE_CHECKING, Literal

from copernicusmarine_delivery.auth import fetch_keycloak_token
from copernicusmarine_delivery.core_functions.domain import PutDraftDeliveryRequest
from copernicusmarine_delivery.core_functions.exceptions import DraftDeliveryNotFoundError
from copernicusmarine_delivery.http_client import http_client
from copernicusmarine_delivery.logger import logger
from delivery_common.domain import Delivery, Operation, datetime_to_iso_format

if TYPE_CHECKING:
    from copernicusmarine_delivery.context import ServiceContext

TIMEFRAME_MAPPING = {
    "s": timedelta(seconds=1),
    "m": timedelta(minutes=1),
    "h": timedelta(hours=1),
    "d": timedelta(days=1),
    "w": timedelta(weeks=1),
    "mo": timedelta(days=30),
    "y": timedelta(days=365),
}

TimeframeLiteral = Literal["s", "m", "h", "d", "w", "mo", "y", "all"]
"""How far back `list_deliveries` looks.

``"s"`` last second, ``"m"`` last minute, ``"h"`` last hour, ``"d"`` last day,
``"w"`` last week, ``"mo"`` last 30 days, ``"y"`` last 365 days, ``"all"`` no limit.
"""


def create_delivery(
    pushing_entity_id: str,
    product_id: str,
    dataset_id: str,
    operations: list[Operation],
    delivery_id: str,
) -> Delivery:
    return Delivery(
        delivery_id=delivery_id,
        pushing_entity_id=pushing_entity_id,
        product_id=product_id,
        dataset_id=dataset_id,
        operations=operations,
    )


def create_delivery_id(product_id: str) -> str:
    timestamp_format = "%Y%m%dT%H%M%S"
    iso_timestamp_with_seconds = datetime.now().strftime(timestamp_format)
    random_number = randint(1000, 9999)
    return f"{iso_timestamp_with_seconds}-{product_id}-{random_number}"


def load_draft(
    ctx: ServiceContext,
    delivery_id: str,
) -> Delivery:
    params = {"delivery_id": delivery_id, "is_draft": "true"}
    if ctx.on_behalf_of:
        params["on_behalf_of"] = ctx.on_behalf_of
    response = http_client.get(
        f"{ctx.ingestion_service_url}/delivery",
        headers={"Authorization": f"Bearer {fetch_keycloak_token(ctx)}"},
        params=params,
    )
    response.raise_for_status()
    drafts = [draft for draft in response.json()["deliveries"]]
    if not drafts:
        raise DraftDeliveryNotFoundError(
            f"No draft delivery '{delivery_id}' found. It may be already published, "
            "expired or belong to another pushing entity."
        )
    assert drafts[0]["delivery_id"] == delivery_id, (
        "Something went wrong and the wrong draft has been returned "
        f"(wrong draft delivery ID: {drafts[0]['delivery_id']}, "
        f"requested draft delivery ID: {delivery_id}. Please contact user support"
    )
    draft = Delivery(**drafts[0])
    return draft


def create_and_upload_delivery(
    pushing_entity_id: str,
    product_id: str,
    dataset_id: str,
    operations: list[Operation],
    dry_run: bool,
    delivery_id: str,
    publish: bool,
    ctx: ServiceContext,
    draft_delivery: Delivery | None = None,
) -> Delivery:
    """
    Build the delivery (on top of ``draft_delivery`` if continuing one) and send it:
    with PUT /delivery if not ``publish`` (creates the draft or appends ``operations`` to it; only the new operations
    are sent), else with POST /delivery (publishes it, with all the operations).
    When publishing a draft, the body carries ``status: draft`` so the server removes the draft.
    ``draft_delivery`` is not modified: the returned delivery is a copy with the new operations appended.
    """
    if draft_delivery:
        delivery = draft_delivery.model_copy(deep=True)
        delivery.operations.extend(operations)
    else:
        delivery = create_delivery(
            pushing_entity_id=pushing_entity_id,
            product_id=product_id,
            dataset_id=dataset_id,
            operations=operations,
            delivery_id=delivery_id,
        )

    if dry_run:
        return delivery

    if publish:
        logger.debug(f"POSTing delivery to ingestion service at {ctx.ingestion_service_url}/delivery")
        response = http_client.post(
            f"{ctx.ingestion_service_url}/delivery",
            json=delivery.model_dump(by_alias=True),
            headers={"Authorization": f"Bearer {fetch_keycloak_token(ctx)}"},
        )
    else:
        logger.debug(f"PUTting draft delivery to ingestion service at {ctx.ingestion_service_url}/delivery")
        response = http_client.put(
            f"{ctx.ingestion_service_url}/delivery",
            json=PutDraftDeliveryRequest.from_delivery(delivery=delivery, new_operations=operations).model_dump(
                by_alias=True
            ),
            headers={"Authorization": f"Bearer {fetch_keycloak_token(ctx)}"},
        )
    response.raise_for_status()
    if not publish:
        logger.info(
            f"Delivery '{delivery_id}' saved as DRAFT, NOT published. Add more with the `extend-draft` command and passing "
            f"`--delivery-id {delivery_id}`, publish with `publish-draft --delivery-id {delivery_id}`."
        )
    return delivery


def get_deliveries(
    ctx: ServiceContext,
    delivery_id: str | None = None,
    timeframe: TimeframeLiteral | None = None,
) -> list[Delivery]:
    params = {}
    if delivery_id:
        params["delivery_id"] = delivery_id
    if timeframe and (create_after := _timeframe_to_created_after(timeframe)):
        params["created_after"] = create_after
    if ctx.on_behalf_of:
        params["on_behalf_of"] = ctx.on_behalf_of

    response = http_client.get(
        f"{ctx.ingestion_service_url}/delivery",
        headers={"Authorization": f"Bearer {fetch_keycloak_token(ctx)}"},
        params=params,
    )
    response.raise_for_status()

    return sorted(
        [Delivery(**delivery_data) for delivery_data in response.json()["deliveries"]],
        key=lambda d: d.delivery_id,
        reverse=False,
    )


def _timeframe_to_created_after(timeframe: TimeframeLiteral) -> str | None:
    now = datetime.now(tz=timezone.utc)
    if timeframe == "all":
        return None
    elif timeframe in TIMEFRAME_MAPPING:
        created_after = now - TIMEFRAME_MAPPING[timeframe]
    else:
        raise ValueError(
            f"Unsupported timeframe: {timeframe}. Available options are: {list(TIMEFRAME_MAPPING.keys()) + ['all']}"
        )
    return datetime_to_iso_format(created_after)
