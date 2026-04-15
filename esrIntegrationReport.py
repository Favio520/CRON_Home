import argparse
import json
import os
import time
from datetime import datetime
from pathlib import Path

import requests


PRODUCT_PAGE_URL = "https://www.ercot.com/mp/data-products/data-product-details?id=NP4-765-ER"
PRODUCT_API_URL = "https://api.ercot.com/api/public-reports/np4-765-er"
API_ARCHIVE_URL = "https://api.ercot.com/api/public-reports/archive/np4-765-er"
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


def sanitize_name(name: str) -> str:
    return name.replace("\\", "_").replace("/", "_")


def normalize_pdf_name(name: str, fallback_name: str) -> str:
    candidate = name.strip() or fallback_name.strip() or "np4-765-er-latest.pdf"
    lower_candidate = candidate.lower()
    rpt_index = lower_candidate.find("rpt.")

    if rpt_index >= 0:
        candidate = candidate[rpt_index:]

    if not candidate.lower().endswith(".pdf"):
        candidate = f"{candidate}.pdf"

    return sanitize_name(candidate)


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
        "Accept": "application/pdf, application/json, application/octet-stream, */*",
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


def save_response_content(response: requests.Response, output_dir: Path, fallback_name: str) -> Path:
    ensure_dir(output_dir)
    content_type = (response.headers.get("Content-Type") or "").lower()
    disposition = response.headers.get("Content-Disposition") or ""
    filename = disposition.split("filename=")[-1].strip("\"' ") if "filename=" in disposition else ""

    if "pdf" in content_type or response.content[:4] == b"%PDF":
        pdf_name = normalize_pdf_name(filename, fallback_name)
        pdf_path = output_dir / pdf_name
        pdf_path.write_bytes(response.content)
        print(f"PDF descargado: {pdf_path}")
        return pdf_path

    try:
        payload = response.json()
    except ValueError:
        payload = None

    if payload is not None:
        json_path = output_dir / f"{sanitize_name(fallback_name)}.json"
        json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(f"JSON guardado para inspeccion: {json_path}")
        return json_path

    raw_path = output_dir / f"{sanitize_name(fallback_name)}.bin"
    raw_path.write_bytes(response.content)
    print(f"Respuesta guardada para inspeccion manual: {raw_path}")
    return raw_path


def fetch_product_metadata() -> dict:
    response = api_get(PRODUCT_API_URL)
    return response.json()


def fetch_archive_page(page: int, page_size: int) -> dict:
    response = api_get(API_ARCHIVE_URL, params={"page": page, "size": page_size})
    return response.json()


def is_pdf_candidate(item: dict) -> bool:
    friendly_name = str(item.get("friendlyName", "")).lower()
    constructed_name = str(item.get("constructedName", "")).lower()

    # Este producto publica solo PDF, pero los friendlyName del archive
    # no siempre incluyen la extension, por eso aceptamos cualquier entrada
    # con nombre utilizable y validamos el contenido al descargar.
    return bool(friendly_name or constructed_name)


def select_pdf_archives(limit: int, page_size: int) -> list[dict]:
    selected: list[dict] = []
    page = 1

    while len(selected) < limit:
        payload = fetch_archive_page(page=page, page_size=page_size)
        archives = payload.get("archives", [])
        if not archives:
            break

        for item in archives:
            if not is_pdf_candidate(item):
                continue
            selected.append(item)
            if len(selected) >= limit:
                break

        meta = payload.get("_meta", {})
        total_pages = int(meta.get("totalPages", page))
        if page >= total_pages:
            break
        page += 1

    return selected


def download_archives(archives: list[dict], output_dir: Path) -> list[Path]:
    downloaded_files: list[Path] = []

    for item in archives:
        doc_id = item.get("docId")
        post_datetime = item.get("postDatetime")
        link = item.get("_links", {}).get("endpoint", {}).get("href")
        fallback_name = (
            str(item.get("friendlyName"))
            or str(item.get("constructedName"))
            or f"np4-765-er-{doc_id or 'latest'}"
        )
        if not doc_id or not link:
            continue

        print(f"Descargando docId={doc_id} publicado={post_datetime}")
        response = api_get(link)
        downloaded_files.append(save_response_content(response, output_dir, fallback_name))

    return downloaded_files


def get_latest_bundle_endpoint() -> str:
    payload = fetch_product_metadata()
    bundle_link = payload.get("_links", {}).get("bundle", {}).get("href")
    if bundle_link:
        return bundle_link
    raise RuntimeError("No se encontro el endpoint bundle en la metadata del producto.")


def download_latest_archive_pdf(output_dir: Path, limit: int, page_size: int) -> list[Path]:
    archives = select_pdf_archives(limit=limit, page_size=page_size)
    if not archives:
        print("No se encontraron PDFs en el archive. Intentando artifact actual...")
        return download_latest_artifact(output_dir)
    return download_archives(archives, output_dir)


def download_latest_artifact(output_dir: Path) -> list[Path]:
    bundle_url = get_latest_bundle_endpoint()
    print(f"Descargando bundle actual: {bundle_url}")
    response = api_get(bundle_url)
    return [save_response_content(response, output_dir, "np4-765-er-latest")]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Descarga el ultimo PDF disponible del producto ERCOT NP4-765-ER."
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help=f"Directorio de salida. Default: {DEFAULT_OUTPUT_DIR}",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=1,
        help="Cuantos PDFs del archive descargar. Default: 1",
    )
    parser.add_argument(
        "--page-size",
        type=int,
        default=100,
        help="Tamano de pagina al consultar el archive. Default: 100",
    )
    parser.add_argument(
        "--latest-artifact",
        action="store_true",
        help="Descarga el artifact actual del producto en vez de consultar el archive primero.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    load_local_env_file()
    ensure_dir(args.output_dir)

    print(f"Producto: {PRODUCT_PAGE_URL}")

    if args.latest_artifact:
        files = download_latest_artifact(args.output_dir)
    else:
        files = download_latest_archive_pdf(args.output_dir, limit=args.limit, page_size=args.page_size)

    if files:
        print(f"Archivos generados: {len(files)}")
    else:
        print("No se generaron archivos.")


if __name__ == "__main__":
    main()
