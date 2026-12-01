import os
from datetime import datetime, timezone
from enum import Enum, StrEnum
from pathlib import Path
from typing import Annotated, Any, Generic, TypeVar, Union

import yaml
from pydantic import BaseModel, Discriminator, Field, Tag, field_validator
from typing_extensions import TypeAliasType

##############
# Utils
##############


def now_in_utc_isoformat() -> str:
    """Returns the current time in UTC in ISO 8601 format."""
    return datetime_to_iso_format(datetime.now(timezone.utc))


def datetime_to_iso_format(dt: datetime) -> str:
    """Converts a datetime object to ISO 8601. Assumes the datetime is in UTC."""
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


#############


T = TypeVar("T")


class Product(BaseModel):
    product_id: str = Field(..., alias="name")
    datasets: list[str]


class PushingEntity(BaseModel):
    name: str
    bucket: str
    products: list[Product]


class InvalidDeliveryIdsError(Exception):
    """Raised when the product ID or dataset ID is not one your pushing entity can deliver to."""

    def __init__(self, message: str):
        super().__init__(message)


class PushingEntities(BaseModel):
    pushing_entities: list[PushingEntity] = Field(..., alias="pushing-entities")
    _by_product_and_dataset_id: dict[tuple[str, str], PushingEntity]

    def model_post_init(self, __context: Any) -> None:
        self._by_product_and_dataset_id = {
            (product.product_id, dataset_id): pushing_entity
            for pushing_entity in self.pushing_entities
            for product in pushing_entity.products
            for dataset_id in product.datasets
        }

    @classmethod
    def from_stream(cls, bytes: bytes) -> "PushingEntities":
        data = yaml.safe_load(bytes)
        return cls(**data)

    @classmethod
    def from_file(cls, path: Path) -> "PushingEntities":
        if not path.is_file():
            raise FileNotFoundError(f"Could not open file in given path: {path}")
        with open(path) as input_config_file:
            data = yaml.safe_load(input_config_file)
        return cls(**data)

    def filter(self, candidates: list[str]) -> list[str]:
        return list(set(pu.name for pu in self.pushing_entities) & set(candidates))

    def resolve(self, product_id: str, dataset_id: str) -> PushingEntity:
        """Return the pushing entity that owns the (product_id, dataset_id) pair."""
        try:
            return self._by_product_and_dataset_id[(product_id, dataset_id)]
        except KeyError:
            raise InvalidDeliveryIdsError(
                f"No pushing entity found for product_id '{product_id}' and dataset_id '{dataset_id}'."
            )


FORBIDDEN_KEY_SUFFIX_PATTERNS = ("../", "//", ":/")


def raise_on_wrong_key_suffix(key_suffix: str) -> None:
    if os.path.isabs(key_suffix):
        raise ValueError(f"Invalid key_suffix '{key_suffix}': it must be a relative path.")
    for pattern in FORBIDDEN_KEY_SUFFIX_PATTERNS:
        if pattern in key_suffix:
            raise ValueError(f"Invalid key_suffix '{key_suffix}': it must not contain '{pattern}'.")


class DeliveryStatus(StrEnum):
    """Status of a delivery in the ingestion system.

    - ``draft``: created or extended, not published yet.
    - ``pending``: submitted, not validated yet.
    - ``validated``: validated, the files have not reached the Marine Data Store yet.
    - ``published``: all the files have reached the Marine Data Store.
    - ``partially-failed``: only some operations succeeded. Check the error messages.
    - ``failed``: something went wrong, for example the validation did not pass.

    See :ref:`Delivery status <delivery-status>`.
    """

    pending = "pending"
    """Submitted, not validated yet."""
    validated = "validated"
    """Validated. The files have not reached the Marine Data Store yet."""
    failed = "failed"
    """Something went wrong, for example the validation did not pass. Check `DeliveryModel.error_message`."""
    published = "published"
    """All the files have reached the Marine Data Store."""
    partially_failed = "partially-failed"
    """Only some of the operations succeeded. Check the files' error messages."""
    draft = "draft"
    """Created or extended, not published yet."""


class OperationNames(str, Enum):
    upload = "upload"
    delete = "delete"


class GetSummaryResponse(BaseModel):
    message: str
    failed_uploads: int
    failed_deletes: int
    total_uploads: int
    total_volumes: int
    total_deletes: int


class DeliveryFile(BaseModel):
    """A file of a delivery operation."""

    key_suffix: str
    """Path of the file inside the dataset, for example ``subfolder/file.nc`` or ``file.nc``.

    The file is uploaded to, or deleted from, ``/{product_id}/{dataset_id}/{key_suffix}``
    in the Marine Data Store.
    """

    # Relevant especially when Delivery created without the toolbox.
    @field_validator("key_suffix")
    @classmethod
    def ensure_normalized_key_suffix(cls, v: str) -> str:
        raise_on_wrong_key_suffix(v)
        return v

    error_message: str | None = None
    """Error message if the operation failed for this file."""

    def get_summary(self) -> str:
        summary = f"\t\tfile: {self.key_suffix}"
        if self.error_message:
            summary += f", ERROR {self.error_message}"
        return f"{summary}\n"


class UploadFile(DeliveryFile):
    """A file of an upload operation."""

    file_size_mb: int
    """Size of the file in MB."""
    checksum: str
    """Checksum of the uploaded file."""
    upload_start_time: str | None
    """Time the upload of the file started."""
    upload_end_time: str | None
    """Time the upload of the file ended."""


class DeleteFile(DeliveryFile):
    """A file of a delete operation."""


FileT = TypeVar("FileT", bound=DeliveryFile)


class _BaseOperation(BaseModel, Generic[FileT]):
    files: list[FileT]

    def get_errored_file_names(self) -> list[tuple[str, str]]:
        """Returns a list of all file key_suffixes that have an error message."""
        return [(file.key_suffix, file.error_message) for file in self.files if file.error_message]

    def get_summary(self) -> GetSummaryResponse:
        """
        Return the summary message and the failed_uploads, failed_deletes, total_uploads, total_volumes, total_deletes counts.

        :return: A tuple containing the summary message, failed_uploads, failed_deletes, total_uploads, total_volumes, total_deletes.
            message: str - The summary message.
            failed_uploads: int - The number of failed uploads.
            failed_deletes: int - The number of failed deletes.
            total_uploads: The number of total uploads.
            total_volumes: Total volumes of upload files
            total_deletes: int - The number of deletes.
        """
        raise NotImplementedError()


class UploadOperation(_BaseOperation[UploadFile]):
    operation: OperationNames = Field(default=OperationNames.upload)
    files: list[UploadFile] = Field(default_factory=list)

    def total_size(self) -> int:
        """Returns the total size of all files in MB."""
        return sum(file.file_size_mb or 0 for file in self.files)

    def get_summary(self) -> GetSummaryResponse:
        detailed_operation_message = "\t[UPLOAD OPERATION]\n"
        for file in self.files:
            detailed_operation_message += file.get_summary()
        return GetSummaryResponse(
            message=detailed_operation_message,
            failed_uploads=len(self.get_errored_file_names()),
            failed_deletes=0,
            total_uploads=len(self.files),
            total_volumes=self.total_size(),
            total_deletes=0,
        )


class DeleteOperation(_BaseOperation[DeleteFile]):
    operation: OperationNames = Field(default=OperationNames.delete)
    files: list[DeleteFile] = Field(default_factory=list)

    def get_summary(self) -> GetSummaryResponse:
        detailed_operation_message = "\t[DELETE OPERATION]\n"
        for file in self.files:
            detailed_operation_message += file.get_summary()
        return GetSummaryResponse(
            message=detailed_operation_message,
            failed_uploads=0,
            failed_deletes=len(self.get_errored_file_names()),
            total_uploads=0,
            total_volumes=0,
            total_deletes=len(self.files),
        )


def operation_discriminator(value: Any) -> str:
    """
    Discriminator function for the Operation union type.
    Determines the operation type based on the "operation" field in the input dictionary.
    """
    if isinstance(value, dict):
        if "operation" not in value:
            raise ValueError("Missing 'operation' field in operation data.")
        return value["operation"]
    return getattr(value, "operation")


Operation = TypeAliasType(
    "Operation",
    Annotated[
        Union[
            Annotated[UploadOperation, Tag(OperationNames.upload)],
            Annotated[DeleteOperation, Tag(OperationNames.delete)],
        ],
        Field(discriminator=Discriminator(operation_discriminator)),
    ],
)


class Delivery(BaseModel):
    """A delivery as recorded by the ingestion system, with its operations and status.

    Returned by `delivery_status`, `list_deliveries` and `draft.publish`.
    Printing it shows a summary.
    """

    delivery_id: str
    """Unique identifier of the delivery. Contains a date that is not in UTC."""
    pushing_entity_id: str
    """Identifier of the pushing entity."""
    product_id: str
    """Identifier of the product."""
    dataset_id: str
    """Identifier of the dataset."""
    operations: list[Operation] = Field(default_factory=list)
    """Operations of the delivery, performed in the order they are listed."""
    creation_timestamp: str | None = None
    """Time the server received the delivery, in ISO 8601 format (UTC). Set by the server."""
    status: DeliveryStatus = Field(default=DeliveryStatus.pending)
    """Status of the delivery. See `DeliveryStatus` for the meaning of each value."""
    status_timestamp: str | None = None
    """Time of the last status update, in ISO 8601 format (UTC)."""
    error_message: str | None = None
    """Error message if the delivery failed or partially failed.

    Check the individual files for details. For further help, contact User Support.
    """
    is_draft: bool = False
    """True while the delivery is a draft (created or extended, not published yet)."""

    def is_succesful(self) -> bool:
        return self.status not in (DeliveryStatus.failed, DeliveryStatus.partially_failed)

    def get_summary(self, show_all: bool) -> str:
        to_print: str = ""
        if self.is_draft:
            to_print += "[DRAFT DELIVERY] "
        else:
            to_print += "[DELIVERY] "
        to_print += f"{self.delivery_id} for pushing entity {self.pushing_entity_id}\n"
        to_print += f"\tproduct_id: {self.product_id}\n"
        to_print += f"\tdataset_id: {self.dataset_id}\n"
        to_print += f"\tstatus: {self.status.value}\n"
        to_print += f"\tcreated at: {self.creation_timestamp}\n"
        failed_uploads = failed_deletes = total_uploads = total_volumes = total_deletes = 0
        detailed_operations_message = ""
        failed_or_partially_failed_operations = 0
        for operation in self.operations:
            operation_summary = operation.get_summary()
            detailed_operations_message += operation_summary.message
            failed_uploads += operation_summary.failed_uploads
            failed_deletes += operation_summary.failed_deletes
            total_uploads += operation_summary.total_uploads
            total_volumes += operation_summary.total_volumes
            total_deletes += operation_summary.total_deletes
            if operation_summary.failed_uploads or operation_summary.failed_deletes:
                failed_or_partially_failed_operations += 1
        to_print += f"\ttotal uploads: {total_uploads}\n"
        to_print += f"\ttotal volume (MB): {total_volumes}\n"
        to_print += f"\terrored uploads: {failed_uploads}\n"
        to_print += f"\ttotal deletes: {total_deletes}\n"
        to_print += f"\terrored deletes: {failed_deletes}\n"
        if failed_or_partially_failed_operations:
            to_print += (
                f"\n\tWARNING: {failed_deletes + failed_uploads} file(s) failed."
                f" {failed_or_partially_failed_operations} operation(s) errored or partially errored.\n\n"
            )
            if not show_all:
                to_print += "\tUse --show-all to see which files errored.\n"
        if show_all:
            to_print += detailed_operations_message

        return to_print

    def __str__(self) -> str:
        return self.get_summary(show_all=False)


class ErrorResponseFile(BaseModel):
    """A local file that is invalid or failed, with the reason."""

    local_path: Path
    """Path of the local file."""
    reason: str
    """Why the file is invalid or failed."""

    def __str__(self) -> str:
        return f"{self.local_path}: {self.reason}"

    __repr__ = __str__


class InvalidFile(ErrorResponseFile): ...
