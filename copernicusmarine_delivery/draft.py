"""Build a delivery in steps: `create` an empty draft, `extend` it with operations, `publish` it.

Nothing is published until `publish`. A draft is identified by its delivery ID,
which is all that is needed to extend or publish it.
See :doc:`Draft deliveries </draft-deliveries>`.
"""

from copernicusmarine_delivery.core_functions.constants import (
    CHUNK_CONCURRENCY,
    DEFAULT_CHUNK_SIZE_MB,
    MAX_CONCURRENT_UPLOADS,
)
from copernicusmarine_delivery.core_functions.core_functions import (
    create_draft as _create_draft,
)
from copernicusmarine_delivery.core_functions.core_functions import (
    extend_draft as _extend_draft,
)
from copernicusmarine_delivery.core_functions.core_functions import (
    publish_draft as _publish_draft,
)
from copernicusmarine_delivery.core_functions.domain import ResponseDelivery
from copernicusmarine_delivery.core_functions.utils import megabytes_to_bytes
from copernicusmarine_delivery.python_interface import Delete, Upload, _context
from delivery_common.domain import Delivery as DeliveryModel


def create(product_id: str, dataset_id: str, dry_run: bool = False, staging: bool = False, **kwargs) -> str:
    """Create an empty draft for the dataset. Nothing is uploaded and nothing is published.

    See :ref:`Create a draft <draft-create>`.

    Args:
        product_id: ID of the product.
        dataset_id: ID of the dataset.
        dry_run: Validate only. The draft is not saved. See :ref:`Dry run <python-dry-run>`.
        staging: Use the staging environment instead of production.
        **kwargs: Internal, for operators only.

    Returns:
        The delivery ID of the draft. Keep it: `extend` and `publish` need it.
    """
    draft = _create_draft(
        product_id=product_id,
        dataset_id=dataset_id,
        dry_run=dry_run,
        ctx=_context(staging, kwargs),
    )
    return draft.delivery_id


def extend(
    delivery_id: str,
    operations: list[Upload | Delete],
    raise_on_upload_error: bool = False,
    max_concurrent_uploads: int = MAX_CONCURRENT_UPLOADS,
    chunk_size_mb: int = DEFAULT_CHUNK_SIZE_MB,
    chunk_concurrency: int = CHUNK_CONCURRENCY,
    dry_run: bool = False,
    disable_progress_bar: bool = False,
    staging: bool = False,
    **kwargs,
) -> ResponseDelivery:
    """Upload the operations and append them to the draft. Nothing is published.

    The product and the dataset are the ones of the draft.
    See :ref:`Extend a draft <draft-extend>`.

    Args:
        delivery_id: ID of the draft, from `create`.
        operations: `Upload` and `Delete` operations to append, in order.
        raise_on_upload_error: If True, stop and raise as soon as a file fails to upload.
            By default, failed files are skipped and reported in the result.
        max_concurrent_uploads: Number of files uploaded in parallel. Defaults to 5.
        chunk_size_mb: Size in MB of the chunks of multipart uploads. Defaults to 16.
        chunk_concurrency: Number of chunks per file uploaded in parallel. Defaults to 6.
        dry_run: Validate only. Nothing is uploaded and the draft is not changed.
            See :ref:`Dry run <python-dry-run>`.
        disable_progress_bar: Hide the upload progress bar.
        staging: Use the staging environment instead of production.
        **kwargs: Internal, for operators only.

    Returns:
        The result of the extension, as a `ResponseDelivery`. Print it for a summary.

    Raises:
        ValueError: No operations.
        DraftDeliveryNotFoundError: The draft is not found, for example because it is
            already published.
    """
    if not operations:
        raise ValueError("No operations to add to the draft.")
    response, _ = _extend_draft(
        ctx=_context(staging, kwargs),
        delivery_id=delivery_id,
        operations=operations,
        raise_on_upload_error=raise_on_upload_error,
        max_concurrent_uploads=max_concurrent_uploads,
        chunk_size_bytes=megabytes_to_bytes(chunk_size_mb),
        chunk_concurrency=chunk_concurrency,
        dry_run=dry_run,
        disable_progress_bar=disable_progress_bar,
    )
    return response


def publish(delivery_id: str, dry_run: bool = False, staging: bool = False, **kwargs) -> DeliveryModel:
    """Publish the draft as it is saved.

    See :ref:`Publish a draft <draft-publish>`.

    Args:
        delivery_id: ID of the draft, from `create`.
        dry_run: Validate only. The draft is not published.
            See :ref:`Dry run <python-dry-run>`.
        staging: Use the staging environment instead of production.
        **kwargs: Internal, for operators only.

    Returns:
        The published delivery, as a `DeliveryModel`. Print it for a summary.

    Raises:
        DraftDeliveryNotFoundError: The draft is not found, for example because it is
            already published.
    """
    return _publish_draft(
        delivery_id=delivery_id,
        dry_run=dry_run,
        ctx=_context(staging, kwargs),
    )
