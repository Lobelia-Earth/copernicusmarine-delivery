import json
import sys
from functools import wraps
from itertools import chain
from pathlib import Path
from re import finditer
from typing import Any, Callable

import click
import yaml
from pydantic import ValidationError

from copernicusmarine_delivery.context import build_context
from copernicusmarine_delivery.core_functions.constants import (
    CHUNK_CONCURRENCY,
    DEFAULT_CHUNK_SIZE_MB,
    MAX_CONCURRENT_UPLOADS,
)
from copernicusmarine_delivery.core_functions.core_functions import (
    create_draft as _create_draft,
)
from copernicusmarine_delivery.core_functions.core_functions import delete as _delete
from copernicusmarine_delivery.core_functions.core_functions import (
    delivery as _delivery,
)
from copernicusmarine_delivery.core_functions.core_functions import (
    extend_draft as _extend_draft,
)
from copernicusmarine_delivery.core_functions.core_functions import (
    publish_draft as _publish_draft,
)
from copernicusmarine_delivery.core_functions.core_functions import (
    upload as _upload,
)
from copernicusmarine_delivery.core_functions.delivery import TimeframeLiteral, get_deliveries
from copernicusmarine_delivery.core_functions.domain import (
    Delete,
    DeliveryFile,
    Upload,
    files_str_to_file_mappings,
)
from copernicusmarine_delivery.core_functions.utils import megabytes_to_bytes
from copernicusmarine_delivery.logger import LOG_LEVELS, logger
from delivery_common.domain import Delivery


def _exception_to_sentence(exception: Exception) -> str:
    return _camel_case_to_sentence(exception.__class__.__name__)


def _title_case_to_lower_case(identifier: str) -> str:
    return identifier.lower() if identifier.istitle() else identifier


def _camel_case_to_sentence(identifier: str) -> str:
    matches = finditer(".+?(?:(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])|$)", identifier)
    capital_words = list(map(lambda match: match.group(0), matches))
    first_word = capital_words[:1]
    other_words = capital_words[1:]
    sentence = chain(first_word, map(_title_case_to_lower_case, other_words))
    return " ".join(sentence)


def _api_error_detail(exception: Exception) -> str | None:
    """API `detail` from an HTTPError response, else None."""
    response = getattr(exception, "response", None)
    if response is None:
        return None
    try:
        detail = response.json()["detail"]
    except (ValueError, KeyError, TypeError):  # body not JSON / no `detail`
        return None
    return detail if isinstance(detail, str) else json.dumps(detail)


def _exception_message(exception: Exception) -> str:
    custom_exception_message = getattr(exception, "custom_exception_message", None)
    if custom_exception_message:
        return custom_exception_message
    exception_string = _api_error_detail(exception) or str(exception).strip('"')
    details = f": {exception_string}" if exception_string else ""
    return _exception_to_sentence(exception) + details


def log_exception_and_exit(function: Callable) -> Any:
    @wraps(function)
    def wrapper(*args, **kwargs):
        logger.setLevel(kwargs.pop("log_level"))
        try:
            return function(*args, **kwargs)
        except Exception as exception:
            message = _exception_message(exception)
            logger.error(message)
            if kwargs.get("output") == "json":
                click.echo(json.dumps({"fatal_error": message}, indent=2))
            sys.exit(1)

    return wrapper


_id_options = [
    click.option("-i", "--dataset-id", type=str, help="ID of the dataset.", required=True),
    click.option("-p", "--product-id", type=str, help="ID of the product.", required=True),
]

_shared_options = [
    click.option(
        "--save-delivery-json",
        is_flag=True,
        help="Save the delivery document to a JSON file named after the delivery ID.",
    ),
    click.option(
        "--show-less",
        is_flag=True,
        help="Show less output: only print the delivery ID.",
    ),
    click.option(
        "--output",
        type=click.Choice(["text", "json"]),
        default="text",
        show_default=True,
        help="Output format.",
    ),
]

dry_run_option = click.option(
    "--dry-run",
    is_flag=True,
    help="Validate only. Nothing is uploaded, deleted or published.",
)

_FILE_HELP = (
    "Path to a YAML file describing the operations [upload, delete] of the delivery. "
    "See the documentation for its format."
)

file_option = click.option("--file", required=True, help=_FILE_HELP)

optional_file_option = click.option("--file", required=False, help=_FILE_HELP)


anchor_option = click.option(
    "--anchor",
    type=str,
    required=False,
    default=None,
    help=(
        "Anchor used to turn the local paths into paths inside the dataset. "
        "See the `Folder structure and path` section of the documentation."
    ),
)


def _validate_file_or_operation(
    file: Path | None, operation: str | None, source: tuple[str, ...], anchor: str | None
) -> None:
    """
    For `draft extend` users can pass a delivery file or an operation.
    If None or all are passed an error is raised.
    """
    if file is not None and (operation or source or anchor):
        raise click.UsageError("--file cannot be combined with --operation, --source or --anchor.")
    if file is None and (not operation or not source):
        raise click.UsageError("Without --file, both --operation and --source are required.")
    if anchor and operation != "upload":
        raise click.UsageError("--anchor is only accepted with --operation upload.")


def _get_operations(
    file: Path | None, operation: str | None, source: tuple[str, ...], anchor: str | None
) -> list[Upload | Delete]:
    """Operations from the delivery file, or a single operation built from `--operation` and `--source`."""
    if file:
        with open(file) as f:
            return DeliveryFile.model_validate(yaml.safe_load(f)).delivery
    if operation:
        return [Upload(files=list(source), anchor=anchor) if operation == "upload" else Delete(files=list(source))]
    return []


pushing_entity_id_option = click.option(
    "-e",
    "--pushing-entity-id",
    envvar="COPERNICUSMARINE_SERVICE_PUSHING_ENTITY_ID",
    default=None,
    hidden=True,
    help="ADMIN only: act on behalf of this pushing entity.",
)

staging_option = click.option(
    "--staging",
    is_flag=True,
    help="Use the staging environment instead of production.",
)

log_level_option = click.option(
    "--log-level",
    type=click.Choice(LOG_LEVELS, case_sensitive=False),
    envvar="COPERNICUSMARINE_SERVICE_LOG_LEVEL",
    default="INFO",
    show_default=True,
    help="Level of the logs printed to the standard error.",
)

_upload_shared_options = [
    click.option(
        "--raise-on-upload-error",
        is_flag=True,
        help="Stop and raise as soon as a file fails to upload. "
        "By default, failed files are skipped and reported in the result.",
    ),
    click.option(
        "--max-concurrent-uploads",
        type=int,
        default=MAX_CONCURRENT_UPLOADS,
        show_default=True,
        help="Number of files uploaded in parallel.",
    ),
    click.option(
        "--chunk-size-mb",
        type=int,
        default=DEFAULT_CHUNK_SIZE_MB,
        show_default=True,
        help="Size in MB of the chunks of multipart uploads.",
    ),
    click.option(
        "--chunk-concurrency",
        type=int,
        default=CHUNK_CONCURRENCY,
        show_default=True,
        help="Number of chunks per file uploaded in parallel.",
    ),
    click.option(
        "--disable-progress-bar",
        is_flag=True,
        help="Hide the upload progress bar.",
    ),
]


def id_options(func):
    for option in reversed(_id_options):
        func = option(func)
    return func


def shared_options(func):
    """Prepend in reversed order, as click applies from bottom-up"""
    for option in reversed(_shared_options):
        func = option(func)
    return func


def base_options(func):
    return id_options(shared_options(func))


def upload_shared_options(func):
    """Prepend in reversed order, as click applies from bottom-up"""
    for option in reversed(_upload_shared_options):
        func = option(func)
    return func


class OrderCommands(click.Group):
    def list_commands(self, ctx: click.Context) -> list[str]:
        return list(self.commands)


@click.group(cls=OrderCommands)
def cli(max_content_width=200) -> None:
    """Copernicus Marine delivery command line interface."""


@cli.command()
@file_option
@base_options
@dry_run_option
@upload_shared_options
@pushing_entity_id_option
@staging_option
@log_level_option
@log_exception_and_exit
def delivery(
    file: Path,
    dataset_id: str,
    product_id: str,
    pushing_entity_id: str | None = None,
    staging: bool = False,
    raise_on_upload_error: bool = False,
    save_delivery_json: bool = False,
    max_concurrent_uploads: int = MAX_CONCURRENT_UPLOADS,
    chunk_size_mb: int = DEFAULT_CHUNK_SIZE_MB,
    chunk_concurrency: int = CHUNK_CONCURRENCY,
    dry_run: bool = False,
    show_less: bool = False,
    output: str = "text",
    disable_progress_bar: bool = False,
) -> None:
    """Run the operations of a delivery file in order and publish them as one delivery."""
    with open(file) as f:
        delivery_file = DeliveryFile.model_validate(yaml.safe_load(f))

    response_delivery, delivery = _delivery(
        operations=[operation for operation in delivery_file.delivery],
        ctx=build_context(staging, pushing_entity_id),
        dataset_id=dataset_id,
        product_id=product_id,
        raise_on_upload_error=raise_on_upload_error,
        max_concurrent_uploads=max_concurrent_uploads,
        chunk_size_bytes=megabytes_to_bytes(chunk_size_mb),
        chunk_concurrency=chunk_concurrency,
        dry_run=dry_run,
        disable_progress_bar=disable_progress_bar,
    )
    if save_delivery_json and delivery:
        saving_delivery_file(delivery)

    if output == "json":
        click.echo(
            json.dumps({"delivery_id": response_delivery.delivery_id})
            if show_less
            else response_delivery.model_dump_json(indent=2)
        )
    else:
        click.echo(response_delivery.delivery_id if show_less else f"{response_delivery}")


@cli.group("draft", cls=OrderCommands, no_args_is_help=True)
def draft_group() -> None:
    """Build a delivery in steps: create an empty draft, extend it with operations, then publish it.

    Nothing is published until `draft publish`.
    Keep the delivery ID printed by `draft create`: it is needed to extend and publish the draft.
    """


@draft_group.command("create")
@id_options
@click.option("--dry-run", is_flag=True, help="Validate only. The draft is not saved.")
@click.option(
    "--output",
    type=click.Choice(["text", "json"]),
    default="text",
    show_default=True,
    help="Output format.",
)
@pushing_entity_id_option
@staging_option
@log_level_option
@log_exception_and_exit
def create_draft(
    dataset_id: str,
    product_id: str,
    pushing_entity_id: str | None = None,
    dry_run: bool = False,
    output: str = "text",
    staging: bool = False,
) -> None:
    """Create an empty draft for the dataset. Nothing is uploaded and nothing is published.

    Its delivery ID is printed.
    """
    draft = _create_draft(
        product_id=product_id,
        dataset_id=dataset_id,
        dry_run=dry_run,
        ctx=build_context(staging, pushing_entity_id),
    )
    click.echo(json.dumps({"delivery_id": draft.delivery_id}) if output == "json" else draft.delivery_id)


@draft_group.command("extend")
@optional_file_option
@click.option("--delivery-id", type=str, required=True, help="ID of the draft, from `draft create`.")
@click.option(
    "--operation",
    type=click.Choice(["upload", "delete"]),
    help="Type of the single operation to append: upload or delete.",
)
@click.option(
    "--source",
    type=str,
    multiple=True,
    help=("Only with `--operation`. Local file path (upload) or path inside the dataset (delete). Can be repeated."),
)
@anchor_option
@shared_options
@click.option("--dry-run", is_flag=True, help="Validate only. Nothing is uploaded and the draft is not changed.")
@upload_shared_options
@pushing_entity_id_option
@staging_option
@log_level_option
@log_exception_and_exit
def extend_draft(
    file: Path | None,
    delivery_id: str,
    operation: str | None,
    source: tuple[str, ...],
    anchor: str | None,
    pushing_entity_id: str | None,
    raise_on_upload_error: bool,
    save_delivery_json: bool,
    show_less: bool,
    output: str,
    max_concurrent_uploads: int,
    chunk_size_mb: int,
    chunk_concurrency: int,
    dry_run: bool,
    disable_progress_bar: bool,
    staging: bool,
) -> None:
    """Upload the operations and append them to the draft. Nothing is published.

    Give the operations either with `--file`, or with `--operation` and `--source`.
    """
    _validate_file_or_operation(file, operation, source, anchor)
    operations = _get_operations(file, operation, source, anchor)

    response_delivery, delivery = _extend_draft(
        ctx=build_context(staging, pushing_entity_id),
        delivery_id=delivery_id,
        operations=operations,
        raise_on_upload_error=raise_on_upload_error,
        max_concurrent_uploads=max_concurrent_uploads,
        chunk_size_bytes=megabytes_to_bytes(chunk_size_mb),
        chunk_concurrency=chunk_concurrency,
        dry_run=dry_run,
        disable_progress_bar=disable_progress_bar,
    )
    if save_delivery_json and delivery:
        saving_delivery_file(delivery)

    if output == "json":
        click.echo(
            json.dumps({"delivery_id": response_delivery.delivery_id})
            if show_less
            else response_delivery.model_dump_json(indent=2)
        )
    else:
        click.echo(response_delivery.delivery_id if show_less else f"{response_delivery}")


@draft_group.command("publish")
@click.option("--delivery-id", type=str, required=True, help="ID of the draft, from `draft create`.")
@click.option("--dry-run", is_flag=True, help="Validate only. The draft is not published.")
@pushing_entity_id_option
@staging_option
@log_level_option
@log_exception_and_exit
def publish_draft(
    delivery_id: str,
    pushing_entity_id: str | None,
    dry_run: bool = False,
    staging: bool = False,
) -> None:
    """Publish the draft as it is saved."""
    ctx = build_context(staging, pushing_entity_id)
    delivery = _publish_draft(
        delivery_id=delivery_id,
        dry_run=dry_run,
        ctx=ctx,
    )
    click.echo(message=delivery.get_summary(show_all=False))


@cli.command()
@click.option(
    "--source",
    type=str,
    multiple=True,
    help="Relative or absolute path of a local file. Can be repeated.",
)
@anchor_option
@base_options
@dry_run_option
@upload_shared_options
@pushing_entity_id_option
@staging_option
@log_level_option
@log_exception_and_exit
def upload(
    source: list[str],
    dataset_id: str,
    product_id: str,
    pushing_entity_id: str | None,
    anchor: str | None,
    staging: bool = False,
    save_delivery_json: bool = False,
    raise_on_upload_error: bool = False,
    max_concurrent_uploads: int = MAX_CONCURRENT_UPLOADS,
    chunk_size_mb: int = DEFAULT_CHUNK_SIZE_MB,
    chunk_concurrency: int = CHUNK_CONCURRENCY,
    dry_run: bool = False,
    show_less: bool = False,
    output: str = "text",
    disable_progress_bar: bool = False,
) -> None:
    """Upload local files to a dataset and publish them as a delivery."""
    if not source:
        logger.error("No files added to upload.")
        raise ValueError("No files added to upload.")

    response, delivery = _upload(
        product_id=product_id,
        dataset_id=dataset_id,
        files=files_str_to_file_mappings(source, anchor),
        raise_on_upload_error=raise_on_upload_error,
        max_concurrent_uploads=max_concurrent_uploads,
        chunk_size_bytes=megabytes_to_bytes(chunk_size_mb),
        chunk_concurrency=chunk_concurrency,
        dry_run=dry_run,
        ctx=build_context(staging, pushing_entity_id),
        disable_progress_bar=disable_progress_bar,
    )
    if save_delivery_json and delivery:
        saving_delivery_file(delivery)

    if output == "json":
        click.echo(
            json.dumps({"delivery_id": response.delivery_id}) if show_less else response.model_dump_json(indent=2)
        )
    else:
        click.echo(response.delivery_id if show_less else f"{response}")


@cli.command()
@click.option(
    "--source",
    type=str,
    multiple=True,
    help=(
        "Path of the file inside the dataset, without `product_id/dataset_id`, "
        "for example `subfolder/file.nc`. Can be repeated."
    ),
)
@base_options
@dry_run_option
@pushing_entity_id_option
@staging_option
@log_level_option
@log_exception_and_exit
def delete(
    source: list[str],
    dataset_id: str,
    product_id: str,
    pushing_entity_id: str | None,
    staging: bool = False,
    save_delivery_json: bool = False,
    dry_run: bool = False,
    show_less: bool = False,
    output: str = "text",
) -> None:
    """Delete files from a dataset and publish the deletion as a delivery."""
    if not source:
        logger.error("No files added to delete.")
        raise ValueError("No files added to delete.")

    response, delivery = _delete(
        product_id=product_id,
        dataset_id=dataset_id,
        files=source,
        dry_run=dry_run,
        ctx=build_context(staging, pushing_entity_id),
    )

    if save_delivery_json:
        saving_delivery_file(delivery)

    if output == "json":
        click.echo(
            json.dumps({"delivery_id": response.delivery_id}) if show_less else response.model_dump_json(indent=2)
        )
    else:
        click.echo(response.delivery_id if show_less else f"{response}")


def saving_delivery_file(delivery: Delivery) -> None:
    delivery_output_file_name = f"{delivery.delivery_id}.json"
    logger.info(f"Writing delivery file to {delivery_output_file_name}")
    with open(delivery_output_file_name, "w") as output_file:
        output_file.write(
            delivery.model_dump_json(
                indent=2,
            )
        )


@cli.command()
@click.option("-d", "--delivery-id", help="ID of the delivery.")
@click.option(
    "--delivery-json",
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help="Path to a delivery JSON file saved with `--save-delivery-json`.",
)
@click.option(
    "--show-all",
    is_flag=True,
    help="Show all operations and file statuses. By default, only the summary is shown.",
)
@click.option(
    "--show-less",
    is_flag=True,
    help="Show less output: only print the delivery status.",
)
@click.option(
    "--output",
    type=click.Choice(["text", "json"]),
    default="text",
    show_default=True,
    help="Output format.",
)
@pushing_entity_id_option
@staging_option
@log_level_option
@log_exception_and_exit
def status(
    delivery_id: str | None = None,
    delivery_json: Path | None = None,
    pushing_entity_id: str | None = None,
    staging: bool = False,
    show_all: bool = False,
    show_less: bool = False,
    output: str = "text",
) -> None:
    """Get a delivery, with its status and operations.

    Specify either `--delivery-id` or `--delivery-json`.
    """
    if not delivery_id and not delivery_json:
        raise click.UsageError(message="Specify either --delivery-id or --delivery-json.")
    ctx = build_context(staging, pushing_entity_id)
    if delivery_json:
        try:
            with open(delivery_json) as delivery_file:
                delivery = Delivery.model_validate(json.load(delivery_file))
        except (json.JSONDecodeError, ValidationError) as e:
            raise click.UsageError(f"Invalid delivery json: {e}")
        delivery_id = delivery.delivery_id

    deliveries = get_deliveries(
        delivery_id=delivery_id,
        ctx=ctx,
    )
    delivery = deliveries[0] if deliveries else None
    if not delivery:
        raise ValueError(f"Delivery with id {delivery_id} not found.")
    if output == "json":
        click.echo(json.dumps({"status": delivery.status.value}) if show_less else delivery.model_dump_json(indent=2))
    else:
        click.echo(delivery.status.value if show_less else delivery.get_summary(show_all=show_all))
    if not delivery.is_succesful():
        sys.exit(1)


@cli.command()
@pushing_entity_id_option
@click.option(
    "--timeframe",
    type=click.Choice(["s", "m", "h", "d", "w", "mo", "y", "all"]),
    default="mo",
    show_default=True,
    help="How far back to look: s (second), m (minute), h (hour), d (day), w (week), "
    "mo (30 days), y (365 days) or all (no limit).",
)
@staging_option
@log_level_option
@log_exception_and_exit
def list_deliveries(timeframe: TimeframeLiteral, pushing_entity_id: str | None = None, staging: bool = False) -> None:
    """List the deliveries of your pushing entity created within a timeframe, oldest first."""
    deliveries = get_deliveries(
        ctx=build_context(staging, pushing_entity_id),
        timeframe=timeframe,
    )
    print_list_deliveries(deliveries)


def print_list_deliveries(deliveries: list[Delivery]) -> None:
    if not deliveries:
        click.echo("No deliveries found.")
        return
    click.echo("\nDeliveries:\n")
    for delivery in deliveries:
        click.echo(message=f"{delivery}")


if __name__ == "__main__":
    cli()
