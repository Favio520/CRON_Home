import argparse
import zipfile
from datetime import datetime
from pathlib import Path

import requests


PRODUCT_PAGE_URL = "https://www.ercot.com/mp/data-products/data-product-details?id=NP6-626-CD"
REPORT_TYPE_ID = "12359"
REPORT_LIST_URL = (
    "https://www.ercot.com/misapp/servlets/IceDocListJsonWS?reportTypeId="
    f"{REPORT_TYPE_ID}"
)
REPORT_DOWNLOAD_URL = "https://www.ercot.com/misdownload/servlets/mirDownload?doclookupId="
TODAY_FOLDER = datetime.now().strftime("%Y%m%d")
DEFAULT_OUTPUT_DIR = Path("Data_Preparation") / TODAY_FOLDER
USER_AGENT = "data-extraccion/1.0"


def ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def sanitize_name(name: str) -> str:
    return name.replace("\\", "_").replace("/", "_")


def normalize_zip_name(name: str, fallback_name: str) -> str:
    candidate = name.strip() or fallback_name.strip() or "np6-626-cd-latest.zip"
    lowered = candidate.lower()

    for marker in ("cdr.", "rpt."):
        marker_index = lowered.find(marker)
        if marker_index >= 0:
            candidate = candidate[marker_index:]
            break

    if not candidate.lower().endswith(".zip"):
        candidate = f"{candidate}.zip"
    return sanitize_name(candidate)


def get_headers(accept: str = "*/*") -> dict:
    return {
        "User-Agent": USER_AGENT,
        "Accept": accept,
    }


def fetch_report_list() -> list[dict]:
    response = requests.get(
        REPORT_LIST_URL,
        headers=get_headers("application/json, */*"),
        timeout=60,
    )
    response.raise_for_status()
    payload = response.json()
    documents = payload.get("ListDocsByRptTypeRes", {}).get("DocumentList", [])
    return [item.get("Document", {}) for item in documents if item.get("Document")]


def select_latest_csv_document(documents: list[dict]) -> dict:
    csv_documents = [
        document
        for document in documents
        if "_csv" in str(document.get("FriendlyName", "")).lower()
        or "_csv" in str(document.get("ConstructedName", "")).lower()
    ]
    if not csv_documents:
        raise RuntimeError("No se encontraron archivos CSV para NP6-626-CD.")

    return max(csv_documents, key=lambda document: str(document.get("PublishDate", "")))


def save_zip_response(response: requests.Response, output_dir: Path, fallback_name: str) -> Path:
    ensure_dir(output_dir)
    content_type = (response.headers.get("Content-Type") or "").lower()
    disposition = response.headers.get("Content-Disposition") or ""
    filename = disposition.split("filename=")[-1].strip("\"' ") if "filename=" in disposition else ""

    if "zip" not in content_type and response.content[:4] != b"PK\x03\x04":
        raise RuntimeError(
            f"Se esperaba un ZIP y ERCOT devolvio Content-Type={content_type or 'desconocido'}."
        )

    zip_name = normalize_zip_name(filename, fallback_name)
    zip_path = output_dir / zip_name
    zip_path.write_bytes(response.content)
    print(f"ZIP descargado: {zip_path}")
    return zip_path


def extract_csv_files(zip_path: Path, output_dir: Path) -> list[Path]:
    extracted_paths: list[Path] = []
    with zipfile.ZipFile(zip_path) as archive:
        for member in archive.namelist():
            if not member.lower().endswith(".csv"):
                continue

            csv_name = sanitize_name(Path(member).name)
            csv_path = output_dir / csv_name
            csv_path.write_bytes(archive.read(member))
            extracted_paths.append(csv_path)
            print(f"CSV extraido: {csv_path}")

    if not extracted_paths:
        raise RuntimeError(f"El ZIP descargado no contiene archivos CSV: {zip_path}")
    return extracted_paths


def download_latest_csv_zip(output_dir: Path) -> Path:
    documents = fetch_report_list()
    if not documents:
        raise RuntimeError("La pagina de ERCOT no devolvio archivos para NP6-626-CD.")

    latest = select_latest_csv_document(documents)
    doc_id = latest.get("DocID")
    publish_date = latest.get("PublishDate")
    constructed_name = str(latest.get("ConstructedName") or "")
    fallback_name = constructed_name or f"np6-626-cd-{doc_id or 'latest'}"

    if not doc_id:
        raise RuntimeError("El ultimo archivo CSV de NP6-626-CD no trae DocID.")

    print(f"Descargando docId={doc_id} publicado={publish_date}")
    response = requests.get(
        f"{REPORT_DOWNLOAD_URL}{doc_id}",
        headers=get_headers("application/zip, application/octet-stream, */*"),
        timeout=60,
    )
    response.raise_for_status()
    return save_zip_response(response, output_dir, fallback_name)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Descarga el ultimo ZIP CSV disponible del producto ERCOT NP6-626-CD."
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
    ensure_dir(args.output_dir)

    print(f"Producto: {PRODUCT_PAGE_URL}")
    zip_path = download_latest_csv_zip(args.output_dir)
    csv_paths = extract_csv_files(zip_path, args.output_dir)

    print(f"Archivo ZIP generado: {zip_path}")
    for csv_path in csv_paths:
        print(f"Archivo CSV generado: {csv_path}")


if __name__ == "__main__":
    main()
