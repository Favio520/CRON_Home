import argparse
import json
import os
import time
from datetime import datetime
from pathlib import Path

import requests


PRODUCT_PAGE_URL = "https://www.ercot.com/mp/data-products/data-product-details?id=NP6-626-CD"
PRODUCT_API_URL = "https://api.ercot.com/api/public-reports/np6-626-cd"
AUTH_URL = "https://ercotb2c.b2clogin.com/ercotb2c.onmicrosoft.com/B2C_1_PUBAPI-ROPC-FLOW/oauth2/v2.0/token"
AUTH_SCOPE = "openid fec253ea-0d06-4272-a5e6-b478baeecd70 offline_access"
AUTH_CLIENT_ID = "fec253ea-0d06-4272-a5e6-b478baeecd70"
DEFAULT_USERNAME = "favi015"
DOTENV_PATH = Path(".env.ercot")
TODAY_FOLDER = datetime.now().strftime("%Y%m%d")
DEFAULT_OUTPUT_DIR = Path("output") / TODAY_FOLDER
TOKEN_CACHE_PATH = Path("output") / "ercot_token_cache.json"
USER_AGENT = "data-extraccion/1.0"


def ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def load_local_env_file() -> None:
    if not DOTENV_PATH.exists():
        return

    for raw_line in DOTENV_PATH.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip("\"'")
        if key and key not in os.environ:
            os.environ[key] = value


def get_username() -> str:
    return os.getenv("ERCOT_USERNAME", DEFAULT_USERNAME)


def get_password() -> str:
    password = os.getenv("ERCOT_PASSWORD")
    if not password:
        raise RuntimeError(
            "Falta ERCOT_PASSWORD. Define tu password del portal ERCOT como variable de entorno."
        )
    return password


def get_subscription_key() -> str:
    subscription_key = os.getenv("ERCOT_SUBSCRIPTION_KEY")
    if not subscription_key:
        raise RuntimeError(
            "Falta ERCOT_SUBSCRIPTION_KEY. Define tu Primary key o Secondary key del portal ERCOT."
        )
    return subscription_key


def load_cached_token() -> str | None:
    if not TOKEN_CACHE_PATH.exists():
        return None

    try:
        data = json.loads(TOKEN_CACHE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None

    id_token = data.get("id_token")
    expires_at = data.get("expires_at", 0)
    if id_token and time.time() < expires_at - 60:
        return id_token
    return None


def save_token_cache(id_token: str, expires_in: int) -> None:
    ensure_dir(TOKEN_CACHE_PATH.parent)
    payload = {
        "id_token": id_token,
        "expires_at": int(time.time()) + int(expires_in),
    }
    TOKEN_CACHE_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def request_new_id_token() -> str:
    params = {
        "username": get_username(),
        "password": get_password(),
        "grant_type": "password",
        "scope": AUTH_SCOPE,
        "client_id": AUTH_CLIENT_ID,
        "response_type": "id_token",
    }
    headers = {
        "User-Agent": USER_AGENT,
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept": "application/json",
    }

    response = requests.post(AUTH_URL, params=params, data="", headers=headers, timeout=60)
    try:
        payload = response.json()
    except ValueError:
        payload = {"raw_response": response.text}

    if response.status_code >= 400:
        raise RuntimeError(
            "ERCOT devolvio un error al autenticar. "
            f"HTTP {response.status_code}. Respuesta: {payload}"
        )

    id_token = payload.get("id_token")
    expires_in = int(payload.get("expires_in", 3600))
    if not id_token:
        raise RuntimeError(f"No se obtuvo id_token desde ERCOT: {payload}")

    save_token_cache(id_token, expires_in)
    return id_token


def get_id_token(force_refresh: bool = False) -> str:
    if not force_refresh:
        cached_token = load_cached_token()
        if cached_token:
            return cached_token
    return request_new_id_token()


def build_api_headers(force_refresh_token: bool = False) -> dict:
    return {
        "User-Agent": USER_AGENT,
        "Accept": "application/zip, text/csv, application/json, application/octet-stream, */*",
        "Ocp-Apim-Subscription-Key": get_subscription_key(),
        "Authorization": f"Bearer {get_id_token(force_refresh=force_refresh_token)}",
    }


def api_get(
    url: str,
    *,
    params: dict | None = None,
    force_refresh_token: bool = False,
) -> requests.Response:
    headers = build_api_headers(force_refresh_token=force_refresh_token)
    response = requests.get(url, headers=headers, params=params, timeout=60)
    if response.status_code == 401 and not force_refresh_token:
        print("Token expirado o invalido. Solicitando uno nuevo...")
        return api_get(url, params=params, force_refresh_token=True)
    response.raise_for_status()
    return response


def fetch_product_metadata() -> dict:
    response = api_get(PRODUCT_API_URL)
    return response.json()


def assert_product_available() -> None:
    metadata = fetch_product_metadata()
    status = str(metadata.get("status", "")).strip()
    if status.lower() == "inactive":
        raise RuntimeError(
            "El producto NP6-626-CD figura como Inactive en ERCOT y hoy no expone descargas por API."
        )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Intenta descargar el ultimo ZIP disponible del producto ERCOT NP6-626-CD."
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help=f"Directorio de salida. Default: {DEFAULT_OUTPUT_DIR}",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    load_local_env_file()
    ensure_dir(args.output_dir)

    print(f"Producto: {PRODUCT_PAGE_URL}")
    assert_product_available()
    raise RuntimeError("NP6-626-CD no tiene una descarga disponible por API en este momento.")


if __name__ == "__main__":
    main()
