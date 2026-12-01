# Credentials

## Account

You need a **Copernicus Marine account** configured as your **Pushing Entity** in order to deliver data to the MDS.

If you do not have one, please contact the MDS Service Desk.

## Passing the credentials

There are two ways to pass your credentials. If both are available, the environment variables take precedence.

### Option 1: environment variables

You should set the following environment variables before running the `copernicusmarine-delivery` tool:

- `COPERNICUSMARINE_SERVICE_USERNAME`: your account username.
- `COPERNICUSMARINE_SERVICE_PASSWORD`: your account password.

Example:

```bash
# Store credentials in a .env file:
vim .env
export COPERNICUSMARINE_SERVICE_USERNAME="my-pe-account"
export COPERNICUSMARINE_SERVICE_PASSWORD="*************"

# Then use it:
source .env
copernicusmarine-delivery --help
```

### Option 2: the Copernicus Marine credentials file

If the environment variables are not set, `copernicusmarine-delivery` reads your credentials from the `.copernicusmarine-credentials` file.

This is the same file created by the [`copernicusmarine login`](https://toolbox-docs.marine.copernicus.eu/en/stable/usage/login-usage.html#command-login) command of the Copernicus Marine Toolbox. If you already use the toolbox, you do not need to configure anything else:

```bash
copernicusmarine login
copernicusmarine-delivery list-deliveries
```

The file location defaults to `~/.copernicusmarine/.copernicusmarine-credentials`, unless the `COPERNICUSMARINE_CREDENTIALS_DIRECTORY` environment variable is set. In that case, the file is read from `$COPERNICUSMARINE_CREDENTIALS_DIRECTORY/.copernicusmarine-credentials`.

Make sure the account stored in the file is your **Pushing Entity** account (see [Account](#account)).

```{warning}
**Legacy credentials are not supported.** The toolbox also recognizes legacy configurations (`~/motuclient/motuclient-python.ini`, `~/.netrc` and `~/_netrc`) for its own `get` and `subset` commands. `copernicusmarine-delivery` does **not** read them. Only the `.copernicusmarine-credentials` file written by `copernicusmarine login`, or the environment variables, are supported.
```
