from pathlib import Path
from typing import Literal, NamedTuple, NewType, cast

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from copernicusmarine_delivery.logger import logger
from delivery_common.domain import (
    DeleteFile,
    Delivery,
    ErrorResponseFile,
    InvalidFile,
    Operation,
    OperationNames,
    PushingEntity,
)

S3KeySuffix = NewType("S3KeySuffix", str)
"""Path of a file inside the dataset, for example ``subfolder/file.nc``."""

S3Path = NewType("S3Path", str)


def get_s3_key_suffix(s3_path: S3Path) -> S3KeySuffix:
    return S3KeySuffix("/".join(s3_path.split("/")[2:]))


class FileToUpload(BaseModel):
    """
    Pre-upload file: checksum not known yet, only available once the upload completes.
    """

    file_size_mb: float
    local_path: str
    key_suffix: str


class ToUploadOperation(BaseModel):
    """Pre-upload counterpart to UploadOperation: files not uploaded yet, so no checksum."""

    operation: OperationNames = Field(default=OperationNames.upload)
    files: list[FileToUpload] = Field(default_factory=list)


class LocalPathToS3Key(NamedTuple):
    local_path: Path
    s3_key: str


class S3File(BaseModel):
    local_path: Path
    ingestion_system_s3_path: S3Path
    e_tag: str
    upload_start_time: str
    upload_end_time: str


class ErrorFile(ErrorResponseFile):
    """A local file that failed to upload, with the reason."""


class PutFilesResult(BaseModel):
    successful_files: list[S3File] = Field(default_factory=list)
    errored_files: list[ErrorFile] = Field(default_factory=list)


class GetSummaryResponse(BaseModel):
    message: str
    uploads: int
    failed_uploads: int
    deletes: int


class BaseResponse(BaseModel):
    delivery_id: str | None = None
    """ID of the delivery."""
    product_id: str | None = None
    """ID of the product."""
    dataset_id: str | None = None
    """ID of the dataset."""
    pushing_entity_id: str | None = None
    """ID of the pushing entity."""
    dry_run: bool | None = None
    """True if this was a dry run: nothing was uploaded, deleted or published."""

    model_config = ConfigDict(frozen=True)

    def _get_summary(self) -> GetSummaryResponse:
        """
        Return the summary message and the upload/failed/delete counts.

        :return: A tuple containing the summary message, number of uploads, number of failed uploads, and number of deletes.
            message: str - The summary message.
            uploads: int - The number of successful uploads.
            failed_uploads: int - The number of failed uploads.
            deletes: int - The number of deletes.
        """
        raise NotImplementedError("This method should be implemented in subclasses.")

    def __str__(self) -> str:
        to_print: str = ""
        prefix = "[DRY RUN] " if self.dry_run else ""
        verb = "would be" if self.dry_run else "have been"
        if self.dry_run:
            to_print += f"\n{prefix}The following operations {verb} submitted:\n"

        summary = self._get_summary()
        saw_upload_operation = bool(summary.uploads or summary.failed_uploads)
        if self.dry_run:
            to_print += summary.message

        to_print += f"\n{prefix}Delivery summary:\n\n"
        to_print += f"\tdelivery_id: {self.delivery_id}\n"
        to_print += f"\tpushing_entity_id: {self.pushing_entity_id}\n"
        to_print += f"\tproduct_id: {self.product_id}\n"
        to_print += f"\tdataset_id: {self.dataset_id}\n"
        deletes_message = (
            f"{summary.deletes} file{'s' if summary.deletes != 1 else ''} to delete" if summary.deletes else ""
        )
        if saw_upload_operation:
            uploads_message = (
                f"{summary.uploads} file{'s' if summary.uploads != 1 else ''} to upload"
                if self.dry_run
                else f"{summary.uploads} files uploaded"
            )
            if deletes_message:
                deletes_message = ", " + deletes_message
        else:
            uploads_message = ""
        failed_uploads_message = (
            f", {summary.failed_uploads} file{'s' if summary.failed_uploads != 1 else ''} failed to upload"
            if summary.failed_uploads
            else ""
        )
        to_print += f"\n\tTotal: {uploads_message}{failed_uploads_message}{deletes_message}.\n"
        if summary.failed_uploads:
            to_print += (
                f"\n{prefix}WARNING: {summary.failed_uploads} file{'s' if summary.failed_uploads != 1 else ''} "
                "failed to upload. The delivery completed with errors, check the logs for details.\n"
            )
        return to_print


class ResponseUpload(BaseResponse):
    """Result of `Upload.submit`. Printing it shows a summary."""

    files_uploaded: list[tuple[Path, S3KeySuffix]] = Field(default_factory=list)
    """Uploaded files, as ``(local path, path inside the dataset)`` pairs."""
    files_failed: list[ErrorFile] = Field(default_factory=list)
    """Files that failed to upload, with the reason."""

    @field_validator("files_uploaded")
    @classmethod
    def sort_lists(cls, v: list) -> list:
        return sorted(v)

    # function to initialise the response
    @classmethod
    def create(
        cls,
        delivery_id: str,
        product_id: str,
        dataset_id: str,
        pushing_entity_id: str,
        dry_run: bool,
        result_upload: PutFilesResult,
    ) -> "ResponseUpload":
        return cls(
            delivery_id=delivery_id,
            product_id=product_id,
            pushing_entity_id=pushing_entity_id,
            dataset_id=dataset_id,
            dry_run=dry_run,
            files_uploaded=[
                (file.local_path, get_s3_key_suffix(file.ingestion_system_s3_path))
                for file in result_upload.successful_files
            ],
            files_failed=result_upload.errored_files,
        )

    def _get_summary(self) -> GetSummaryResponse:
        message = ""
        for local_file_path, s3_key_suffix in self.files_uploaded:
            message += f"\t[UPLOAD] {local_file_path} -> {s3_key_suffix}\n"
        return GetSummaryResponse(
            message=message,
            uploads=len(self.files_uploaded),
            failed_uploads=len(self.files_failed),
            deletes=0,
        )


class ResponseDelete(BaseResponse):
    """Result of `Delete.submit`. Printing it shows a summary."""

    files_to_delete: list[DeleteFile] = Field(default_factory=list)
    """Files submitted for deletion."""

    @classmethod
    def create(
        cls,
        delivery_id: str,
        product_id: str,
        dataset_id: str,
        pushing_entity_id: str,
        dry_run: bool,
        files_to_delete: list[DeleteFile],
    ) -> "ResponseDelete":
        return cls(
            delivery_id=delivery_id,
            product_id=product_id,
            dataset_id=dataset_id,
            dry_run=dry_run,
            pushing_entity_id=pushing_entity_id,
            files_to_delete=files_to_delete,
        )

    def _get_summary(self) -> GetSummaryResponse:
        message = ""
        for file in self.files_to_delete:
            message += f"\t[DELETE] {file.key_suffix}\n"
        return GetSummaryResponse(message=message, uploads=0, failed_uploads=0, deletes=len(self.files_to_delete))


class ResponseDelivery(BaseResponse):
    """Result of `Delivery.submit` and `draft.extend`. Printing it shows a summary."""

    delivery_id: str
    """ID of the delivery."""
    operations_responses: list[ResponseUpload | ResponseDelete] = Field(default_factory=list)
    """One result per operation, in the order of the operations."""

    @classmethod
    def create(
        cls,
        delivery_id: str,
        product_id: str,
        dataset_id: str,
        pushing_entity_id: str,
        dry_run: bool,
        operations_responses: list[ResponseUpload | ResponseDelete],
    ) -> "ResponseDelivery":
        return cls(
            delivery_id=delivery_id,
            product_id=product_id,
            dataset_id=dataset_id,
            pushing_entity_id=pushing_entity_id,
            dry_run=dry_run,
            operations_responses=operations_responses,
        )

    def _get_summary(self) -> GetSummaryResponse:
        message, uploads, failed_uploads, deletes = "", 0, 0, 0
        for response in self.operations_responses:
            response_summary = response._get_summary()
            message += response_summary.message
            uploads += response_summary.uploads
            failed_uploads += response_summary.failed_uploads
            deletes += response_summary.deletes
        return GetSummaryResponse(message=message, uploads=uploads, failed_uploads=failed_uploads, deletes=deletes)


class FileMapping(BaseModel):
    source: str
    destination: str


class ResolvedFileMapping(FileMapping):
    """Internal: what the pipeline consumes. `anchor` is only set when built from plain paths (`list[str]`)."""

    anchor: str | None = None


# `operation` is the discriminator used to parse delivery files. `init=False` keeps it
# out of the constructor signature shown by type checkers and editors; it is still parsed.
class Upload(BaseModel):
    operation: Literal[OperationNames.upload] = Field(default=OperationNames.upload, init=False)
    anchor: str | None = None
    files: list[str] | list[FileMapping]

    @model_validator(mode="after")
    def _anchor_needs_str_files(self):
        if self.anchor and not all(isinstance(file, str) for file in self.files):
            raise ValueError("`anchor` can only be used when `files` are plain paths (str).")
        return self

    @property
    def resolved_files(self) -> list[ResolvedFileMapping]:
        return [
            ResolvedFileMapping(source=file, destination=file, anchor=self.anchor)
            if isinstance(file, str)
            else ResolvedFileMapping(**file.model_dump())
            for file in self.files
        ]

    def add(self, file: str | FileMapping) -> None:
        """Add a file to the operation.

        :param file: Path of the file, or a `FileMapping`. See `File paths and anchors` in the documentation.
        """
        is_str = isinstance(file, str)
        if self.files and is_str != isinstance(self.files[0], str):
            raise ValueError("Cannot mix plain paths (str) and FileMapping in one operation.")
        if self.anchor and not is_str:
            raise ValueError("`anchor` can only be used when `files` are plain paths (str).")
        cast(list[str | FileMapping], self.files).append(file)


class Delete(BaseModel):
    operation: Literal[OperationNames.delete] = Field(default=OperationNames.delete, init=False)
    files: list[str]

    def add(self, file: str) -> None:
        """Add a file to the operation.

        Args:
            file: Path of the file. See :ref:`File paths and anchors <file-paths-and-anchors>`.
        """
        self.files.append(file)


class DeliveryFile(BaseModel):
    delivery: list[Upload | Delete]


######
# Exceptions
######


class NoSuccessfulUploadsError(Exception):
    """Raised when every file of an upload failed.

    The failed files and their errors are logged.
    """

    def __init__(self, error_files: list[ErrorFile]):
        for file in error_files:
            logger.error(f"Invalid file: {file}")
        self.error_files = error_files
        super().__init__(f"All uploads failed. Errored files: {[file.local_path for file in error_files]}")

    def __reduce__(self):
        return (type(self), (self.error_files,))


class NoIngestionBucketError(Exception):
    """Raised when no ingestion bucket is configured for your pushing entity. Contact User Support."""

    def __init__(self, pushing_entity_id: str):
        super().__init__(
            f"No ingestion bucket found for pushing entity: {pushing_entity_id} Please contact User Support."
        )


class InvalidFilesError(Exception):
    """Raised when some files fail validation before anything is submitted.

    The invalid files and their errors are logged.
    """

    def __init__(self, invalid_files: list[InvalidFile]):
        for file in invalid_files:
            logger.error(f"Invalid file: {file}")
        self.invalid_files = invalid_files
        super().__init__(f"Found {len(invalid_files)} invalid files. See logs for details.")

    def __reduce__(self):
        return (type(self), (self.invalid_files,))


class InvalidDeliverySizeError(Exception):
    """Raised when the number of files, a file size or the total delivery size exceeds the limits.

    See :ref:`Delivery limits <delivery-limits>`.
    """

    def __init__(self, limit_raised: str, details: str):
        super().__init__(f"Invalid delivery limit exceeded: {limit_raised}. Reason: {details}")


class OIDCConfig(BaseModel):
    oidc_provider_url: str
    oidc_client_id: str
    scope: str = "openid"
    grant_type: str = "password"


class APILimits(BaseModel):
    max_number_of_files_per_delivery: int
    max_delivery_size_gb: float
    max_file_size_gb: float


# model_config to allow extra fields to allow us to potentially add them without
# breaking the toolbox in the future.
class GetConfigResponse(BaseModel):
    oidc_config: OIDCConfig
    api_limits: APILimits

    model_config = ConfigDict(extra="allow")


class GetPushingEntityConfigResponse(BaseModel):
    pushing_entity: PushingEntity
    s3_endpoint_url: str

    model_config = ConfigDict(extra="allow")


class PutDraftDeliveryRequest(BaseModel):
    """Body of PUT /delivery: the operations to add to the draft (creating it if needed)."""

    delivery_id: str
    pushing_entity_id: str
    product_id: str
    dataset_id: str
    operations: list[Operation]

    @classmethod
    def from_delivery(cls, delivery: Delivery, new_operations: list[Operation]) -> "PutDraftDeliveryRequest":
        """
        ``operations`` must be only the NEW operations: the server appends them to the draft,
        so re-sending the draft's existing operations would duplicate them.
        """
        return cls(
            delivery_id=delivery.delivery_id,
            pushing_entity_id=delivery.pushing_entity_id,
            product_id=delivery.product_id,
            dataset_id=delivery.dataset_id,
            operations=new_operations,
        )
