from collections import Counter
from pathlib import Path
from typing import Sequence

from copernicusmarine_delivery.core_functions.domain import (
    APILimits,
    FileMapping,
    InvalidDeliverySizeError,
    InvalidFilesError,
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


def _check_source(file: Path) -> InvalidFile | None:
    if not file_exists(file):
        return InvalidFile(local_path=file, reason="File path does not exist.")
    if not file_not_empty(file):
        return InvalidFile(local_path=file, reason="File is empty.")
    return None


def _warn_if_file_type_unsupported(file_path: Path) -> None:
    # Just a warning for now
    if not file_type_supported(file_path):
        logger.warning(
            "File extension is not supported. There might be some issues downstream. "
            f"Supported file extensions are: {SUPPORTED_FILE_EXTENTIONS}"
        )


def _validate_mapping(file: FileMapping, dataset_id: str, product_id: str) -> InvalidFile | None:
    source_path = Path(file.source)
    if invalid_file := _check_source(source_path):
        return invalid_file

    destination = Path(file.destination)
    if dataset_id in destination.parts or product_id in destination.parts:
        return InvalidFile(
            local_path=source_path,
            reason=(
                f"Destination must be the S3 MDS suffix, without product_id ({product_id}) or dataset_id ({dataset_id}): "
                f"{file.destination}"
            ),
        )
    try:
        raise_on_wrong_key_suffix(file.destination)
    except ValueError as error:
        return InvalidFile(
            local_path=source_path,
            reason=f"Destination is not acceptable: {error} Forbidden patterns are: {FORBIDDEN_KEY_SUFFIX_PATTERNS}",
        )
    _warn_if_file_type_unsupported(destination)
    return None


def _validate_path(file: str, dataset_id: str, product_id: str, anchor: str | None) -> InvalidFile | None:
    file_path = Path(file)
    if invalid_file := _check_source(file_path):
        return invalid_file
    if anchor and anchor not in file_path.parts:
        return InvalidFile(
            local_path=file_path,
            reason=f"Expected anchor ({anchor}) was not found in local path: {file_path}",
        )
    if not anchor:
        if dataset_id in file_path.parts or product_id in file_path.parts:
            return InvalidFile(
                local_path=file_path,
                reason=(
                    f"No anchor specified and product_id ({product_id}) or dataset_id ({dataset_id}) found in local path: {file_path}. "
                    "This will most probably produce an invalid S3 MDS suffix. For specific cases, please contact User Support."
                ),
            )
        if file_path.is_absolute():
            return InvalidFile(
                local_path=file_path,
                reason=(
                    f"Absolute paths are only allowed if an anchor is given: {file_path}. "
                    "This will most probably produce an invalid S3 MDS suffix. For specific cases, please contact User Support."
                ),
            )
        if not acceptable_key_suffix(str(file), anchor):
            return InvalidFile(
                local_path=file_path,
                reason=(
                    f"Key suffix derived from local path is not acceptable: {file_path}. Forbidden patterns are: {FORBIDDEN_KEY_SUFFIX_PATTERNS}"
                ),
            )
    _warn_if_file_type_unsupported(file_path)
    return None


def validate_upload_files(
    files: Sequence[str | FileMapping], dataset_id: str, product_id: str, anchor: str | None
) -> None:
    invalid_files = []
    for file in files:
        invalid_file = (
            _validate_mapping(file, dataset_id, product_id)
            if isinstance(file, FileMapping)
            else _validate_path(file, dataset_id, product_id, anchor)
        )
        if invalid_file:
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
    Duplicates are looked for on the S3 key suffix, which is what collides, not on the local path.
    The operations of the draft they will be appended to (if any) are taken into account.
    Upload and delete keys are kept apart on purpose: deleting and uploading the same file in one delivery is allowed.
    """
    upload_keys = []
    delete_keys = []
    for operation in pending_operations:
        if isinstance(operation, ToUploadOperation):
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
