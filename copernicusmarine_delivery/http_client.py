import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from copernicusmarine_delivery.environment_variables import ALLOW_HTTP

_retry_strategy = Retry(
    total=5,
    connect=3,
    backoff_factor=1,
    status_forcelist=[429, 500, 502, 503, 504],
    allowed_methods=None,
)

_adapter = HTTPAdapter(max_retries=_retry_strategy)

http_client = requests.Session()
http_client.mount("https://", _adapter)
if ALLOW_HTTP:
    http_client.mount("http://", _adapter)


class AuthHttpClient:
    def __init__(self):
        """Get a requests.Session that retries more errors."""
        # Retry all with two retries
        # intent0, 0s, intent1, 1s, intent2
        auth_retry_strategy = Retry(
            total=2,
            connect=3,
            backoff_factor=0.5,
            status_forcelist=None,
            allowed_methods=None,
        )
        auth_adapter = HTTPAdapter(max_retries=auth_retry_strategy)
        auth_http_client = requests.Session()
        auth_http_client.mount("https://", auth_adapter)
        if ALLOW_HTTP:
            auth_http_client.mount("http://", auth_adapter)
        self.session = auth_http_client

    def __enter__(self):
        return self.session

    def __exit__(self, exc_type, exc_value, traceback):
        self.session.close()
