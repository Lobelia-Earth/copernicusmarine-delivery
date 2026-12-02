import base64
import configparser
import os
import pathlib

ALLOW_HTTP = bool(os.getenv("ALLOW_HTTP"))
COPERNICUSMARINE_SERVICE_PUSHING_ENTITY_ID = os.getenv("COPERNICUSMARINE_SERVICE_PUSHING_ENTITY_ID", None)
# This becomes the default for Python interface. CLI defaults to INFO in the OPTION definition.
COPERNICUSMARINE_SERVICE_LOG_LEVEL = os.getenv("COPERNICUSMARINE_SERVICE_LOG_LEVEL", "WARNING").upper()

COPERNICUSMARINE_CREDENTIALS_DIRECTORY = os.getenv("COPERNICUSMARINE_CREDENTIALS_DIRECTORY")
DEFAULT_CLIENT_BASE_DIRECTORY: pathlib.Path = (
    pathlib.Path(COPERNICUSMARINE_CREDENTIALS_DIRECTORY)
    if COPERNICUSMARINE_CREDENTIALS_DIRECTORY
    else pathlib.Path.home()
) / ".copernicusmarine"
DEFAULT_CLIENT_CREDENTIALS_FILENAME = ".copernicusmarine-credentials"


def _load_credentials_from_copernicus_marine_configuration_file(
    configuration_filename: pathlib.Path,
) -> tuple[str, str] | None:
    with open(configuration_filename) as configuration_file:
        configuration_string = base64.standard_b64decode(configuration_file.read()).decode("utf8")
    config = configparser.RawConfigParser()
    config.read_string(configuration_string)
    username = config.get("credentials", "username")
    password = config.get("credentials", "password")
    if username and password:
        return username, password


def get_copernicusmarine_credentials() -> tuple[str, str]:
    """
    1. Check for environment variables.
    2. Then for copernicusmarine credentials file.
    3. Raise ValueError
    """
    environ_username = os.getenv("COPERNICUSMARINE_SERVICE_USERNAME")
    environ_password = os.getenv("COPERNICUSMARINE_SERVICE_PASSWORD")
    if environ_username and environ_password:
        return environ_username, environ_password

    copernicus_marine_configuration_file = (
        pathlib.Path(COPERNICUSMARINE_CREDENTIALS_DIRECTORY or DEFAULT_CLIENT_BASE_DIRECTORY)
        / DEFAULT_CLIENT_CREDENTIALS_FILENAME
    )
    if copernicus_marine_configuration_file.exists() and (
        credentials_from_config_file := _load_credentials_from_copernicus_marine_configuration_file(
            copernicus_marine_configuration_file
        )
    ):
        return credentials_from_config_file

    raise ValueError(
        "Credentials not set! Either set them by environment (COPERNICUSMARINE_SERVICE_USERNAME, COPERNICUSMARINE_SERVICE_PASSWORD), "
        f"or use the copernicusmarine toolbox `login` command. Refer to the Credentials section in the documentation."
    )
