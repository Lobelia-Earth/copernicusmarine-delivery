from pydantic import BaseModel, Field

from copernicusmarine_delivery.context import ServiceContext, build_context
from copernicusmarine_delivery.core_functions.constants import (
    CHUNK_CONCURRENCY,
    DEFAULT_CHUNK_SIZE_MB,
    MAX_CONCURRENT_UPLOADS,
)
from copernicusmarine_delivery.core_functions.core_functions import (
    delete as _delete,
)
from copernicusmarine_delivery.core_functions.core_functions import (
    delivery as _delivery,
)
from copernicusmarine_delivery.core_functions.core_functions import (
    upload as _upload,
)
from copernicusmarine_delivery.core_functions.delivery import (
    TimeframeLiteral,
    get_deliveries,
)
from copernicusmarine_delivery.core_functions.domain import Delete as _Delete
from copernicusmarine_delivery.core_functions.domain import (
    ResponseDelete,
    ResponseDelivery,
    ResponseUpload,
)
from copernicusmarine_delivery.core_functions.domain import Upload as _Upload
from copernicusmarine_delivery.core_functions.utils import megabytes_to_bytes
from copernicusmarine_delivery.environment_variables import (
    COPERNICUSMARINE_SERVICE_PUSHING_ENTITY_ID,
)
from delivery_common.domain import Delivery as DeliveryModel


def _context(staging: bool, kwargs: dict) -> ServiceContext:
    return build_context(staging, kwargs.get("pushing_entity_id") or COPERNICUSMARINE_SERVICE_PUSHING_ENTITY_ID)


class Upload(_Upload):
    """Upload local files to a dataset.

    Build it, optionally `add` more files, then call `submit`.
    It can also be part of a `Delivery`.

    Args:
        files: Relative or absolute paths of local files.
            See :ref:`File paths and anchors <file-paths-and-anchors>`.
        anchor: Anchor used to turn the local paths into paths inside the dataset.
            See :ref:`File paths and anchors <file-paths-and-anchors>`.

    Example:
        >>> Upload(files=["data/file.nc"]).submit("product-id", "dataset-id")
    """

    def add(self, file: str) -> None:
        """Add a local file to upload.

        Args:
            file: Relative or absolute path of a local file.
        """
        super().add(file)

    def submit(
        self,
        product_id: str,
        dataset_id: str,
        anchor: str | None = None,
        raise_on_upload_error: bool = False,
        max_concurrent_uploads: int = MAX_CONCURRENT_UPLOADS,
        chunk_size_mb: int = DEFAULT_CHUNK_SIZE_MB,
        chunk_concurrency: int = CHUNK_CONCURRENCY,
        dry_run: bool = False,
        disable_progress_bar: bool = False,
        staging: bool = False,
        **kwargs,
    ) -> ResponseUpload:
        """Upload the files and publish them as a delivery.

        Args:
            product_id: ID of the product.
            dataset_id: ID of the dataset.
            anchor: Anchor used to turn the local paths into paths inside the dataset.
                See :ref:`File paths and anchors <file-paths-and-anchors>`.
            raise_on_upload_error: If True, stop and raise as soon as a file fails to upload.
                By default, failed files are skipped and reported in the result.
            max_concurrent_uploads: Number of files uploaded in parallel. Defaults to 5.
            chunk_size_mb: Size in MB of the chunks of multipart uploads. Defaults to 16.
            chunk_concurrency: Number of chunks per file uploaded in parallel. Defaults to 6.
            dry_run: Validate only. Nothing is uploaded, deleted or published.
                See :ref:`Dry run <python-dry-run>`.
            disable_progress_bar: Hide the upload progress bar.
            staging: Use the staging environment instead of production.
            **kwargs: Internal, for operators only.

        Returns:
            The result of the upload, as a `ResponseUpload`. Print it for a summary.

        Raises:
            ValueError: No files to upload.
            InvalidFilesError: Some files are invalid. Nothing is uploaded.
            InvalidDeliverySizeError: The upload exceeds the delivery limits.
            NoSuccessfulUploadsError: Every file failed to upload.
        """

        if not self.files:
            raise ValueError("No files added to upload.")
        response, _ = _upload(
            product_id=product_id,
            dataset_id=dataset_id,
            files=self.files,
            anchor=anchor,
            raise_on_upload_error=raise_on_upload_error,
            max_concurrent_uploads=max_concurrent_uploads,
            chunk_size_bytes=megabytes_to_bytes(chunk_size_mb),
            chunk_concurrency=chunk_concurrency,
            dry_run=dry_run,
            ctx=_context(staging, kwargs),
            disable_progress_bar=disable_progress_bar,
        )
        return response


class Delete(_Delete):
    """Delete files from a dataset.

    Build it, optionally `add` more files, then call `submit`.
    It can also be part of a `Delivery`.

    Args:
        files: Paths of the files inside the dataset, without ``product_id/dataset_id``,
            for example ``subfolder/file.nc``.
            See :ref:`File paths and anchors <file-paths-and-anchors>`.

    Example:
        >>> Delete(files=["subfolder/file.nc"]).submit("product-id", "dataset-id")
    """

    def add(self, file: str) -> None:
        """Add a file to delete.

        Args:
            file: Path of the file inside the dataset, for example ``subfolder/file.nc``.
        """
        super().add(file)

    def submit(
        self,
        product_id: str,
        dataset_id: str,
        dry_run: bool = False,
        staging: bool = False,
        **kwargs,
    ) -> ResponseDelete:
        """Delete the files and publish the deletion as a delivery.

        Args:
            product_id: ID of the product.
            dataset_id: ID of the dataset.
            dry_run: Validate only. Nothing is uploaded, deleted or published.
                See :ref:`Dry run <python-dry-run>`.
            staging: Use the staging environment instead of production.
            **kwargs: Internal, for operators only.

        Returns:
            The result of the delete, as a `ResponseDelete`. Print it for a summary.

        Raises:
            ValueError: No files to delete.
            InvalidFilesError: Some file paths are invalid. Nothing is deleted.
        """
        if not self.files:
            raise ValueError("No files added to delete.")
        response, _ = _delete(
            product_id=product_id,
            dataset_id=dataset_id,
            files=self.files,
            dry_run=dry_run,
            ctx=_context(staging, kwargs),
        )
        return response


class Delivery(BaseModel):
    """A set of `Upload` and `Delete` operations published together as one delivery to a dataset.

    The operations are performed in order. Build it, optionally `add` more operations,
    then call `submit`. To deliver in steps instead, use the `draft` module
    (see :doc:`Draft deliveries </draft-deliveries>`).

    Args:
        operations: `Upload` and `Delete` operations, performed in the order given.

    Example:
        >>> Delivery(operations=[Delete(files=["old.nc"]), Upload(files=["new.nc"])]).submit(
        ...     "product-id", "dataset-id"
        ... )
    """

    operations: list[Upload | Delete] = Field(default_factory=list)

    def add(self, operation: Upload | Delete) -> None:
        """Add an operation at the end of the delivery.

        Args:
            operation: An `Upload` or a `Delete`.
        """
        self.operations.append(operation)

    def submit(
        self,
        product_id: str,
        dataset_id: str,
        raise_on_upload_error: bool = False,
        max_concurrent_uploads: int = MAX_CONCURRENT_UPLOADS,
        chunk_size_mb: int = DEFAULT_CHUNK_SIZE_MB,
        chunk_concurrency: int = CHUNK_CONCURRENCY,
        dry_run: bool = False,
        disable_progress_bar: bool = False,
        staging: bool = False,
        **kwargs,
    ) -> ResponseDelivery:
        """Run the operations in order and publish them as one delivery.

        Args:
            product_id: ID of the product.
            dataset_id: ID of the dataset.
            raise_on_upload_error: If True, stop and raise as soon as a file fails to upload.
                By default, failed files are skipped and reported in the result.
            max_concurrent_uploads: Number of files uploaded in parallel. Defaults to 5.
            chunk_size_mb: Size in MB of the chunks of multipart uploads. Defaults to 16.
            chunk_concurrency: Number of chunks per file uploaded in parallel. Defaults to 6.
            dry_run: Validate only. Nothing is uploaded, deleted or published.
                See :ref:`Dry run <python-dry-run>`.
            disable_progress_bar: Hide the upload progress bar.
            staging: Use the staging environment instead of production.
            **kwargs: Internal, for operators only.

        Returns:
            The result of the delivery, as a `ResponseDelivery`. Print it for a summary.

        Raises:
            ValueError: No operations in the delivery.
            InvalidFilesError: Some files are invalid. Nothing is delivered.
            InvalidDeliverySizeError: The delivery exceeds the delivery limits.
            NoSuccessfulUploadsError: Every file of an upload failed to upload.
        """

        if not self.operations:
            raise ValueError("No operations added to delivery.")
        response, _ = _delivery(
            product_id=product_id,
            dataset_id=dataset_id,
            operations=self.operations,
            raise_on_upload_error=raise_on_upload_error,
            max_concurrent_uploads=max_concurrent_uploads,
            chunk_size_bytes=megabytes_to_bytes(chunk_size_mb),
            chunk_concurrency=chunk_concurrency,
            dry_run=dry_run,
            ctx=_context(staging, kwargs),
            disable_progress_bar=disable_progress_bar,
        )
        return response


def delivery_status(delivery_id: str, staging: bool = False, **kwargs) -> DeliveryModel:
    """Get a delivery, with its status and operations.

    Args:
        delivery_id: ID of the delivery.
        staging: Use the staging environment instead of production.
        **kwargs: Internal, for operators only.

    Returns:
        The delivery, as a `DeliveryModel`. Its `DeliveryModel.status` is a `DeliveryStatus`.
        Print it for a summary.

    Raises:
        ValueError: No delivery with this ID.
    """
    delivery = get_deliveries(
        delivery_id=delivery_id,
        ctx=_context(staging, kwargs),
    )
    if not delivery:
        raise ValueError(f"Delivery with id {delivery_id} not found.")

    return delivery[0]


def list_deliveries(timeframe: TimeframeLiteral = "mo", staging: bool = False, **kwargs) -> list[DeliveryModel]:
    """List the deliveries of your pushing entity created within a timeframe.

    Args:
        timeframe: How far back to look, a `TimeframeLiteral`. Defaults to ``"mo"``.
            ``"s"`` last second, ``"m"`` last minute, ``"h"`` last hour, ``"d"`` last day,
            ``"w"`` last week, ``"mo"`` last 30 days, ``"y"`` last 365 days, ``"all"`` no limit.
        staging: Use the staging environment instead of production.
        **kwargs: Internal, for operators only.

    Returns:
        The deliveries, as `DeliveryModel` objects, oldest first.
    """
    return get_deliveries(ctx=_context(staging, kwargs), timeframe=timeframe)
