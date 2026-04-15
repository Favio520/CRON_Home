# 30 request x minuto
# Posibilidad de cuenta baneada
import argparse
import io
import json
import os
import time
import zipfile
from datetime import datetime
from pathlib import Path

import requests


PRODUCT_PAGE_URL = "https://www.ercot.com/mp/data-products/data-product-details?id=NP4-742-CD"
PRODUCT_API_URL = "https://api.ercot.com/api/public-reports/np4-742-cd"
API_ARCHIVE_URL = "https://api.ercot.com/api/public-reports/archive/np4-742-cd"
AUTH_URL = "https://ercotb2c.b2clogin.com/ercotb2c.onmicrosoft.com/B2C_1_PUBAPI-ROPC-FLOW/oauth2/v2.0/token"
AUTH_SCOPE = "openid fec253ea-0d06-4272-a5e6-b478baeecd70 offline_access"
AUTH_CLIENT_ID = "fec253ea-0d06-4272-a5e6-b478baeecd70"
DEFAULT_USERNAME = "favi015"
DOTENV_PATH = Path(".env.ercot")
TODAY_FOLDER = datetime.now().strftime("%Y%m%d")
DEFAULT_OUTPUT_DIR = (
    Path("output")
    / TODAY_FOLDER
    / "NP4-742-CD - Wind Power Production - Hourly Averaged Actual and Forecasted Values by Geographical Region"
)
DEFAULT_ZIP_DIR = Path("data") / "ercot_zips"
TOKEN_CACHE_PATH = Path("output") / "ercot_token_cache.json"
USER_AGENT = "data-extraccion/1.0"


def ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def sanitize_name(name: str) -> str:
    return name.replace("\\", "_").replace("/", "_")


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

    # Dejamos 60s de margen para no reutilizar un token casi vencido.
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


def extract_csvs_from_zip_bytes(zip_bytes: bytes, output_dir: Path, zip_name: str) -> list[Path]:
    ensure_dir(output_dir)
    extracted_files: list[Path] = []

    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as archive:
        members = archive.namelist()
        csv_members = [member for member in members if member.lower().endswith(".csv")]

        if not csv_members:
            print(f"{zip_name}: no se encontraron CSV dentro del ZIP.")
            return extracted_files

        for member in csv_members:
            target_path = output_dir / sanitize_name(Path(member).name)
            with archive.open(member) as source, open(target_path, "wb") as target:
                target.write(source.read())
            extracted_files.append(target_path)
            print(f"CSV extraido: {target_path}")

    return extracted_files


def extract_csvs_from_local_zips(zip_dir: Path, output_dir: Path) -> list[Path]:
    ensure_dir(output_dir)
    zip_files = sorted(zip_dir.glob("*.zip"))

    if not zip_files:
        print(f"No se encontraron archivos .zip en {zip_dir}")
        return []

    extracted: list[Path] = []
    for zip_path in zip_files:
        print(f"Procesando ZIP local: {zip_path}")
        extracted.extend(extract_csvs_from_zip_bytes(zip_path.read_bytes(), output_dir, zip_path.name))

    return extracted


def save_response_content(response: requests.Response, output_dir: Path) -> list[Path]:
    ensure_dir(output_dir)
    content_type = (response.headers.get("Content-Type") or "").lower()
    disposition = response.headers.get("Content-Disposition") or ""
    filename = disposition.split("filename=")[-1].strip("\"' ") if "filename=" in disposition else ""

    if "zip" in content_type or response.content[:4] == b"PK\x03\x04":
        zip_name = filename or "ercot_latest.zip"
        zip_path = output_dir / sanitize_name(zip_name)
        zip_path.write_bytes(response.content)
        print(f"ZIP descargado: {zip_path}")
        return extract_csvs_from_zip_bytes(response.content, output_dir, zip_name)

    if "csv" in content_type:
        csv_name = filename or "ercot_latest.csv"
        csv_path = output_dir / sanitize_name(csv_name)
        csv_path.write_bytes(response.content)
        print(f"CSV descargado: {csv_path}")
        return [csv_path]

    try:
        payload = response.json()
    except ValueError:
        payload = None

    if payload is not None:
        json_name = filename or "ercot_response.json"
        if not json_name.lower().endswith(".json"):
            json_name = f"{json_name}.json"
        json_path = output_dir / sanitize_name(json_name)
        json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(f"JSON guardado para inspeccion: {json_path}")
        return [json_path]

    raw_path = output_dir / "ercot_response.bin"
    raw_path.write_bytes(response.content)
    print(f"Respuesta guardada para inspeccion manual: {raw_path}")
    return [raw_path]


def fetch_product_metadata() -> dict:
    response = api_get(PRODUCT_API_URL)
    return response.json()


def get_artifact_endpoint() -> str:
    payload = fetch_product_metadata()
    artifacts = payload.get("artifacts", [])
    if not artifacts:
        raise RuntimeError(f"No se encontraron artifacts para {PRODUCT_API_URL}")

    endpoint = artifacts[0].get("_links", {}).get("endpoint", {}).get("href")
    if not endpoint:
        raise RuntimeError("No se encontro el endpoint del artifact en la metadata del producto.")
    return endpoint


def download_latest_artifact(output_dir: Path) -> list[Path]:
    artifact_url = get_artifact_endpoint()
    print(f"Descargando artifact: {artifact_url}")
    response = api_get(artifact_url)
    return save_response_content(response, output_dir)


def fetch_archive_page(page: int, page_size: int) -> dict:
    response = api_get(API_ARCHIVE_URL, params={"page": page, "size": page_size})
    return response.json()


def select_csv_archives(limit: int, page_size: int) -> list[dict]:
    selected: list[dict] = []
    page = 1

    while len(selected) < limit:
        payload = fetch_archive_page(page=page, page_size=page_size)
        archives = payload.get("archives", [])
        if not archives:
            break

        for item in archives:
            friendly_name = str(item.get("friendlyName", "")).lower()
            if "csv" not in friendly_name and "zip" not in friendly_name:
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
    all_files: list[Path] = []

    for item in archives:
        doc_id = item.get("docId")
        post_datetime = item.get("postDatetime")
        link = item.get("_links", {}).get("endpoint", {}).get("href")
        if not doc_id or not link:
            continue

        print(f"Descargando docId={doc_id} publicado={post_datetime}")
        response = api_get(link)
        all_files.extend(save_response_content(response, output_dir))

    return all_files


def download_csv_archives(output_dir: Path, limit: int, page_size: int) -> list[Path]:
    archives = select_csv_archives(limit=limit, page_size=page_size)
    if not archives:
        print("No se encontraron archivos CSV o ZIP en el archive.")
        return []
    return download_archives(archives, output_dir)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Descarga el artefacto mas reciente del producto ERCOT NP4-742-CD "
            "o extrae solo los CSV desde ZIP locales."
        )
    )
    parser.add_argument(
        "--from-local-zips",
        action="store_true",
        help="Extrae CSV desde archivos .zip ya descargados localmente.",
    )
    parser.add_argument(
        "--zip-dir",
        type=Path,
        default=DEFAULT_ZIP_DIR,
        help=f"Directorio con ZIP locales. Default: {DEFAULT_ZIP_DIR}",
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
        help="Cuantos ZIP/CSV del archive descargar. Default: 1",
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
        help="Descarga el artifact actual del producto en vez de consultar el archive.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    load_local_env_file()
    ensure_dir(args.output_dir)

    print(f"Producto: {PRODUCT_PAGE_URL}")

    if args.from_local_zips:
        files = extract_csvs_from_local_zips(args.zip_dir, args.output_dir)
    elif args.latest_artifact:
        files = download_latest_artifact(args.output_dir)
    else:
        files = download_csv_archives(args.output_dir, limit=args.limit, page_size=args.page_size)

    if files:
        print(f"Archivos generados: {len(files)}")
    else:
        print("No se generaron archivos.")


if __name__ == "__main__":
    main()
