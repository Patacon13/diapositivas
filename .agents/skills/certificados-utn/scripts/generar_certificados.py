"""Genera certificados en PDF reemplazando <Nombre> y <DNI> en una copia del DOCX plantilla."""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_BASE_DIR = Path.home() / ".gemini" / "antigravity" / "scratch" / "certificados_utn"
DEFAULT_TEMPLATE = Path(
    os.environ.get(
        "CERTIFICADOS_TEMPLATE",
        DEFAULT_BASE_DIR / "template.docx",
    )
)
DEFAULT_OUTPUT_DIR = Path(
    os.environ.get(
        "CERTIFICADOS_OUTDIR",
        DEFAULT_BASE_DIR / "pdfs",
    )
)

# Matches a Word complex field (<w:fldChar begin> ... MERGEFIELD <field> ... <w:t>placeholder</w:t> ... <w:fldChar end>)
_MERGEFIELD_RE = re.compile(
    r"<w:r\b[^>]*>(?:(?!</w:r>).)*?<w:fldChar w:fldCharType=\"begin\"[^/]*?(?:/>|></w:fldChar>)</w:r>"
    r"<w:r\b[^>]*>(?:(?!</w:r>).)*?<w:instrText[^>]*>\s*MERGEFIELD\s+(?P<field>Nombre|DNI)\s*</w:instrText></w:r>"
    r"<w:r\b[^>]*>(?:(?!</w:r>).)*?<w:fldChar w:fldCharType=\"separate\"[^/]*?(?:/>|></w:fldChar>)</w:r>"
    r"(?P<val_run><w:r\b[^>]*>(?:(?!</w:r>).)*?<w:t[^>]*>.*?</w:t></w:r>)"
    r"<w:r\b[^>]*>(?:(?!</w:r>).)*?<w:fldChar w:fldCharType=\"end\"[^/]*?(?:/>|></w:fldChar>)</w:r>",
    flags=re.DOTALL,
)


def sanitize_filename(text: str) -> str:
    """Remove characters invalid in Windows filenames."""
    return re.sub(r'[<>:"/\\|?*]+', "", text).strip()


def build_docx_from_template(template_path: Path, out_docx: Path, nombre: str, dni: str) -> None:
    """Create a modified .docx preserving every byte/XML element except Nombre and DNI values."""
    if not template_path.exists():
        raise FileNotFoundError(
            f"No se encontró la plantilla DOCX en {template_path}. "
            "Pasá una plantilla propia con --template <ruta.docx>."
        )

    replacements = {
        "Nombre": html.escape(nombre.strip(), quote=False),
        "DNI": html.escape(dni.strip(), quote=False),
    }

    with zipfile.ZipFile(template_path, "r") as zin:
        doc_xml = zin.read("word/document.xml").decode("utf-8")

        replaced_fields: set[str] = set()

        def _replace_match(m: re.Match[str]) -> str:
            field = m.group("field")
            val_run = m.group("val_run")
            new_text = replacements[field]
            replaced_fields.add(field)
            return re.sub(
                r"(<w:t\b[^>]*>).*?(</w:t>)",
                lambda tm: f"{tm.group(1)}{new_text}{tm.group(2)}",
                val_run,
                count=1,
                flags=re.DOTALL,
            )

        new_xml = _MERGEFIELD_RE.sub(_replace_match, doc_xml)

        # Fallback if a placeholder exists outside a MERGEFIELD wrapper
        if "Nombre" not in replaced_fields and "&lt;Nombre&gt;" in new_xml:
            new_xml = new_xml.replace("&lt;Nombre&gt;", replacements["Nombre"], 1)
            replaced_fields.add("Nombre")
        if "DNI" not in replaced_fields and "&lt;DNI&gt;" in new_xml:
            new_xml = new_xml.replace("&lt;DNI&gt;", replacements["DNI"], 1)
            replaced_fields.add("DNI")

        missing = set(replacements) - replaced_fields
        if missing:
            raise ValueError(f"No se encontraron los marcadores en el DOCX: {', '.join(sorted(missing))}")

        with zipfile.ZipFile(out_docx, "w", compression=zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                if item.filename == "word/document.xml":
                    zout.writestr(item, new_xml.encode("utf-8"))
                else:
                    zout.writestr(item, zin.read(item.filename))


def convert_batch_with_word(jobs: list[tuple[Path, Path]]) -> None:
    """Convert [(docx_path, pdf_path), ...] to PDF using a single Microsoft Word COM instance."""
    payload = json.dumps({"jobs": [[str(d), str(p)] for d, p in jobs]})
    ps_script = """
$ErrorActionPreference = 'Stop'
$data = $input | Out-String | ConvertFrom-Json
$word = New-Object -ComObject Word.Application
$word.Visible = $false
$word.DisplayAlerts = 0
try {
    foreach ($job in $data.jobs) {
        $docx = [string]$job[0]
        $pdf = [string]$job[1]
        $doc = $word.Documents.Open($docx, $false, $true)
        try {
            $doc.SaveAs2($pdf, 17)
        } finally {
            $doc.Close($false)
        }
    }
} finally {
    $word.Quit()
    [System.Runtime.Interopservices.Marshal]::ReleaseComObject($word) | Out-Null
}
"""
    res = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps_script],
        input=payload,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if res.returncode != 0:
        raise RuntimeError(f"Error al convertir con Word:\n{res.stderr}\n{res.stdout}")


def parse_entries(lines: list[str]) -> list[tuple[str, str]]:
    """Parse lines containing 'Nombre\\tDNI', 'Nombre;DNI', 'Nombre,DNI', or 'Nombre DNI'."""
    entries: list[tuple[str, str]] = []
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        if "\t" in line:
            parts = [p.strip() for p in line.split("\t") if p.strip()]
        elif ";" in line:
            parts = [p.strip() for p in line.split(";") if p.strip()]
        elif "," in line:
            parts = [p.strip() for p in line.split(",") if p.strip()]
        else:
            m = re.match(r"^(.*?)\s+(\d[\d.]*)$", line)
            if not m:
                raise ValueError(f"No se pudo interpretar la línea: {line!r}")
            parts = [m.group(1).strip(), m.group(2).strip()]
        if len(parts) < 2:
            raise ValueError(f"Falta nombre o DNI en la línea: {line!r}")
        entries.append((parts[0], parts[1]))
    return entries


def main() -> int:
    parser = argparse.ArgumentParser(description="Genera certificados PDF desde un DOCX plantilla.")
    parser.add_argument("items", nargs="*", help="Pares 'Nombre<TAB>DNI' como argumentos")
    parser.add_argument("--nombre", help="Nombre del alumno")
    parser.add_argument("--dni", help="DNI del alumno")
    parser.add_argument("--file", type=Path, help="Archivo de texto/TSV con líneas 'Nombre<TAB>DNI[...]'")
    parser.add_argument("--template", type=Path, default=DEFAULT_TEMPLATE, help="Ruta al DOCX plantilla")
    parser.add_argument("--outdir", type=Path, default=DEFAULT_OUTPUT_DIR, help="Carpeta de salida para PDFs")
    args = parser.parse_args()

    entries: list[tuple[str, str]] = []
    if args.nombre and args.dni:
        entries.append((args.nombre, args.dni))
    if args.file:
        entries.extend(parse_entries(args.file.read_text(encoding="utf-8").splitlines()))
    if args.items:
        entries.extend(parse_entries(args.items))

    if not entries:
        parser.error("Debes pasar --nombre y --dni, --file, o líneas como argumentos.")

    args.outdir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp:
        tmpdir = Path(tmp)
        jobs: list[tuple[Path, Path]] = []
        for idx, (nombre, dni) in enumerate(entries, start=1):
            safe_name = sanitize_filename(nombre)
            safe_dni = sanitize_filename(dni)
            docx_tmp = tmpdir / f"cert_{idx}.docx"
            pdf_out = args.outdir / f"{safe_name} - {safe_dni}.pdf"
            build_docx_from_template(args.template, docx_tmp, nombre, dni)
            jobs.append((docx_tmp, pdf_out))

        convert_batch_with_word(jobs)
        for _, pdf_out in jobs:
            print(pdf_out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
