import os
from collections import Counter
from pathlib import Path

from copernicusmarine_delivery.core_functions.domain import (
    APILimits,
    InvalidDeliverySizeError,
    InvalidFilesError,
    ResolvedFileMapping,
    ToUploadOperation,
)
from copernicusmarine_delivery.core_functions.utils import local_path_to_key_suffix
from copernicusmarine_delivery.logger import logger
from delivery_common.domain import (
    FORBIDDEN_KEY_SUFFIX_PATTERNS,
    DeleteOperation,
    Delivery,
    InvalidFile,
    T,
    UploadOperation,
    raise_on_wrong_key_suffix,
)

SUPPORTED_FILE_EXTENTIONS = {".txt", ".shp", ".zip", ".nc"}


# TODO: move these to the common validation


def file_exists(file_path: Path) -> bool:
    return file_path.exists()


def file_not_empty(file_path: Path) -> bool:
    return file_path.stat().st_size > 0


def file_type_supported(file_path: Path) -> bool:
    return file_path.suffix in SUPPORTED_FILE_EXTENTIONS


def acceptable_key_suffix(file_path_str: str, anchor: str | None) -> bool:
    try:
        raise_on_wrong_key_suffix(local_path_to_key_suffix(file_path_str, anchor))
    except ValueError:
        return False
    return True


def duplicate_files(files: list[T]) -> list[T]:
    return [path for path, count in Counter(files).items() if count > 1]


def validate_delete_files(files: list[str]) -> None:
    """Placeholder"""
    ...


def _validate_file(file: ResolvedFileMapping, dataset_id: str, product_id: str) -> InvalidFile | None:
    source_path = Path(file.source)
    if not file_exists(source_path):
        return InvalidFile(local_path=source_path, reason="File path does not exist.")
    if not file_not_empty(source_path):
        return InvalidFile(local_path=source_path, reason="File is empty.")

    destination = Path(file.destination)
    if file.anchor and file.anchor not in destination.parts:
        return InvalidFile(
            local_path=destination,
            reason=f"Expected anchor ({file.anchor}) was not found in local path",
        )
    if not file.anchor:
        if dataset_id in destination.parts or product_id in destination.parts:
            return InvalidFile(
                local_path=source_path,
                reason=(
                    f"No anchor specified and product_id ({product_id}) or dataset_id ({dataset_id}) found in local path: "
                    f"{file.destination}"
                ),
            )
        if destination.is_absolute():
            return InvalidFile(
                local_path=destination,
                reason=(
                    f"Absolute paths are only allowed if an anchor is given: {destination}. "
                    "This will most probably produce an invalid S3 MDS suffix. destination specific cases, please contact User Support."
                ),
            )
        if not acceptable_key_suffix(str(destination), file.anchor):
            return InvalidFile(
                local_path=destination,
                reason=(
                    f"Key suffix derived from local path is not acceptable: {destination}. Forbidden patterns are: {FORBIDDEN_KEY_SUFFIX_PATTERNS}"
                ),
            )
    if not file_type_supported(destination):
        logger.warning(
            "File extension is not supported. There might be some issues downstream. "
            f"Supported file extensions are: {SUPPORTED_FILE_EXTENTIONS}"
        )
    return None


def validate_upload_files(files: list[ResolvedFileMapping], dataset_id: str, product_id: str) -> None:
    invalid_files = []
    for file in files:
        if invalid_file := _validate_file(file, dataset_id, product_id):
            invalid_files.append(invalid_file)
    if invalid_files:
        raise InvalidFilesError(
            invalid_files=invalid_files,
        )


def validate_delivery_duplicates(
    pending_operations: list[ToUploadOperation | DeleteOperation],
    draft: Delivery | None = None,
) -> None:
    """
    A local source file can only be uploaded once per delivery, and an S3 key suffix can only be written once.
    So sources and keys are one-to-one.
    Upload and delete keys are kept apart on purpose: deleting and uploading the same file in one delivery is allowed.
    Sources are compared as absolute normalized paths, without resolving symbolic links.
    """
    upload_keys = []
    upload_local_sources = []
    delete_keys = []
    for operation in pending_operations:
        if isinstance(operation, ToUploadOperation):
            upload_local_sources.extend(os.path.normpath(os.path.abspath(file.local_path)) for file in operation.files)
            upload_keys.extend(file.key_suffix for file in operation.files)
        elif isinstance(operation, DeleteOperation):
            delete_keys.extend(file.key_suffix for file in operation.files)
    if draft:
        for draft_operation in draft.operations:
            if isinstance(draft_operation, UploadOperation):
                upload_keys.extend(file.key_suffix for file in draft_operation.files)
            elif isinstance(draft_operation, DeleteOperation):
                delete_keys.extend(file.key_suffix for file in draft_operation.files)

    invalid_files = [
        InvalidFile(local_path=Path(source), reason="Same source file uploaded more than once in the delivery.")
        for source in duplicate_files(upload_local_sources)
    ] + [
        InvalidFile(local_path=Path(key), reason="Duplicate S3 key suffix.")
        for key in duplicate_files(upload_keys) + duplicate_files(delete_keys)
    ]
    if invalid_files:
        raise InvalidFilesError(invalid_files=invalid_files)


def validate_delivery_sizes(
    api_limits: APILimits,
    to_upload_operations: list[ToUploadOperation],
    draft: Delivery | None = None,
) -> None:
    """
    Validate the new operations on top of the draft they will be appended to (if any).
    The per-file limit only applies to the new files: the draft's were checked when appended.
    """
    number_of_files_in_delivery = 0
    delivery_size_in_gb = 0.0
    files_above_file_limit = []
    api_max_size_mb = api_limits.max_file_size_gb * 1024

    if draft:
        for draft_operation in draft.operations:
            if isinstance(draft_operation, UploadOperation):
                number_of_files_in_delivery += len(draft_operation.files)
                delivery_size_in_gb += draft_operation.total_size() / 1024

    for operation in to_upload_operations:
        for file in operation.files:
            number_of_files_in_delivery += 1
            delivery_size_in_gb += file.file_size_mb / 1024
            if file.file_size_mb > api_max_size_mb:
                files_above_file_limit.append(file)

    if number_of_files_in_delivery > api_limits.max_number_of_files_per_delivery:
        raise InvalidDeliverySizeError(
            limit_raised="Maximum number of files exceeded",
            details=f"The number of files in delivery ({number_of_files_in_delivery}) exceeded the limit ({api_limits.max_number_of_files_per_delivery})",
        )
    if delivery_size_in_gb > api_limits.max_delivery_size_gb:
        raise InvalidDeliverySizeError(
            limit_raised="Maximum delivery size exceeded",
            details=f"The delivery size ({delivery_size_in_gb} GB) exceeded the limit ({api_limits.max_delivery_size_gb} GB)",
        )
    if files_above_file_limit:
        raise InvalidDeliverySizeError(
            limit_raised="Maximum file size exceeded",
            details=f"One or more files exceeded the maximum file size limit ({api_limits.max_file_size_gb} GB). Sizes are in MB: { ({file.local_path: file.file_size_mb for file in files_above_file_limit}) }",
        )
