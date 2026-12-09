---
name: outlook-utn
description: >-
  Uso del Outlook institucional UTN FRSF (frsf.utn.edu.ar) vía Microsoft Graph API:
  autenticación inicial, lectura de bandeja de entrada, verificación de usuarios en el
  directorio, creación de borradores y envío de correos (con o sin adjuntos). Usar siempre
  que el usuario pida leer, buscar, redactar o enviar correos desde su Outlook institucional,
  o configurar el acceso a Microsoft Graph.
---

# Outlook Institucional UTN FRSF (Microsoft Graph)

Skill general para operar con una cuenta de **Outlook institucional (`@frsf.utn.edu.ar`)** mediante Microsoft Graph API usando [outlook_client.py](./scripts/outlook_client.py).

## Configuración inicial (primera vez o si expiró la sesión)

### 1. Requisitos previos
- **Python 3.9+** y librería `requests`:
  ```powershell
  pip install requests
  ```

### 2. Autenticación (Device Code Flow, sin crear apps en Azure)
El script usa el cliente público oficial de *Microsoft Graph Command Line Tools* contra el tenant de UTN FRSF (`frsf.utn.edu.ar`). No requiere registrar aplicaciones ni guardar client secrets.

1. Ejecutar:
   ```powershell
   python -u "<SKILL_DIR>\scripts\outlook_client.py" auth
   ```
2. El comando imprime una **URL** (`https://login.microsoft.com/device`) y un **CODE**.
3. Mostrar la URL y el código al usuario para que abra el link en el navegador, ingrese el código e inicie sesión con su cuenta institucional (`<usuario>@frsf.utn.edu.ar`).
4. Una vez completado el login, la sesión y el `refresh_token` quedan guardados localmente fuera del repositorio en:
   `%USERPROFILE%\.gemini\antigravity\scratch\outlook_utn\graph_token.json`
5. Para verificar qué cuenta está autenticada:
   ```powershell
   python "<SKILL_DIR>\scripts\outlook_client.py" whoami
   ```

> [!NOTE]
> **Variables de entorno opcionales:**
> - `OUTLOOK_TOKEN_CACHE`: ruta alternativa para `graph_token.json`.
> - `OUTLOOK_SENDER_NAME`: nombre de firma por defecto (si no se define, usa el `displayName` de la cuenta autenticada).
> - `OUTLOOK_TENANT_ID` / `OUTLOOK_CLIENT_ID`: para usar otro tenant de Microsoft 365 o una App Registration propia.

---

## Operaciones disponibles

### 1. Leer bandeja de entrada (`inbox` y `read`)
```powershell
# Listar los últimos 10 correos (o filtrar con --unread / --query)
python "<SKILL_DIR>\scripts\outlook_client.py" inbox --limit 10
python "<SKILL_DIR>\scripts\outlook_client.py" inbox --unread --limit 10
python "<SKILL_DIR>\scripts\outlook_client.py" inbox --query "parcial" --limit 10

# Leer un correo completo usando su ID
python "<SKILL_DIR>\scripts\outlook_client.py" read --id "<MESSAGE_ID>"
```

### 2. Verificar destinatarios en el directorio UTN (`verify-user`)
```powershell
python "<SKILL_DIR>\scripts\outlook_client.py" verify-user "alumno@frsf.utn.edu.ar"
```

### 3. Crear borrador o enviar un correo (`mail`)
Por defecto crea un **borrador** seguro en Outlook. Mostrar siempre un resumen (destinatarios, asunto, cuerpo y adjuntos) y pedir confirmación explícita al usuario antes de pasar `--send`:

```powershell
# Crear borrador (texto plano o HTML con --html, adjuntos opcionales con --attach):
python -u "<SKILL_DIR>\scripts\outlook_client.py" mail `
  --to "destinatario@frsf.utn.edu.ar" `
  --subject "Asunto del correo" `
  --body "Hola, te envío el archivo adjunto." `
  --attach "ruta\opcional\archivo.pdf"

# Enviar directo (solo tras confirmación explícita del usuario):
python -u "<SKILL_DIR>\scripts\outlook_client.py" mail `
  --to "destinatario@frsf.utn.edu.ar" `
  --subject "Asunto del correo" `
  --body "<p>Hola,</p><p>Mensaje en HTML.</p>" `
  --html `
  --send
```
