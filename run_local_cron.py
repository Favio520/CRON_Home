from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "local_cron_jobs.json"


def resolve_project_path(path_value: str | Path) -> Path:
    path = Path(path_value)
    return path if path.is_absolute() else PROJECT_ROOT / path


def load_config(config_path: Path) -> dict:
    if not config_path.is_file():
        raise FileNotFoundError(f"No existe el archivo de configuracion: {config_path}")
    return json.loads(config_path.read_text(encoding="utf-8"))


def get_jobs(config: dict) -> dict:
    jobs = config.get("jobs", {})
    if not isinstance(jobs, dict):
        raise ValueError("La clave 'jobs' debe ser un objeto en local_cron_jobs.json.")
    return jobs


def collect_scripts(config: dict, job_name: str, seen: set[str] | None = None) -> list[str]:
    jobs = get_jobs(config)
    if job_name not in jobs:
        available = ", ".join(sorted(jobs)) or "(ninguno)"
        raise KeyError(f"Job no encontrado: {job_name}. Jobs disponibles: {available}")

    seen = seen or set()
    if job_name in seen:
        raise ValueError(f"Referencia circular detectada en job: {job_name}")
    seen.add(job_name)

    job = jobs[job_name]
    if not isinstance(job, dict):
        raise ValueError(f"El job {job_name!r} debe ser un objeto.")

    scripts: list[str] = []
    for included_job in job.get("include_jobs", []):
        scripts.extend(collect_scripts(config, included_job, seen.copy()))

    for script in job.get("scripts", []):
        scripts.append(str(script))

    return scripts


def open_log_file(config: dict, job_name: str) -> tuple[Path, object]:
    log_root = resolve_project_path(config.get("log_dir", "Data_Preparation/logs"))
    today_folder = datetime.now().strftime("%Y%m%d")
    run_stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_dir = log_root / today_folder
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / f"{job_name}_{run_stamp}.log"
    return log_path, log_path.open("w", encoding="utf-8", errors="replace")


def write_line(log_file, message: str) -> None:
    print(message)
    log_file.write(f"{message}\n")
    log_file.flush()


def run_script(
    script: str,
    *,
    python_executable: str,
    timeout_minutes: int,
    log_file,
    env: dict[str, str],
) -> int:
    script_path = resolve_project_path(script)
    if not script_path.is_file():
        write_line(log_file, f"[ERROR] Script no encontrado: {script_path}")
        return 127

    started_at = datetime.now()
    write_line(log_file, "")
    write_line(log_file, f"==> Iniciando {script} ({started_at.isoformat(timespec='seconds')})")

    try:
        completed = subprocess.run(
            [python_executable, "-u", str(script_path)],
            cwd=PROJECT_ROOT,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_minutes * 60,
            check=False,
        )
        for raw_line in completed.stdout.splitlines():
            write_line(log_file, f"[{script}] {raw_line}")
        return_code = completed.returncode
    except subprocess.TimeoutExpired as exc:
        output = exc.stdout or ""
        for raw_line in str(output).splitlines():
            write_line(log_file, f"[{script}] {raw_line}")
        return_code = 124
        write_line(log_file, f"[ERROR] Timeout despues de {timeout_minutes} minutos: {script}")

    finished_at = datetime.now()
    elapsed = finished_at - started_at
    write_line(
        log_file,
        f"<== Termino {script} con codigo {return_code} en {elapsed}",
    )
    return return_code


def list_jobs(config: dict) -> None:
    for job_name, job in sorted(get_jobs(config).items()):
        description = job.get("description", "") if isinstance(job, dict) else ""
        print(f"{job_name}: {description}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Ejecuta scripts locales del repo segun un job configurable."
    )
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    parser.add_argument("--job", default="daily_data_preparation")
    parser.add_argument("--python", dest="python_executable", default=None)
    parser.add_argument("--list", action="store_true", help="Muestra los jobs disponibles.")
    parser.add_argument("--dry-run", action="store_true", help="Muestra los scripts sin ejecutarlos.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config_path = resolve_project_path(args.config)
    config = load_config(config_path)

    if args.list:
        list_jobs(config)
        return 0

    scripts = collect_scripts(config, args.job)
    if not scripts:
        print(f"El job {args.job!r} no tiene scripts configurados.")
        return 0

    if args.dry_run:
        print(f"Job: {args.job}")
        for script in scripts:
            print(f"- {script}")
        return 0

    python_executable = args.python_executable or config.get("python") or sys.executable
    timeout_minutes = int(config.get("timeout_minutes", 90))
    continue_on_error = bool(config.get("continue_on_error", True))

    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    for key, value in config.get("env", {}).items():
        env[str(key)] = str(value)

    log_path, log_file = open_log_file(config, args.job)
    failures: list[tuple[str, int]] = []

    with log_file:
        write_line(log_file, f"Repo: {PROJECT_ROOT}")
        write_line(log_file, f"Config: {config_path}")
        write_line(log_file, f"Job: {args.job}")
        write_line(log_file, f"Python: {python_executable}")
        write_line(log_file, f"Log: {log_path}")

        for script in scripts:
            return_code = run_script(
                script,
                python_executable=python_executable,
                timeout_minutes=timeout_minutes,
                log_file=log_file,
                env=env,
            )
            if return_code != 0:
                failures.append((script, return_code))
                if not continue_on_error:
                    break

        write_line(log_file, "")
        if failures:
            write_line(log_file, "Scripts con error:")
            for script, return_code in failures:
                write_line(log_file, f"- {script}: codigo {return_code}")
        else:
            write_line(log_file, "Todos los scripts terminaron correctamente.")

    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
