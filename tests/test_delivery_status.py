import re

from click.testing import CliRunner
from freezegun import freeze_time

from copernicusmarine_delivery import delivery_status
from copernicusmarine_delivery.command_line_interface import cli
from copernicusmarine_delivery.context import build_context
from copernicusmarine_delivery.core_functions.constants import (
    CHUNK_CONCURRENCY,
    DEFAULT_CHUNK_SIZE_MB,
    MAX_CONCURRENT_UPLOADS,
)
from copernicusmarine_delivery.core_functions.core_functions import upload
from copernicusmarine_delivery.core_functions.domain import files_str_to_file_mappings
from copernicusmarine_delivery.core_functions.utils import megabytes_to_bytes

MOCK_FILES = [
    "tests/resources/dataset1/file1.txt",
    "tests/resources/dataset1/file2.txt",
]
PUSHING_ENTITY_ID = "GLO-MERCATOR-TOULOUSE-FR"


@freeze_time("2012-01-14 12:00:01")
def test_delivery_status_python_interface(
    snapshot,
    glo_mercator_bucket,
    skip_delivery_ids_validation,
    ingestion_service,
):
    _, delivery = upload(
        files=files_str_to_file_mappings(MOCK_FILES, anchor="dataset1"),
        dataset_id="dataset1",
        product_id="product1",
        raise_on_upload_error=False,
        max_concurrent_uploads=MAX_CONCURRENT_UPLOADS,
        chunk_size_bytes=megabytes_to_bytes(DEFAULT_CHUNK_SIZE_MB),
        chunk_concurrency=CHUNK_CONCURRENCY,
        dry_run=False,
        disable_progress_bar=False,
        ctx=build_context(),
    )
    assert delivery is not None

    result = delivery_status(
        delivery_id=delivery.delivery_id,
    )
    assert result.model_dump_json(indent=2) == snapshot
    assert result.get_summary(show_all=True) == snapshot


@freeze_time("2012-01-14 12:00:01")
def test_delivery_status_cli(
    glo_mercator_bucket,
    snapshot,
    skip_delivery_ids_validation,
    ingestion_service,
):
    runner = CliRunner()

    # First, upload files to create a delivery
    upload_result = runner.invoke(
        cli,
        [
            "upload",
            "--source",
            MOCK_FILES[0],
            "--source",
            MOCK_FILES[1],
            "--dataset-id",
            "dataset1",
            "--product-id",
            "product1",
            "--anchor",
            "dataset1",
        ],
    )
    assert upload_result.exit_code == 0
    delivery_id = re.search(r"delivery_id: (\S+)", upload_result.output).group(1)  # type: ignore

    # Now check the delivery status
    result = runner.invoke(
        cli,
        ["status", "--delivery-id", delivery_id, "--show-all"],
    )
    assert result.exit_code == 0, result.output.strip()
    assert result.output.strip() == snapshot
