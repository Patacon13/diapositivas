"""Verificación y envío en lote de certificados PDF usando el cliente compartido de outlook-utn."""

from __future__ import annotations

import argparse
import html
import os
import re
import sys
from pathlib import Path

import requests

OUTLOOK_SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "outlook-utn" / "scripts"
if str(OUTLOOK_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(OUTLOOK_SCRIPTS_DIR))

import outlook_client as oc  # noqa: E402

DEFAULT_BASE_DIR = Path.home() / ".gemini" / "antigravity" / "scratch" / "certificados_utn"
DEFAULT_PDF_DIR = Path(os.environ.get("CERTIFICADOS_OUTDIR", DEFAULT_BASE_DIR / "pdfs"))

DEFAULT_EXAMEN = os.environ.get("CERTIFICADOS_EXAMEN", "Examen Parcial")
DEFAULT_MATERIA = os.environ.get("CERTIFICADOS_MATERIA", "Sistemas de Automatización de Oficinas")
DEFAULT_FECHA = os.environ.get("CERTIFICADOS_FECHA", "24/11/2026")
DEFAULT_SUBJECT = os.environ.get("CERTIFICADOS_SUBJECT", f"Certificado de {DEFAULT_EXAMEN} - {DEFAULT_MATERIA}")


def sanitize_filename(text: str) -> str:
    return re.sub(r'[<>:"/\\|?*]+', "", text).strip()


def build_body_html(
    nombre: str,
    examen: str = DEFAULT_EXAMEN,
    materia: str = DEFAULT_MATERIA,
    fecha: str = DEFAULT_FECHA,
    firma: str = "Cátedra UTN FRSF",
) -> str:
    """Build concise HTML email body for a student's exam certificate."""
    primer_nombre = nombre.strip().split()[0] if nombre.strip() else ""
    saludo = f"Hola {html.escape(primer_nombre)}," if primer_nombre else "Hola,"
    return (
        f"<p>{saludo}</p>"
        f"<p>Adjunto el certificado de asistencia al {html.escape(examen)} de la asignatura "
        f"<b>{html.escape(materia)}</b> rendido el {html.escape(fecha)}.</p>"
        "<p>Por favor, confirmá la recepción de este correo.</p>"
        f"<p>Saludos,<br>{html.escape(firma)}</p>"
    )


def load_tsv_rows(tsv_file: Path, pdf_dir: Path) -> list[tuple[str, str, str, Path]]:
    """Load rows of 'Nombre<TAB>DNI<TAB>Email' (supports TAB, ';' or ',') and check PDF path."""
    rows: list[tuple[str, str, str, Path]] = []
    for raw in tsv_file.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            continue
        sep = "\t" if "\t" in line else (";" if ";" in line else ",")
        parts = [p.strip() for p in line.split(sep) if p.strip()]
        if len(parts) < 3:
            raise ValueError(f"Se esperaba Nombre, DNI y Email en la línea: {line!r}")
        nombre, dni, email = parts[0], parts[1], parts[2]
        pdf_path = pdf_dir / f"{sanitize_filename(nombre)} - {sanitize_filename(dni)}.pdf"
        rows.append((nombre, dni, email, pdf_path))
    return rows


def verify_rows(tsv_file: Path, pdf_dir: Path) -> int:
    """Verify every email against frsf.utn.edu.ar directory and verify every PDF exists."""
    session = oc.graph_session()
    rows = load_tsv_rows(tsv_file, pdf_dir)
    issues = 0
    for idx, (nombre, dni, email, pdf_path) in enumerate(rows, 1):
        pdf_ok = pdf_path.exists()
        r = session.get(
            f"{oc.GRAPH_BASE}/users/{email}",
            params={"$select": "displayName,mail,userPrincipalName"},
            timeout=10,
        )
        if r.ok:
            dn = r.json().get("displayName", "")
            match = oc.norm(dn) == oc.norm(nombre)
            status = "OK" if (match and pdf_ok) else f"WARN(match={match}, pdf={pdf_ok})"
            if not (match and pdf_ok):
                issues += 1
            print(f"{idx:2d}. {status} | {nombre} | {dni} | {email} | Dir: {dn} | PDF={pdf_ok}", flush=True)
        else:
            issues += 1
            print(f"{idx:2d}. ERR({r.status_code}) | {nombre} | {dni} | {email} | PDF={pdf_ok}", flush=True)
    print(f"Total issues: {issues}")
    return 1 if issues else 0


def run_batch(
    tsv_file: Path,
    pdf_dir: Path,
    subject: str,
    examen: str,
    materia: str,
    fecha: str,
    firma: str | None,
    send: bool,
) -> list[dict]:
    rows = load_tsv_rows(tsv_file, pdf_dir)
    missing = [str(p) for _, _, _, p in rows if not p.exists()]
    if missing:
        raise FileNotFoundError("Faltan PDFs:\n" + "\n".join(missing))

    token = oc.get_access_token()
    sender_name = oc.resolve_sender_name(token, firma)
    session = oc.graph_session(token)

    results: list[dict] = []
    for nombre, _, email, pdf_path in rows:
        body = build_body_html(nombre, examen=examen, materia=materia, fecha=fecha, firma=sender_name)
        res = oc.create_draft_or_send(session, [email], subject, body, [pdf_path], send=send)
        print(f"[{res['status']}] {email} <- {pdf_path.name}", flush=True)
        results.append(res)
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Verificación y envío en lote de certificados vía outlook-utn.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_verify = sub.add_parser("verify", help="Verificar correos contra directorio UTN y existencia de PDFs")
    p_verify.add_argument("--file", type=Path, required=True)
    p_verify.add_argument("--pdf-dir", type=Path, default=DEFAULT_PDF_DIR)

    p_batch = sub.add_parser("batch", help="Procesar archivo Nombre<TAB>DNI<TAB>Email")
    p_batch.add_argument("--file", type=Path, required=True)
    p_batch.add_argument("--pdf-dir", type=Path, default=DEFAULT_PDF_DIR)
    p_batch.add_argument("--subject", default=DEFAULT_SUBJECT)
    p_batch.add_argument("--examen", default=DEFAULT_EXAMEN)
    p_batch.add_argument("--materia", default=DEFAULT_MATERIA)
    p_batch.add_argument("--fecha", default=DEFAULT_FECHA)
    p_batch.add_argument("--firma", default=None, help="Nombre de firma (por defecto usa tu displayName)")
    p_batch.add_argument("--send", action="store_true", help="Enviar directo en lugar de crear borradores")

    args = parser.parse_args()
    if args.cmd == "verify":
        return verify_rows(args.file, args.pdf_dir)
    if args.cmd == "batch":
        run_batch(args.file, args.pdf_dir, args.subject, args.examen, args.materia, args.fecha, args.firma, args.send)
    return 0


if __name__ == "__main__":
    sys.exit(main())
