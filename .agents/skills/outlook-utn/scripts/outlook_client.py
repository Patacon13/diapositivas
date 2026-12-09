"""Cliente CLI para Outlook institucional (UTN FRSF / Microsoft 365) vía Microsoft Graph API."""

from __future__ import annotations

import argparse
import base64
import html
import json
import mimetypes
import os
import re
import sys
import time
import unicodedata
from pathlib import Path

import requests

DEFAULT_BASE_DIR = Path.home() / ".gemini" / "antigravity" / "scratch" / "outlook_utn"
LEGACY_TOKEN_CACHE = Path.home() / ".gemini" / "antigravity" / "scratch" / "certificados_sao" / "graph_token.json"
TOKEN_CACHE = Path(
    os.environ.get(
        "OUTLOOK_TOKEN_CACHE",
        os.environ.get("CERTIFICADOS_TOKEN_CACHE", DEFAULT_BASE_DIR / "graph_token.json"),
    )
)

TENANT_ID = os.environ.get("OUTLOOK_TENANT_ID", "82d48bf6-54a4-498b-b87d-309355f1c7f2")  # frsf.utn.edu.ar
CLIENT_ID = os.environ.get("OUTLOOK_CLIENT_ID", "14d82eec-204b-4c2f-b7e8-296a70dab67e")  # Microsoft Graph Command Line Tools
SCOPES = "offline_access User.Read Mail.ReadWrite Mail.Send"

DEVICE_CODE_URL = f"https://login.microsoftonline.com/{TENANT_ID}/oauth2/v2.0/devicecode"
TOKEN_URL = f"https://login.microsoftonline.com/{TENANT_ID}/oauth2/v2.0/token"
GRAPH_BASE = "https://graph.microsoft.com/v1.0"


def norm(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c))


def _active_token_path() -> Path:
    if TOKEN_CACHE.exists():
        return TOKEN_CACHE
    if LEGACY_TOKEN_CACHE.exists():
        return LEGACY_TOKEN_CACHE
    return TOKEN_CACHE


def save_tokens(data: dict) -> None:
    TOKEN_CACHE.parent.mkdir(parents=True, exist_ok=True)
    data["saved_at"] = int(time.time())
    TOKEN_CACHE.write_text(json.dumps(data, indent=2), encoding="utf-8")


def fetch_me(access_token: str) -> dict:
    resp = requests.get(
        f"{GRAPH_BASE}/me",
        params={"$select": "displayName,mail,userPrincipalName"},
        headers={"Authorization": f"Bearer {access_token}"},
        timeout=15,
    )
    if not resp.ok:
        raise RuntimeError(f"Error consultando /me ({resp.status_code}): {resp.text}")
    return resp.json()


def authenticate_device_code() -> dict:
    resp = requests.post(
        DEVICE_CODE_URL,
        data={"client_id": CLIENT_ID, "scope": SCOPES},
        timeout=15,
    )
    if not resp.ok:
        raise RuntimeError(f"Error pidiendo device code ({resp.status_code}): {resp.text}")
    dc = resp.json()
    print(f"URL: {dc['verification_uri']}", flush=True)
    print(f"CODE: {dc['user_code']}", flush=True)
    print(dc.get("message", ""), flush=True)

    interval = int(dc.get("interval", 5))
    expires_at = time.time() + int(dc.get("expires_in", 900))
    while time.time() < expires_at:
        time.sleep(interval)
        tresp = requests.post(
            TOKEN_URL,
            data={
                "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                "client_id": CLIENT_ID,
                "device_code": dc["device_code"],
            },
            timeout=15,
        )
        tdata = tresp.json()
        if tresp.ok and "access_token" in tdata:
            me = fetch_me(tdata["access_token"])
            tdata["user_name"] = me.get("displayName", "")
            tdata["user_email"] = me.get("mail") or me.get("userPrincipalName", "")
            save_tokens(tdata)
            print(f"AUTH_OK: {tdata['user_email']} ({tdata['user_name']})", flush=True)
            print(f"TOKEN_CACHE: {TOKEN_CACHE}", flush=True)
            return tdata
        err = tdata.get("error")
        if err == "authorization_pending":
            continue
        if err == "slow_down":
            interval += 5
            continue
        raise RuntimeError(f"Error de autenticación ({err}): {tdata.get('error_description', tdata)}")
    raise TimeoutError("El código expiró antes de completar el inicio de sesión.")


def get_access_token() -> str:
    token_path = _active_token_path()
    if not token_path.exists():
        raise RuntimeError(
            f"No hay sesión guardada en {TOKEN_CACHE}. "
            f"Ejecutá primero: python -u \"{__file__}\" auth"
        )
    cache = json.loads(token_path.read_text(encoding="utf-8"))
    saved_at = cache.get("saved_at", 0)
    expires_in = int(cache.get("expires_in", 3600))
    if time.time() < saved_at + expires_in - 120:
        return cache["access_token"]
    if "refresh_token" not in cache:
        raise RuntimeError(
            f"Token vencido y sin refresh_token. Volvé a ejecutar: python -u \"{__file__}\" auth"
        )
    resp = requests.post(
        TOKEN_URL,
        data={
            "grant_type": "refresh_token",
            "client_id": CLIENT_ID,
            "refresh_token": cache["refresh_token"],
            "scope": SCOPES,
        },
        timeout=15,
    )
    if not resp.ok:
        raise RuntimeError(
            f"Error refrescando token ({resp.status_code}): {resp.text}\n"
            f"Si el refresh_token expiró, volvé a ejecutar: python -u \"{__file__}\" auth"
        )
    new_data = resp.json()
    for key in ("user_name", "user_email"):
        if key in cache and key not in new_data:
            new_data[key] = cache[key]
    save_tokens(new_data)
    return new_data["access_token"]


def resolve_sender_name(token: str, override: str | None = None) -> str:
    """Resolve signature name from override, OUTLOOK_SENDER_NAME, cached profile, or /me."""
    if override and override.strip():
        return override.strip()
    env_name = os.environ.get("OUTLOOK_SENDER_NAME", "").strip()
    if env_name:
        return env_name
    token_path = _active_token_path()
    if token_path.exists():
        cache = json.loads(token_path.read_text(encoding="utf-8"))
        cached_name = (cache.get("user_name") or "").strip()
        if cached_name:
            return cached_name
    try:
        me = fetch_me(token)
        name = (me.get("displayName") or "").strip()
        if name:
            return name
    except Exception:
        pass
    return "UTN FRSF"


def graph_session(token: str | None = None) -> requests.Session:
    tok = token or get_access_token()
    session = requests.Session()
    session.headers.update({"Authorization": f"Bearer {tok}", "Content-Type": "application/json"})
    return session


def build_attachments(files: list[Path] | None) -> list[dict]:
    attachments: list[dict] = []
    for path in files or []:
        if not path.exists():
            raise FileNotFoundError(f"No se encontró el archivo adjunto: {path}")
        ctype, _ = mimetypes.guess_type(str(path))
        attachments.append(
            {
                "@odata.type": "#microsoft.graph.fileAttachment",
                "name": path.name,
                "contentType": ctype or "application/octet-stream",
                "contentBytes": base64.b64encode(path.read_bytes()).decode("ascii"),
            }
        )
    return attachments


def create_draft_or_send(
    session: requests.Session,
    to_emails: list[str] | str,
    subject: str,
    body_html: str,
    attachments: list[Path] | None = None,
    cc_emails: list[str] | None = None,
    send: bool = False,
) -> dict:
    recipients = [to_emails] if isinstance(to_emails, str) else list(to_emails)
    payload: dict = {
        "subject": subject,
        "body": {"contentType": "HTML", "content": body_html},
        "toRecipients": [{"emailAddress": {"address": addr.strip()}} for addr in recipients if addr.strip()],
    }
    if cc_emails:
        payload["ccRecipients"] = [{"emailAddress": {"address": addr.strip()}} for addr in cc_emails if addr.strip()]
    att_list = build_attachments(attachments)
    if att_list:
        payload["attachments"] = att_list

    attached_names = [p.name for p in (attachments or [])]
    if send:
        resp = session.post(
            f"{GRAPH_BASE}/me/sendMail",
            json={"message": payload, "saveToSentItems": True},
            timeout=30,
        )
        if not resp.ok:
            raise RuntimeError(f"Error enviando a {recipients} ({resp.status_code}): {resp.text}")
        return {"status": "sent", "to": recipients, "attachments": attached_names}

    resp = session.post(f"{GRAPH_BASE}/me/messages", json=payload, timeout=30)
    if not resp.ok:
        raise RuntimeError(f"Error creando borrador para {recipients} ({resp.status_code}): {resp.text}")
    data = resp.json()
    return {"status": "draft", "id": data.get("id"), "to": recipients, "attachments": attached_names}


def list_inbox(limit: int, query: str | None, unread_only: bool) -> list[dict]:
    session = graph_session()
    params: dict[str, str | int] = {
        "$top": limit,
        "$select": "id,receivedDateTime,subject,from,isRead,hasAttachments,bodyPreview",
    }
    if query:
        params["$search"] = f'"{query}"'
    else:
        params["$orderby"] = "receivedDateTime desc"
        if unread_only:
            params["$filter"] = "isRead eq false"

    resp = session.get(f"{GRAPH_BASE}/me/mailFolders/inbox/messages", params=params, timeout=20)
    if not resp.ok:
        raise RuntimeError(f"Error leyendo bandeja ({resp.status_code}): {resp.text}")

    items: list[dict] = []
    for msg in resp.json().get("value", []):
        sender = (msg.get("from") or {}).get("emailAddress") or {}
        items.append(
            {
                "id": msg.get("id"),
                "date": msg.get("receivedDateTime"),
                "from": f"{sender.get('name', '')} <{sender.get('address', '')}>".strip(),
                "subject": msg.get("subject", ""),
                "isRead": msg.get("isRead"),
                "hasAttachments": msg.get("hasAttachments"),
                "preview": (msg.get("bodyPreview") or "").replace("\r", " ").replace("\n", " ")[:140],
            }
        )
    return items


def read_message(msg_id: str, raw_html: bool = False) -> dict:
    session = graph_session()
    resp = session.get(
        f"{GRAPH_BASE}/me/messages/{msg_id}",
        params={"$select": "id,receivedDateTime,subject,from,toRecipients,ccRecipients,body,hasAttachments"},
        timeout=20,
    )
    if not resp.ok:
        raise RuntimeError(f"Error leyendo mensaje ({resp.status_code}): {resp.text}")
    msg = resp.json()
    body = msg.get("body") or {}
    content = body.get("content", "")
    if not raw_html and body.get("contentType", "").lower() == "html":
        content = re.sub(r"(?is)<(script|style).*?>.*?</\1>", "", content)
        content = re.sub(r"(?i)<br\s*/?>", "\n", content)
        content = re.sub(r"(?i)</(p|div|li|tr|h[1-6])>", "\n", content)
        content = html.unescape(re.sub(r"<[^>]+>", "", content))
        content = re.sub(r"\n{3,}", "\n\n", content).strip()

    att_names: list[str] = []
    if msg.get("hasAttachments"):
        ar = session.get(f"{GRAPH_BASE}/me/messages/{msg_id}/attachments", params={"$select": "name,size"}, timeout=15)
        if ar.ok:
            att_names = [a.get("name", "") for a in ar.json().get("value", [])]

    return {
        "id": msg.get("id"),
        "date": msg.get("receivedDateTime"),
        "from": (msg.get("from") or {}).get("emailAddress"),
        "to": [r.get("emailAddress") for r in msg.get("toRecipients", [])],
        "cc": [r.get("emailAddress") for r in msg.get("ccRecipients", [])],
        "subject": msg.get("subject"),
        "attachments": att_names,
        "body": content,
    }


def verify_users(emails: list[str]) -> int:
    session = graph_session()
    issues = 0
    for idx, email in enumerate(emails, 1):
        r = session.get(
            f"{GRAPH_BASE}/users/{email.strip()}",
            params={"$select": "displayName,mail,userPrincipalName"},
            timeout=10,
        )
        if r.ok:
            data = r.json()
            print(f"{idx:2d}. OK | {email} | Dir: {data.get('displayName', '')} ({data.get('mail') or data.get('userPrincipalName')})")
        else:
            issues += 1
            print(f"{idx:2d}. ERR({r.status_code}) | {email}")
    return 1 if issues else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Cliente Outlook institucional UTN (Microsoft Graph).")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("auth", help="Autenticar cuenta institucional UTN (Device Code Flow)")
    sub.add_parser("whoami", help="Mostrar cuenta autenticada y ubicación del token")

    p_inbox = sub.add_parser("inbox", help="Listar mensajes recientes de la bandeja de entrada")
    p_inbox.add_argument("--limit", type=int, default=10, help="Cantidad de mensajes a mostrar")
    p_inbox.add_argument("--query", default=None, help="Filtro de búsqueda en Graph ($search)")
    p_inbox.add_argument("--unread", action="store_true", help="Solo no leídos (sin --query)")

    p_read = sub.add_parser("read", help="Leer contenido completo de un mensaje por ID")
    p_read.add_argument("--id", required=True, help="ID del mensaje obtenido con inbox")
    p_read.add_argument("--raw-html", action="store_true", help="Devolver HTML crudo en lugar de texto plano")

    p_verify = sub.add_parser("verify-user", help="Verificar una o más direcciones en el directorio frsf.utn.edu.ar")
    p_verify.add_argument("emails", nargs="+", help="Direcciones de correo a verificar")

    p_mail = sub.add_parser("mail", help="Crear borrador o enviar correo (con o sin adjuntos)")
    p_mail.add_argument("--to", required=True, help="Destinatario(s) separados por coma")
    p_mail.add_argument("--cc", default=None, help="CC opcional separado por coma")
    p_mail.add_argument("--subject", required=True, help="Asunto del correo")
    p_mail.add_argument("--body", required=True, help="Cuerpo del correo (texto plano o HTML si se pasa --html)")
    p_mail.add_argument("--html", action="store_true", help="Interpretar --body como HTML en lugar de texto plano")
    p_mail.add_argument("--attach", type=Path, action="append", default=None, help="Ruta a archivo adjunto (repetible)")
    p_mail.add_argument("--send", action="store_true", help="Enviar directo en lugar de crear borrador")

    args = parser.parse_args()
    if args.cmd == "auth":
        authenticate_device_code()
    elif args.cmd == "whoami":
        token = get_access_token()
        me = fetch_me(token)
        email = me.get("mail") or me.get("userPrincipalName")
        print(f"Account: {email} ({me.get('displayName')})")
        print(f"Token cache: {_active_token_path()}")
    elif args.cmd == "inbox":
        print(json.dumps(list_inbox(args.limit, args.query, args.unread), ensure_ascii=False, indent=2))
    elif args.cmd == "read":
        print(json.dumps(read_message(args.id, args.raw_html), ensure_ascii=False, indent=2))
    elif args.cmd == "verify-user":
        return verify_users(args.emails)
    elif args.cmd == "mail":
        session = graph_session()
        body_html = args.body if args.html else "<p>" + html.escape(args.body).replace("\n\n", "</p><p>").replace("\n", "<br>") + "</p>"
        to_list = [x.strip() for x in args.to.split(",") if x.strip()]
        cc_list = [x.strip() for x in args.cc.split(",") if x.strip()] if args.cc else None
        res = create_draft_or_send(session, to_list, args.subject, body_html, args.attach, cc_list, args.send)
        print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
