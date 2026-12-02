import os
from pathlib import Path
from typing import Sequence

from copernicusmarine_delivery.auth import get_pushing_entity_config
from copernicusmarine_delivery.context import ServiceContext
from copernicusmarine_delivery.core_functions.constants import NEW_DATA_BUCKET_PATH
from copernicusmarine_delivery.core_functions.delivery import (
    create_and_upload_delivery,
    create_delivery_id,
    load_draft,
)
from copernicusmarine_delivery.core_functions.delivery_validator import (
    validate_delete_files,
    validate_delivery_duplicates,
    validate_delivery_sizes,
    validate_upload_files,
)
from copernicusmarine_delivery.core_functions.domain import (
    Delete,
    FileMapping,
    FileToUpload,
    GetPushingEntityConfigResponse,
    LocalPathToS3Key,
    NoSuccessfulUploadsError,
    PutFilesResult,
    ResponseDelete,
    ResponseDelivery,
    ResponseUpload,
    ToUploadOperation,
    Upload,
)
from copernicusmarine_delivery.core_functions.utils import human_readable_size, local_path_to_key_suffix
from copernicusmarine_delivery.logger import logger
from copernicusmarine_delivery.s3_client import S3Client, get_s3_ingestion_client
from delivery_common.domain import (
    DeleteFile,
    DeleteOperation,
    Delivery,
    DeliveryStatus,
    Operation,
    OperationNames,
    UploadFile,
    UploadOperation,
)
from delivery_common.validation import validate_delivery_ids


def experimental_draft_warning():
    logger.warning(
        "The draft delivery feature is in development and may undergo significant changes. "
        "In particular, running the create, extend and publish commands in parallel on the same draft is not supported "
        "and may lead to unexpected results."
    )


def get_local_path_s3_keys_mapping(
    files: list[FileToUpload],
    delivery_id: str,
    product_id: str,
    dataset_id: str,
) -> list[LocalPathToS3Key]:
    """(local path, S3 key) pairs. A list, not a dict: the same local file can go to several keys."""
    return [
        LocalPathToS3Key(
            local_path=Path(file.local_path),
            s3_key=NEW_DATA_BUCKET_PATH.format(
                delivery_id=delivery_id,
                product_id=product_id,
                dataset_id=dataset_id,
                file_name=file.key_suffix,
            ),
        )
        for file in files
    ]


def upload(
    ctx: ServiceContext,
    product_id: str,
    dataset_id: str,
    files: Sequence[str | FileMapping],
    anchor: str | None,
    raise_on_upload_error: bool,
    max_concurrent_uploads: int,
    chunk_size_bytes: int,
    chunk_concurrency: int,
    dry_run: bool,
    disable_progress_bar: bool,
) -> tuple[ResponseUpload, Delivery]:
    """
    1. Quick-validate all files, keep track of invalid files. If no valid files, return early.
    2. Try and upload all files given. Keep track of errored files. If no successful uploads, return early.
    3. Create Delivery with successful ones (in the future there might be a flag to abort if errors). Use ETag as checksum.
    """
    pushing_entity_config = get_pushing_entity_config(ctx, product_id, dataset_id)
    pushing_entity_id = pushing_entity_config.pushing_entity.name

    logger.debug(
        f"Creating delivery for:\n\tPU: {pushing_entity_id}\n\tProduct ID: {product_id}\n\tDataset ID: {dataset_id}"
        f"\n\tFiles: {[Path(file).name if isinstance(file, str) else file.source for file in files]}"
    )

    validate_delivery_ids(pushing_entity_id, product_id, dataset_id, pushing_entity_config.pushing_entity)

    to_upload_operation = create_and_validate_to_upload_operation(
        files,
        dataset_id,
        product_id,
        anchor,
    )
    validate_delivery_duplicates([to_upload_operation])
    validate_delivery_sizes(ctx.config.api_limits, [to_upload_operation])

    s3_client = get_s3_ingestion_client(
        pushing_entity_id,
        pushing_entity_config.pushing_entity.bucket,
        ctx=ctx,
        chunk_concurrency=chunk_concurrency,
        endpoint_url=pushing_entity_config.s3_endpoint_url,
    )
    delivery_id = create_delivery_id(product_id)
    put_files_result, upload_operation = _put_files_to_ingestion_system(
        s3_client,
        delivery_id=delivery_id,
        product_id=product_id,
        dataset_id=dataset_id,
        to_upload_operation=to_upload_operation,
        raise_on_error=raise_on_upload_error,
        chunk_size=chunk_size_bytes,
        max_concurrent_uploads=max_concurrent_uploads,
        dry_run=dry_run,
        disable_progress_bar=disable_progress_bar,
    )

    delivery = create_and_upload_delivery(
        pushing_entity_id=pushing_entity_id,
        product_id=product_id,
        dataset_id=dataset_id,
        operations=[upload_operation],
        delivery_id=delivery_id,
        ctx=ctx,
        dry_run=dry_run,
        publish=True,
        is_draft=False,
    )

    return (
        ResponseUpload.create(
            delivery_id=delivery.delivery_id,
            product_id=product_id,
            dataset_id=dataset_id,
            pushing_entity_id=pushing_entity_id,
            dry_run=dry_run,
            result_upload=put_files_result,
        ),
        delivery,
    )


def delete(
    ctx: ServiceContext,
    product_id: str,
    dataset_id: str,
    files: list[str],
    dry_run: bool,
) -> tuple[ResponseDelete, Delivery]:
    """
    Create delivery with deletes and push it. Deletes happen in main S3; toolbox has no direct access.
    """
    pushing_entity_config = get_pushing_entity_config(ctx, product_id, dataset_id)
    pushing_entity_id = pushing_entity_config.pushing_entity.name

    logger.debug(
        f"Creating delivery for:\n\tPU: {pushing_entity_id}\n\tProduct ID: {product_id}\n\tDataset ID: {dataset_id}"
        f"\n\tFiles: {files}"
    )

    validate_delivery_ids(pushing_entity_id, product_id, dataset_id, pushing_entity_config.pushing_entity)

    delete_operation = create_and_validate_delete_operation(files)
    validate_delivery_duplicates([delete_operation])

    delivery = create_and_upload_delivery(
        pushing_entity_id=pushing_entity_id,
        product_id=product_id,
        dataset_id=dataset_id,
        operations=[delete_operation],
        ctx=ctx,
        dry_run=dry_run,
        delivery_id=create_delivery_id(product_id),
        publish=True,
        is_draft=False,
    )

    return (
        ResponseDelete.create(
            delivery_id=delivery.delivery_id,
            product_id=product_id,
            dataset_id=dataset_id,
            pushing_entity_id=pushing_entity_id,
            dry_run=dry_run,
            files_to_delete=delete_operation.files,
        ),
        delivery,
    )


def create_draft(
    ctx: ServiceContext,
    product_id: str,
    dataset_id: str,
    dry_run: bool,
) -> Delivery:
    experimental_draft_warning()
    pushing_entity_config = get_pushing_entity_config(ctx, product_id, dataset_id)
    pushing_entity_id = pushing_entity_config.pushing_entity.name
    validate_delivery_ids(pushing_entity_id, product_id, dataset_id, pushing_entity_config.pushing_entity)

    return create_and_upload_delivery(
        pushing_entity_id=pushing_entity_id,
        product_id=product_id,
        dataset_id=dataset_id,
        operations=[],
        dry_run=dry_run,
        delivery_id=create_delivery_id(product_id),
        publish=False,
        is_draft=True,
        ctx=ctx,
    )


def publish_draft(
    ctx: ServiceContext,
    delivery_id: str,
    dry_run: bool,
) -> Delivery:
    experimental_draft_warning()
    draft = load_draft(ctx, delivery_id)
    pushing_entity_config = get_pushing_entity_config(ctx, draft.product_id, draft.dataset_id)
    pushing_entity_id = pushing_entity_config.pushing_entity.name
    validate_delivery_ids(pushing_entity_id, draft.product_id, draft.dataset_id, pushing_entity_config.pushing_entity)

    delivery = create_and_upload_delivery(
        ctx=ctx,
        pushing_entity_id=pushing_entity_id,
        product_id=draft.product_id,
        dataset_id=draft.dataset_id,
        operations=[],
        dry_run=dry_run,
        delivery_id=delivery_id,
        publish=True,
        is_draft=True,
        draft_delivery=draft,
    )
    delivery.is_draft = False
    delivery.status = DeliveryStatus.pending
    return delivery


def create_and_validate_delete_operation(
    files: list[str],
) -> DeleteOperation:
    validate_delete_files(files)
    return DeleteOperation(
        files=[DeleteFile(key_suffix=file) for file in files],
    )


def _process_operations(
    ctx: ServiceContext,
    pushing_entity_config: GetPushingEntityConfigResponse,
    delivery_id: str,
    product_id: str,
    dataset_id: str,
    operations: Sequence[Upload | Delete],
    raise_on_upload_error: bool,
    max_concurrent_uploads: int,
    chunk_size_bytes: int,
    chunk_concurrency: int,
    dry_run: bool,
    disable_progress_bar: bool,
    draft: Delivery | None,
) -> tuple[list[Operation], list[ResponseUpload | ResponseDelete]]:
    """
    Validate all the operations, then upload the files and build the responses.
    ``draft`` is the draft being extended, if any; its size counts for the delivery size limits.
    """
    pushing_entity_id = pushing_entity_config.pushing_entity.name
    pending_operations: list[DeleteOperation | ToUploadOperation] = []

    s3_client = get_s3_ingestion_client(
        pushing_entity_id,
        pushing_entity_config.pushing_entity.bucket,
        chunk_concurrency=chunk_concurrency,
        ctx=ctx,
        endpoint_url=pushing_entity_config.s3_endpoint_url,
    )
    for operation in operations:
        match operation:
            case Delete():
                operation = create_and_validate_delete_operation(operation.files)
                pending_operations.append(operation)
            case Upload():
                to_upload_operation = create_and_validate_to_upload_operation(
                    operation.files, dataset_id, product_id, operation.anchor
                )
                pending_operations.append(to_upload_operation)

    validate_delivery_duplicates(pending_operations, draft)
    validate_delivery_sizes(
        ctx.config.api_limits, [op for op in pending_operations if isinstance(op, ToUploadOperation)], draft
    )

    all_operations: list[Operation] = []
    all_responses: list[ResponseUpload | ResponseDelete] = []
    for operation in pending_operations:
        match operation:
            case DeleteOperation():
                all_operations.append(operation)
                all_responses.append(
                    ResponseDelete.create(
                        delivery_id=delivery_id,
                        product_id=product_id,
                        dataset_id=dataset_id,
                        pushing_entity_id=pushing_entity_id,
                        dry_run=dry_run,
                        files_to_delete=operation.files,
                    )
                )
            case ToUploadOperation():
                put_files_result, upload_operation = _put_files_to_ingestion_system(
                    s3_client,
                    delivery_id=delivery_id,
                    product_id=product_id,
                    dataset_id=dataset_id,
                    to_upload_operation=operation,
                    raise_on_error=raise_on_upload_error,
                    chunk_size=chunk_size_bytes,
                    max_concurrent_uploads=max_concurrent_uploads,
                    dry_run=dry_run,
                    disable_progress_bar=disable_progress_bar,
                )
                all_operations.append(upload_operation)
                all_responses.append(
                    ResponseUpload.create(
                        delivery_id=delivery_id,
                        product_id=product_id,
                        dataset_id=dataset_id,
                        pushing_entity_id=pushing_entity_id,
                        dry_run=dry_run,
                        result_upload=put_files_result,
                    )
                )
    return all_operations, all_responses


def delivery(
    ctx: ServiceContext,
    operations: Sequence[Upload | Delete],
    dataset_id: str,
    product_id: str,
    raise_on_upload_error: bool,
    max_concurrent_uploads: int,
    chunk_size_bytes: int,
    chunk_concurrency: int,
    dry_run: bool,
    disable_progress_bar: bool,
) -> tuple[ResponseDelivery, Delivery]:

    pushing_entity_config = get_pushing_entity_config(ctx, product_id, dataset_id)
    pushing_entity_id = pushing_entity_config.pushing_entity.name

    validate_delivery_ids(pushing_entity_id, product_id, dataset_id, pushing_entity_config.pushing_entity)

    delivery_id = create_delivery_id(product_id)
    all_operations, all_responses = _process_operations(
        ctx=ctx,
        pushing_entity_config=pushing_entity_config,
        delivery_id=delivery_id,
        product_id=product_id,
        dataset_id=dataset_id,
        operations=operations,
        raise_on_upload_error=raise_on_upload_error,
        max_concurrent_uploads=max_concurrent_uploads,
        chunk_size_bytes=chunk_size_bytes,
        chunk_concurrency=chunk_concurrency,
        dry_run=dry_run,
        disable_progress_bar=disable_progress_bar,
        draft=None,
    )

    delivery = create_and_upload_delivery(
        pushing_entity_id,
        product_id,
        dataset_id,
        all_operations,
        dry_run,
        ctx=ctx,
        delivery_id=delivery_id,
        publish=True,
        is_draft=False,
    )

    return (
        ResponseDelivery.create(
            delivery_id=delivery_id,
            product_id=product_id,
            dataset_id=dataset_id,
            pushing_entity_id=pushing_entity_id,
            dry_run=dry_run,
            operations_responses=all_responses,
        ),
        delivery,
    )


def extend_draft(
    ctx: ServiceContext,
    delivery_id: str,
    operations: Sequence[Upload | Delete],
    raise_on_upload_error: bool,
    max_concurrent_uploads: int,
    chunk_size_bytes: int,
    chunk_concurrency: int,
    dry_run: bool,
    disable_progress_bar: bool,
) -> tuple[ResponseDelivery, Delivery]:
    experimental_draft_warning()
    draft = load_draft(ctx, delivery_id)
    product_id = draft.product_id
    dataset_id = draft.dataset_id
    pushing_entity_config = get_pushing_entity_config(ctx, product_id, dataset_id)
    pushing_entity_id = pushing_entity_config.pushing_entity.name
    validate_delivery_ids(pushing_entity_id, product_id, dataset_id, pushing_entity_config.pushing_entity)

    all_operations, all_responses = _process_operations(
        ctx=ctx,
        pushing_entity_config=pushing_entity_config,
        delivery_id=delivery_id,
        product_id=product_id,
        dataset_id=dataset_id,
        operations=operations,
        raise_on_upload_error=raise_on_upload_error,
        max_concurrent_uploads=max_concurrent_uploads,
        chunk_size_bytes=chunk_size_bytes,
        chunk_concurrency=chunk_concurrency,
        dry_run=dry_run,
        disable_progress_bar=disable_progress_bar,
        draft=draft,
    )

    delivery = create_and_upload_delivery(
        pushing_entity_id,
        product_id,
        dataset_id,
        all_operations,
        dry_run,
        ctx=ctx,
        delivery_id=delivery_id,
        publish=False,
        is_draft=True,
        draft_delivery=draft,
    )

    return (
        ResponseDelivery.create(
            delivery_id=delivery_id,
            product_id=product_id,
            dataset_id=dataset_id,
            pushing_entity_id=pushing_entity_id,
            dry_run=dry_run,
            operations_responses=all_responses,
        ),
        delivery,
    )


def create_and_validate_to_upload_operation(
    files: Sequence[str | FileMapping],
    dataset_id: str,
    product_id: str,
    anchor: str | None,
) -> ToUploadOperation:
    # TODO `FileToUpload` could have src/dest (if no src is given, then src == dest).
    validate_upload_files(files, dataset_id, product_id, anchor)
    to_upload_files = []
    for file in files:
        if isinstance(file, FileMapping):
            to_upload_files.append(
                FileToUpload(
                    local_path=file.source,
                    key_suffix=file.destination,
                    file_size_mb=os.path.getsize(file.source) / (1024 * 1024),
                )
            )
        else:
            to_upload_files.append(
                FileToUpload(
                    local_path=file,
                    key_suffix=local_path_to_key_suffix(file, anchor),
                    file_size_mb=os.path.getsize(file) / (1024 * 1024),
                )
            )
    return ToUploadOperation(files=to_upload_files)


def _put_files_to_ingestion_system(
    s3_client: S3Client,
    delivery_id: str,
    product_id: str,
    dataset_id: str,
    to_upload_operation: ToUploadOperation,
    raise_on_error: bool,
    chunk_size: int,
    max_concurrent_uploads: int,
    dry_run: bool,
    disable_progress_bar: bool,
) -> tuple[PutFilesResult, UploadOperation]:
    local_path_s3_keys_mapping = get_local_path_s3_keys_mapping(
        to_upload_operation.files,
        delivery_id,
        product_id,
        dataset_id,
    )
    put_files_result = s3_client.upload_multiple_files(
        local_path_s3_keys_mapping,
        raise_on_error=raise_on_error,
        chunk_size=chunk_size,
        max_concurrent_uploads=max_concurrent_uploads,
        dry_run=dry_run,
        disable_progress_bar=disable_progress_bar,
    )
    if not put_files_result.successful_files:
        raise NoSuccessfulUploadsError(put_files_result.errored_files)
    elif put_files_result.errored_files:
        for errored_file in put_files_result.errored_files:
            logger.error(f"Skipping errored file: {errored_file}.")

    operation = build_upload_operation_from_put_results(to_upload_operation, put_files_result, dataset_id)

    total_size = operation.total_size()
    logger.info(
        f"{'[DRY RUN]: ' if dry_run else ''}Finished uploading {len(put_files_result.successful_files)} files "
        f"for a total size of {human_readable_size(total_size)}."
    )

    return put_files_result, operation


def build_upload_operation_from_put_results(
    to_upload_operation: ToUploadOperation,
    put_files_result: PutFilesResult,
    dataset_id: str,
) -> UploadOperation:
    """
    TODO: add the possibility for users to abort the delivery if there are any errors. For now, we just log them and continue.

    Might be the default one.

    `dataset_id` is used as an anchor on the S3 Path returned by `put_files_result` to trim up to the file name.
    The S3 Path in the ingestion bucket is a temporary one (files will be removed from there once uploaded to MDS).
    Such S3 Path then would not add much relevant information to the user.
    """
    # Matched on the key suffix, not the local path: the same local file can be uploaded to several keys.
    # Key suffixes are unique within a delivery (see `validate_delivery_duplicates`).
    successful_files_dict = {
        local_path_to_key_suffix(file.ingestion_system_s3_path, anchor=dataset_id): file
        for file in put_files_result.successful_files
    }
    upload_files = []
    for file_to_upload in to_upload_operation.files:
        successful_s3_file = successful_files_dict.get(file_to_upload.key_suffix)
        if successful_s3_file is None:
            logger.debug(f"Removing file {file_to_upload.local_path} from upload operation.")
            continue
        upload_files.append(
            UploadFile(
                key_suffix=file_to_upload.key_suffix,
                file_size_mb=int(file_to_upload.file_size_mb),
                checksum=successful_s3_file.e_tag,
                upload_start_time=successful_s3_file.upload_start_time,
                upload_end_time=successful_s3_file.upload_end_time,
            )
        )
    return UploadOperation(files=upload_files, operation=OperationNames.upload)
