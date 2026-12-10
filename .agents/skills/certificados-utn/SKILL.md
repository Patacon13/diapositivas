---
name: certificados-utn
description: >-
  Generación en lote de certificados de asistencia a examen en PDF (preservando el formato DOCX
  institucional de UTN FRSF) y envío personalizado por Outlook institucional apoyándose en la
  skill outlook-utn. Usar cuando el usuario pida generar constancias o certificados de examen
  parcial o final para alumnos (desde texto, TSV/CSV o Google Sheets/Drive) o enviarlos en lote.
---

# Certificados UTN FRSF — Generación PDF y Envío en Lote

Flujo automatizado para emitir constancias de asistencia a examen de **UTN FRSF / TUTI** sin romper el formato `.docx` y enviarlas individualmente usando la skill complementaria [outlook-utn](../outlook-utn/SKILL.md).

## Recursos y scripts incluidos

- Plantilla base genérica (sin firma ni PII): [template_base.docx](./resources/template_base.docx)
  - Incluye encabezado/pie institucional UTN FRSF, marcadores `MERGEFIELD Nombre` y `MERGEFIELD DNI`, y placeholders genéricos (`<ASIGNATURA>`, `<DIA>`, `<MES>`, `<Nombre del Docente>`, `<Cargo> - <Cátedra>`).
- Generador de PDFs: [generar_certificados.py](./scripts/generar_certificados.py)
- Verificador y envío en lote (reutiliza `outlook-utn`): [certificados_mailer.py](./scripts/certificados_mailer.py)

> [!CAUTION]
> **NO subir a GitHub ninguna plantilla `.docx` con firma o datos personales (PII).**  
> La plantilla personalizada de cada docente **siempre** debe generarse y guardarse **fuera del repositorio** (por defecto en `%USERPROFILE%\.gemini\antigravity\scratch\certificados_utn\template.docx`, o en una ruta propia pasada con `--template` / `CERTIFICADOS_TEMPLATE`).

---

## Requisitos y configuración inicial (primera vez)

1. **Windows + Microsoft Word** (necesario para convertir `.docx` a PDF vía Word COM preservando márgenes y firma).
2. **Python 3.9+ y `requests`** (`pip install requests`).
3. **Sesión de Outlook institucional (`outlook-utn`):** si todavía no autenticaste tu cuenta `@frsf.utn.edu.ar` (o expiró el token), seguir la configuración de [outlook-utn](../outlook-utn/SKILL.md):
   ```powershell
   python -u "<OUTLOOK_SKILL_DIR>\scripts\outlook_client.py" auth
   ```
   *(Podés verificar la sesión activa en cualquier momento con `outlook_client.py whoami`).*
4. **Generar tu plantilla personal local (fuera del repo):**
   Antes de emitir certificados por primera vez, necesitás una plantilla local con tu firma y datos de cátedra en `%USERPROFILE%\.gemini\antigravity\scratch\certificados_utn\template.docx`. Hay dos formas:
   - **Pedírselo al agente (Antigravity):** pasale tu imagen de firma (idealmente PNG con fondo transparente) junto con tu nombre, cargo, asignatura y fecha. El agente toma [template_base.docx](./resources/template_base.docx), arma una **copia local fuera del repo** reemplazando los placeholders (`<ASIGNATURA>`, `<DIA>`, `<MES>`, `<Nombre del Docente>`, `<Cargo> - <Cátedra>`), inserta la imagen de la firma sobre la línea de firma y verifica visualmente el resultado en PDF.
   - **Armarla en Word:** copiar `template_base.docx` fuera del repo, completar materia/fecha/docente, insertar la firma y guardar sin tocar los `MERGEFIELD Nombre` y `MERGEFIELD DNI`.

---

## Paso 1: Obtener la lista de alumnos

Acepta cualquiera de estas fuentes:
1. **Google Sheets / Drive:** si el usuario pasa un link o pide leer una planilla en Drive, usar las skills `gdrive` / `gsheets` para leer las columnas (`Nombre`, `DNI`, `Email`) y guardarlas en un TSV local temporal (por ejemplo `envios.tsv` en `%USERPROFILE%\.gemini\antigravity\scratch\certificados_utn\`).
2. **Texto pegado o archivo local (`.tsv`, `.csv`, `.txt`):** formato `Nombre<TAB>DNI<TAB>Email` (una línea por alumno; también soporta `;` o `,`).

---

## Paso 2: Validar plantilla, fecha, materia y firma

Antes de generar el lote, verificar con el usuario:
- **Plantilla `.docx`:** confirmar la ruta de la plantilla local del docente (`--template "<ruta.docx>"` o `%USERPROFILE%\.gemini\antigravity\scratch\certificados_utn\template.docx`). Si necesita cambiar fecha, materia o instancia (p. ej. Recuperatorio / Final), trabajar sobre una **copia temporal** editando únicamente los `<w:t>` necesarios en `word/document.xml` (o usar el `.docx` ya actualizado por el docente).
- **Nunca** pasar el `.docx` por Google Docs para exportar PDF: altera márgenes y la firma VML. Siempre usar `generar_certificados.py` con Microsoft Word COM.

---

## Paso 3: Generar los PDFs

```powershell
python "<SKILL_DIR>\scripts\generar_certificados.py" `
  --file "%USERPROFILE%\.gemini\antigravity\scratch\certificados_utn\envios.tsv" `
  --template "<RUTA_PLANTILLA_DOCX>" `
  --outdir "%USERPROFILE%\.gemini\antigravity\scratch\certificados_utn\pdfs"
```
*(Si se omite `--template`, usa `CERTIFICADOS_TEMPLATE` o `%USERPROFILE%\.gemini\antigravity\scratch\certificados_utn\template.docx`. Si se omite `--outdir`, guarda en `%USERPROFILE%\.gemini\antigravity\scratch\certificados_utn\pdfs`).*

**Verificación visual obligatoria:** abrir al menos 1 PDF generado con `read_file` antes de enviar para confirmar que entra en 1 página y que nombre, DNI, fecha y firma se ven completos.

---

## Paso 4: Verificar correos contra el directorio UTN

Comprobar 1 a 1 que cada email existe en `frsf.utn.edu.ar`, coincide con el `displayName` y tiene su PDF generado:
```powershell
python "<SKILL_DIR>\scripts\certificados_mailer.py" verify `
  --file "%USERPROFILE%\.gemini\antigravity\scratch\certificados_utn\envios.tsv" `
  --pdf-dir "%USERPROFILE%\.gemini\antigravity\scratch\certificados_utn\pdfs"
```

Confirmar que todos devuelvan `OK` (`Total issues: 0`). Si alguno falla o no coincide el `displayName`, detenerse y consultar al usuario.

---

## Paso 5: Confirmar y enviar (o crear borradores)

Mostrar siempre un resumen previo al usuario (remitente autenticado, cantidad de destinatarios, asunto, cuerpo, firma y confirmación de que `verify` dio 0 errores) y pedir confirmación explícita antes de usar `--send`:

```powershell
# Crear borradores en Outlook (seguro para revisar antes de enviar):
python -u "<SKILL_DIR>\scripts\certificados_mailer.py" batch `
  --file "%USERPROFILE%\.gemini\antigravity\scratch\certificados_utn\envios.tsv" `
  --pdf-dir "%USERPROFILE%\.gemini\antigravity\scratch\certificados_utn\pdfs" `
  --materia "Nombre de la Materia" `
  --examen "Examen Parcial" `
  --fecha "DD/MM/AAAA" `
  --subject "Certificado de Examen Parcial - Nombre de la Materia" `
  --firma "Nombre del Docente"

# Enviar directo (solo tras confirmación explícita del usuario):
python -u "<SKILL_DIR>\scripts\certificados_mailer.py" batch `
  --file "%USERPROFILE%\.gemini\antigravity\scratch\certificados_utn\envios.tsv" `
  --pdf-dir "%USERPROFILE%\.gemini\antigravity\scratch\certificados_utn\pdfs" `
  --materia "Nombre de la Materia" `
  --examen "Examen Parcial" `
  --fecha "DD/MM/AAAA" `
  --subject "Certificado de Examen Parcial - Nombre de la Materia" `
  --firma "Nombre del Docente" `
  --send
```
*(Si se omite `--firma`, usa automáticamente el `displayName` de la cuenta autenticada en `outlook-utn`).*
