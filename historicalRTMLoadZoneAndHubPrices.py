import argparse
import io
import json
import zipfile
from datetime import datetime
from pathlib import Path

import requests


PRODUCT_PAGE_URL = "https://www.ercot.com/mp/data-products/data-product-details?id=NP6-785-ER"
REPORT_TYPE_ID = "13061"
MIS_LIST_URL = "https://www.ercot.com/misapp/servlets/IceDocListJsonWS"
MIS_DOWNLOAD_URL = "https://www.ercot.com/misdownload/servlets/mirDownload"
TODAY_FOLDER = datetime.now().strftime("%Y%m%d")
DEFAULT_OUTPUT_DIR = Path("Data_Preparation") / TODAY_FOLDER / "NP6-785-ER, Historical RTM Load Zone and Hub Prices"
USER_AGENT = "data-extraccion/1.0"


def ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def sanitize_name(name: str) -> str:
    return name.replace("\\", "_").replace("/", "_")


def http_get(url: str, *, params: dict | None = None, stream: bool = False) -> requests.Response:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json, application/zip, application/octet-stream, */*",
    }
    response = requests.get(url, params=params, headers=headers, timeout=60, stream=stream)
    response.raise_for_status()
    return response


def get_document_list() -> list[dict]:
    response = http_get(MIS_LIST_URL, params={"reportTypeId": REPORT_TYPE_ID})
    payload = response.json()

    documents = payload.get("ListDocsByRptTypeRes", {}).get("DocumentList", [])
    if not isinstance(documents, list):
        raise RuntimeError("La respuesta del MIS no trajo una lista de documentos valida.")
    return documents


def normalize_document(item: dict) -> dict:
    doc = item.get("Document", item)
    if not isinstance(doc, dict):
        return {}

    doc_id = str(doc.get("DocID", "")).strip()
    constructed_name = str(doc.get("ConstructedName", "")).strip()
    friendly_name = str(doc.get("FriendlyName", "")).strip()
    publish_date = str(doc.get("PublishDate", "")).strip()

    return {
        "doc_id": doc_id,
        "constructed_name": constructed_name,
        "friendly_name": friendly_name,
        "publish_date": publish_date,
    }


def select_first_zip_document() -> dict:
    normalized_docs = [normalize_document(item) for item in get_document_list()]
    zip_docs = [
        doc
        for doc in normalized_docs
        if doc.get("doc_id")
        and (
            doc.get("constructed_name", "").lower().endswith(".zip")
            or doc.get("friendly_name", "").lower().endswith(".zip")
            or ".zip" in doc.get("constructed_name", "").lower()
            or ".zip" in doc.get("friendly_name", "").lower()
        )
    ]

    if not zip_docs:
        raise RuntimeError(
            "No se encontro ningun ZIP en la lista MIS para el reportTypeId 13061."
        )

    zip_docs.sort(
        key=lambda doc: (
            doc.get("publish_date", ""),
            doc.get("doc_id", ""),
        ),
        reverse=True,
    )
    return zip_docs[0]


def extract_zip_bytes(zip_bytes: bytes, output_dir: Path, zip_name: str) -> list[Path]:
    ensure_dir(output_dir)
    extracted_files: list[Path] = []

    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as archive:
        for member in archive.infolist():
            if member.is_dir():
                continue

            target_path = output_dir / sanitize_name(Path(member.filename).name)
            with archive.open(member) as source, open(target_path, "wb") as target:
                target.write(source.read())

            extracted_files.append(target_path)
            print(f"Archivo extraido desde {zip_name}: {target_path}")

    return extracted_files


def download_first_zip(output_dir: Path) -> list[Path]:
    document = select_first_zip_document()
    doc_id = document["doc_id"]
    publish_date = document["publish_date"]
    constructed_name = document["constructed_name"] or f"{doc_id}.zip"

    print(
        f"Descargando primer ZIP docId={doc_id} "
        f"publicado={publish_date} nombre={constructed_name}"
    )

    response = http_get(MIS_DOWNLOAD_URL, params={"doclookupId": doc_id})
    zip_bytes = response.content

    if zip_bytes[:4] != b"PK\x03\x04":
        content_type = (response.headers.get("Content-Type") or "").lower()
        raise RuntimeError(
            "La descarga desde MIS no devolvio un ZIP valido. "
            f"Content-Type recibido: {content_type or 'desconocido'}"
        )

    ensure_dir(output_dir)
    zip_path = output_dir / sanitize_name(constructed_name)
    zip_path.write_bytes(zip_bytes)
    print(f"ZIP descargado: {zip_path}")

    extracted_files = extract_zip_bytes(zip_bytes, output_dir, constructed_name)
    return [zip_path, *extracted_files]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Descarga el ZIP mas reciente del reporte historico ERCOT NP6-785-ER "
            "desde MIS y extrae su contenido."
        )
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
    print(f"Fuente MIS: {MIS_LIST_URL}?reportTypeId={REPORT_TYPE_ID}")

    files = download_first_zip(args.output_dir)

    if files:
        print(f"Archivos generados: {len(files)}")
    else:
        print("No se generaron archivos.")


if __name__ == "__main__":
    main()
