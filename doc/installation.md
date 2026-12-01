# Installation

## With pip

You can install the toolbox with pip:

```bash
pip install copernicusmarine-delivery
```

Similarly, if your environment prevents you from installing with the system's pip, you can install it in a [virtual environment](https://docs.python.org/3/library/venv.html):

```bash
python -m venv .venv
source .venv/bin/activate
pip install copernicusmarine-delivery
```

Then, check that the installation was successful by running:

```bash
copernicusmarine-delivery --help
```

or

```bash
cm-de --help
```

Or in your Python environment:

```python
import copernicusmarine_delivery

print(copernicusmarine_delivery.__version__)
```

## With conda

You can also install the package with conda:

```bash
conda install -c conda-forge copernicusmarine-delivery
```

To upgrade the package, you can run:

```bash
conda update -c conda-forge copernicusmarine-delivery
```

## Domains required by the Copernicus Marine Delivery

To be able to use the Copernicus Marine Services, you need to be able to access those domains:

- https://auth.marine.copernicus.eu: for the authentication process.
- https://s3.lcj1-1.cloudferro.com: for uploading data to the ingestion bucket.
- https://opdv-api.marine.copernicus.eu: for the production API this tool relies on.
- https://opdv-api-dta.marine.copernicus.eu: for the staging API (used with the `--staging` flag).

### Test connection

To check if you are able to access them, you can try the `list-deliveries` command once the tool has been installed:

```bash
copernicusmarine-delivery list-deliveries
```

If no error is shown (no deliveries does not mean an error), it means that there is access to the production addresses above. To check the staging API, add `--staging` to the command.

#### Python test

If you wish to specifically test the connection to ``https://opdv-api.marine.copernicus.eu`` or ``https://s3.lcj1-1.cloudferro.com``, you can run the following Python or shell scripts.

First, open a Python console in the same environment as you would run your script:

```
python
```

Then, run a request and check that the result is as expected:

```python
import requests

response = requests.get("https://opdv-api.marine.copernicus.eu/v1/.well-known/config")
response.raise_for_status()

print(response.json())
```

You should see something along these lines:

```
{'oidc_config': [...], 'api_limits': {'max_number_of_files_per_delivery': 10000, 'max_delivery_size_gb': 200.0, 'max_file_size_gb': 70.0}}
```

For the ingestion buckets, try a head request to the endpoint url:

```python
import requests

response = requests.head("https://s3.lcj1-1.cloudferro.com")
response.raise_for_status()

print(response)
```

If successful, you should see something along these lines:

```
<Response [200]>
```

#### Bash test

Alternatively, if you do not wish to use Python, you can try the following in a terminal:

```bash
 curl -X GET https://opdv-api.marine.copernicus.eu/v1/.well-known/config
```

and

```bash
curl -I https://s3.lcj1-1.cloudferro.com
```

If any of these commands does not execute successfully please contact the MDS Service Desk as they are necessary for the toolbox usage.
