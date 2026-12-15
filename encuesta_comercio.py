"""Encuesta de la Calculadora de Comercio. No lee ni modifica liquidaciones."""
import csv
import hmac
import io
import json
import os
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from html import escape
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlparse
from urllib.request import HTTPRedirectHandler, Request as URLRequest, build_opener

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from starlette.concurrency import run_in_threadpool

URL = "/encuesta"
OPTIONS = {
    "perfil": {"empleado": "Empleado/a (a título personal)", "estudio": "Estudio contable o contador/a independiente", "empresa": "Empresa o equipo de RR. HH."},
    "uso": {"propio": "Consultar mi sueldo o revisar mi recibo", "control": "Simular o controlar liquidaciones de otras personas", "trabajo": "Preparar liquidaciones reales", "primera": "Es la primera vez que uso la calculadora", "otro": "Otro uso"},
    "interes": {"liquidar": "La usaría para liquidar sueldos y gestionar la nómina si cubre lo que necesito", "piloto": "La probaría en paralelo con mi sistema actual antes de decidir", "consulta": "La seguiría usando solo para consultas o controles", "no_aplica": "No liquido sueldos de otras personas", "indeciso": "Todavía no sé"},
    "prioridad": {"nomina": "Cargar empleados y novedades del mes", "multiempresa": "Manejar varias empresas", "recibos": "Generar recibos en lote", "historial": "Guardar el historial de liquidaciones", "arca": "Exportar para el Libro de Sueldos Digital de ARCA", "ninguna": "Ninguna / no aplica"},
}
QUESTIONS = {
    "perfil": "¿Desde qué rol usás la calculadora?",
    "uso": "¿Para qué la usás principalmente hoy?",
    "interes": "Si pudieras gestionar una nómina completa, ¿qué harías?",
    "prioridad": "¿Qué función necesitarías primero?",
}
HEADERS = {"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow", "X-Content-Type-Options": "nosniff"}
SCHEMA = """CREATE TABLE IF NOT EXISTS respuestas_cuenta(
 id TEXT PRIMARY KEY, fecha TEXT NOT NULL, perfil TEXT NOT NULL, uso TEXT NOT NULL,
 interes TEXT NOT NULL, prioridad TEXT NOT NULL)"""
STYLE = """
:root{font:16px/1.5 system-ui,sans-serif;color:#172b4d;background:#f1f6fc}
*{box-sizing:border-box}body{margin:0}main{max-width:670px;margin:0 auto;padding:clamp(16px,5vw,40px)}
article{background:white;border:1px solid #d6e4f4;border-radius:20px;padding:clamp(15px,5vw,34px)}
small{font-weight:700;color:#315b87}h1{font-size:clamp(1.65rem,5vw,2.25rem);line-height:1.15;margin:.4em 0}
p{margin:0 0 1.25em}.hint{color:#435978}fieldset{border:0;margin:0 0 1.2em;padding:0;min-width:0}
legend{font-weight:750;margin-bottom:7px;padding:0}label{display:flex;gap:10px;min-height:44px;align-items:center;padding:7px;border-radius:8px;cursor:pointer}
label:hover,label:focus-within{background:#edf5ff}input{accent-color:#154a87;width:18px;height:18px;flex:none}
button{font:inherit;font-weight:700;padding:12px 20px;border:0;border-radius:9px;background:#154a87;color:white;cursor:pointer}
a{color:#154a87}nav{margin-top:1.2em}.error{border-left:4px solid #a12d31;padding-left:12px;color:#8b2024}
"""
INTRO = "Hacemos esta encuesta para brindarte un mejor servicio. Tus respuestas nos ayudan a decidir qué funciones sumar a la Calculadora de Comercio."
DETAILS = "Un voto por cuenta. Una vez que respondas, la encuesta no volverá a aparecer en tu cuenta. No te pedimos nombre, DNI, CUIT ni mail."


def survey_form(preview=False):
    body = ""
    example_profile = "Empleado/a (ejemplo)" if preview else ""
    body = f'<p>Perfil de tu cuenta: <strong id="encuesta-profile">{example_profile}</strong></p>'
    for key, options in OPTIONS.items():
        if key == "perfil":
            continue
        body += f"<fieldset><legend>{QUESTIONS[key]}</legend>"
        for value, label in options.items():
            body += f'<label><input type="radio" name="{key}" value="{value}" required>{label}</label>'
        body += "</fieldset>"
    btn = '<button type="button" disabled>Enviar respuestas (solo vista previa)</button>' if preview else '<button type="submit" disabled>Enviar respuestas</button>'
    hidden = "" if preview else " hidden"
    body = f'<form id="encuesta-form" method="post" action="{URL}/voto"{hidden}>{body}{btn}</form>' 
    return body


def modal_markup():
    return f"""<style>
#encuesta-dialog:not([open]){{display:none}}
#encuesta-dialog{{box-sizing:border-box;width:min(688px,calc(100% - 24px));max-height:calc(100dvh - 24px);
overflow:auto;overscroll-behavior:contain;margin:auto;padding:clamp(16px,4vw,30px);border:1px solid #c6d9f1;
border-radius:16px;background:white;color:#172b4d;font:16px/1.48 system-ui,sans-serif;box-shadow:0 18px 54px #0d203f55}}
#encuesta-dialog::backdrop{{background:#102644a8}}
#encuesta-dialog h2{{font-size:clamp(1.4rem,4vw,1.9rem);line-height:1.15;margin:.32em 0 .65em}}
#encuesta-dialog p{{margin:0 0 .85em}}
#encuesta-dialog small{{color:#315b87;font-weight:700}}
#encuesta-dialog fieldset{{border:0;padding:0;margin:0 0 14px;min-width:0}}
#encuesta-dialog legend{{font-weight:750;margin:0 0 5px;padding:0}}
#encuesta-dialog label{{display:flex;gap:10px;align-items:center;min-height:42px;padding:5px 8px;border-radius:8px;cursor:pointer}}
#encuesta-dialog label:hover,#encuesta-dialog label:focus-within{{background:#edf5ff}}
#encuesta-dialog input[type=radio]{{width:18px;height:18px;flex:none;appearance:auto;accent-color:#154a87}}
#encuesta-dialog button{{font:inherit;font-weight:700;min-height:44px;padding:10px 16px;border:0;border-radius:8px;background:#154a87;color:white;cursor:pointer}}
#encuesta-dialog button:disabled{{opacity:.55}}
#encuesta-dialog [hidden]{{display:none!important}}
</style>
<dialog id="encuesta-dialog" aria-labelledby="encuesta-titulo" aria-describedby="encuesta-intro">
<small>Calculadora de Comercio · 30 segundos</small>
<h2 id="encuesta-titulo" tabindex="-1">¿Cómo usás la Calculadora de Comercio?</h2>
<p id="encuesta-intro">{INTRO}</p><p>{DETAILS}</p>
<p id="encuesta-status" role="status"></p>
{survey_form()}</dialog>
<p id="encuesta-confirmacion" role="status" style="position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)"></p>
<script defer src="/encuesta/voto.js?v=modal-1"></script>"""


def page(status=200, message="", show=True, preview=False):
    body = survey_form(preview) if show else ""
    title = "¿Cómo usás la Calculadora de Comercio?"
    lead = escape(message or INTRO)
    details = "" if message else f'<p class="hint">Para empleados, estudios contables y empresas. {DETAILS}</p>'  
    foot = "" if preview else '<nav><a href="/">Volver a la calculadora</a></nav>'
    script = "" if preview or not show else '<script defer src="/encuesta/voto.js?v=modal-1"></script>'
    status_text = "" if preview or not show else '<p id="encuesta-status" role="status">Verificando tu sesión…</p><noscript>Activá JavaScript para votar con tu cuenta.</noscript>'
    return HTMLResponse(f"""<!doctype html><html lang="es-AR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex">
<title>{title}</title><style>{STYLE}</style></head><body><main><article>
<small>Calculadora de Comercio · Encuesta de 30 segundos</small><h1>{title}</h1>
<p class="hint">{lead}</p>{details}{status_text}{body}{foot}</article></main>{script}</body></html>""", status_code=status, headers=HEADERS)

def db_path():
    raw = os.environ.get("SURVEY_DB_PATH", "").strip()
    path = Path(raw)
    if not raw or not path.is_absolute() or not path.parent.is_dir():
        return None
    return path

def voter_secret():
    key = os.environ.get("SURVEY_VOTER_SECRET", "").encode()
    return key if len(key) >= 32 else None


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def storage_config():
    url = os.environ.get("SURVEY_STORAGE_URL", "").strip()
    key = os.environ.get("SURVEY_STORAGE_KEY", "").strip()
    try:
        parsed = urlparse(url)
    except ValueError:
        return None
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment or len(key) < 32:
        return None
    return url, key


def storage_ready():
    if os.environ.get("SURVEY_STORAGE_URL"):
        return storage_config() is not None
    return db_path() is not None  # Only used for local tests, or an explicitly configured persistent disk.


def hostinger_call(action, **kwargs):
    config = storage_config()
    if config is None:
        raise OSError("No hay almacén remoto configurado.")
    url, key = config
    request = URLRequest(url, data=json.dumps({"action": action, **kwargs}).encode(),
                         headers={"Content-Type": "application/json", "X-Survey-Storage-Key": key}, method="POST")
    with build_opener(_NoRedirect()).open(request, timeout=10) as response:
        result = json.load(response)
    if not isinstance(result, dict) or result.get("ok") is not True:
        raise OSError("El almacén no confirmó la operación.")
    return result


def survey_is_open():
    if os.environ.get("SURVEY_STORAGE_URL"):
        return hostinger_call("health").get("open") is True
    return os.environ.get("SURVEY_LOCAL_OPEN") == "1"


def all_rows(path):
    if os.environ.get("SURVEY_STORAGE_URL"):
        rows = hostinger_call("rows").get("rows")
        if not isinstance(rows, list):
            raise OSError("El almacén no devolvió las respuestas.")
        return [row for row in rows if isinstance(row, list) and len(row) == 5 and all(isinstance(v, str) for v in row)]
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.execute(SCHEMA)
        return db.execute("SELECT fecha,perfil,uso,interes,prioridad FROM respuestas_cuenta ORDER BY fecha").fetchall()


def survey_page_with_link(file_path, headers, admin=False):
    if not storage_ready() or voter_secret() is None:
        return FileResponse(file_path, headers=headers)
    content = file_path.read_text(encoding="utf-8")
    if admin:
        anchor = r'(<div id="dashboard" hidden>)'
        link = '<p><a href="/admin/encuesta">Resultados de la encuesta</a></p>'
        content, changed = re.subn(anchor, lambda match: match.group(0) + link, content, count=1)
    else:
        content, changed = re.subn(r'</body\s*>', lambda match: modal_markup() + match.group(0), content, count=1, flags=re.IGNORECASE)
    if not changed:
        return FileResponse(file_path, headers=headers)
    return HTMLResponse(content, headers={**headers, "Cache-Control": "no-store"})


def verify_calculator_account(authorization):
    # Same first-party endpoint the Calculator uses for the signed-in account and profile.
    req = URLRequest("https://calculadoradecomercio.com.ar/api/public-accounts.php?action=me",
                     headers={"Authorization": authorization, "Accept": "application/json"},
                     method="GET")
    try:
        with build_opener(_NoRedirect()).open(req, timeout=8) as response:
            session = json.loads(response.read(65537))
    except HTTPError as exc:
        if exc.code in (401, 403):
            raise HTTPException(status_code=401, detail="Ingresá con tu cuenta de la calculadora.") from None
        raise HTTPException(status_code=503, detail="No pudimos verificar tu cuenta. Probá de nuevo.") from None
    except (OSError, ValueError, UnicodeError):
        raise HTTPException(status_code=503, detail="No pudimos verificar tu cuenta. Probá de nuevo.") from None
    if not isinstance(session, dict) or not session.get("ok"):
        raise HTTPException(status_code=401, detail="Ingresá con tu cuenta de la calculadora.")
    return session


def build_survey_router(require_user=verify_calculator_account):
    """Accept only a verified existing calculator account, not a browser cookie."""
    router = APIRouter()

    def identify(request, key):
        authorization = request.headers.get("Authorization", "")
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not token.strip():
            raise HTTPException(status_code=401, detail="Ingresá con tu cuenta de la calculadora.")
        session = require_user(authorization)
        user = session.get("user")
        uid = user.get("id") if isinstance(user, dict) else None
        if isinstance(uid, bool) or not isinstance(uid, (int, str)) or not str(uid).strip():
            raise HTTPException(status_code=403, detail="Esta sesión no identifica una cuenta de la calculadora.")
        profile = session.get("profile")
        account_type = profile.get("account_type") if isinstance(profile, dict) else None
        if not isinstance(account_type, str) or account_type not in OPTIONS["perfil"]:
            raise HTTPException(status_code=403, detail="La encuesta es solo para cuentas de empleados, estudios contables y empresas.")
        digest = hmac.digest(key, ("encuesta-comercio:v1:" + str(uid).strip()).encode(), "sha256").hex()
        return digest, account_type

    def fault(exc):
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=HEADERS)

    def offline():
        return JSONResponse({"detail": "La encuesta no está disponible en este momento."}, status_code=503, headers=HEADERS)

    @router.get(URL + "/estado", include_in_schema=False)
    def public_state():
        try:
            is_open = storage_ready() and voter_secret() is not None and survey_is_open()
        except (OSError, ValueError, KeyError):
            is_open = False
        return JSONResponse({"open": is_open}, headers=HEADERS)

    @router.get(URL, include_in_schema=False)
    def show_survey():
        try:
            if storage_ready() and voter_secret() is not None and survey_is_open():
                return page()
        except (OSError, ValueError, KeyError):
            pass
        return page(status=404, message="La encuesta no está abierta en este momento.", show=False)

    @router.get(URL + "/voto.js", include_in_schema=False)
    def survey_script():
        return FileResponse(Path(__file__).with_name("encuesta-voto.js"), media_type="text/javascript", headers=HEADERS)

    @router.get(URL + "/voto", include_in_schema=False)
    def vote_status(request: Request):
        path, key = db_path(), voter_secret()
        if not storage_ready() or key is None:
            return offline()
        try:
            if not survey_is_open():
                return JSONResponse({"detail": "La encuesta está cerrada."}, status_code=403, headers=HEADERS)
            voter, profile = identify(request, key)
            if os.environ.get("SURVEY_STORAGE_URL"):
                voted = hostinger_call("status", id=voter)["voted"]
            else:
                with closing(sqlite3.connect(path, timeout=5)) as db, db:
                    db.execute(SCHEMA)
                    voted = db.execute("SELECT 1 FROM respuestas_cuenta WHERE id=?", (voter,)).fetchone() is not None
        except HTTPException as exc:
            return fault(exc)
        except (sqlite3.Error, OSError, ValueError, KeyError):
            return offline()
        return JSONResponse({"voted": voted, "profile": profile}, headers=HEADERS)

    def store_vote(path, voter, values):
        if os.environ.get("SURVEY_STORAGE_URL"):
            result = hostinger_call("vote", id=voter, **{name: values.get(name, "") for name in OPTIONS})
            if result.get("closed") is True:
                return None
            return result["saved"]
        if not survey_is_open():
            return None
        with closing(sqlite3.connect(path, timeout=5)) as db, db:
            db.execute(SCHEMA)
            result = db.execute(
                "INSERT INTO respuestas_cuenta VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO NOTHING",
                (voter, datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 *(values.get(name, "") for name in OPTIONS)),
            )
            return result.rowcount == 1

    @router.post(URL + "/voto", include_in_schema=False)
    async def receive_survey(request: Request):
        path, key = db_path(), voter_secret()
        if not storage_ready() or key is None:
            return offline()
        if request.headers.get("content-type", "").split(";")[0] != "application/x-www-form-urlencoded":
            return JSONResponse({"detail": "Formato de envío no válido."}, status_code=415, headers=HEADERS)
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > 2048:
                return Response(status_code=413, headers=HEADERS)
            raw.extend(chunk)
        try:
            fields = parse_qs(raw.decode("ascii"), keep_blank_values=True, max_num_fields=8)
        except (UnicodeError, ValueError):
            return Response(status_code=400, headers=HEADERS)
        values = {name: choices[0] for name, choices in fields.items() if len(choices) == 1}
        try:
            voter, profile = await run_in_threadpool(identify, request, key)
        except HTTPException as exc:
            return fault(exc)
        values["perfil"] = profile
        for name, choices in OPTIONS.items():
            if values.get(name) not in choices:
                return JSONResponse({"detail": "Elegí una opción para cada pregunta obligatoria."}, status_code=422, headers=HEADERS)
        try:
            saved = await run_in_threadpool(store_vote, path, voter, values)
        except (sqlite3.Error, OSError, ValueError, KeyError):
            return offline()
        if saved is None:
            return JSONResponse({"detail": "La encuesta está cerrada."}, status_code=403, headers=HEADERS)
        return JSONResponse({"voted": True}, status_code=201 if saved else 409, headers=HEADERS)

    return router


def csv_results():
    path = db_path()
    if not storage_ready():
        return Response(status_code=503, headers=HEADERS)
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, delimiter=";")
    writer.writerow(["fecha_utc", *OPTIONS])
    try:
        for date, *answers in sorted(all_rows(path)):
            if answers[0] in OPTIONS["perfil"]:
                writer.writerow([date, *(OPTIONS[k].get(v, "") for k, v in zip(OPTIONS, answers))])
    except (sqlite3.Error, OSError, ValueError, KeyError):
        return Response(status_code=503, headers=HEADERS)
    return Response(buf.getvalue().encode("utf-8-sig"), media_type="text/csv; charset=utf-8",
                    headers={**HEADERS, "Content-Disposition": 'attachment; filename="encuesta-comercio.csv"'})


def build_admin_router(require_admin):
    """Use the calculator's existing platform-admin bearer session."""
    admin = APIRouter()

    def verify(request):
        if len(os.environ.get("ADMIN_ACCESS_SECRET", "").encode()) < 32:
            raise HTTPException(status_code=503, headers=HEADERS)
        try:
            owner_email = os.environ.get("SURVEY_OWNER_EMAIL", "").strip().casefold()
            authorization = request.headers.get("Authorization", "")
            try:
                session = require_admin(authorization)
            except (HTTPException, ValueError, TypeError, UnicodeError) as exc:
                scheme, _, token = authorization.partition(" ")
                if scheme.lower() != "bearer" or not token.strip() or len(token) > 2048:
                    raise HTTPException(status_code=401, detail="Ingresá con tu cuenta de administrador.") from None
                account = verify_calculator_account(authorization)
                user = account.get("user")
                if account.get("is_admin") is not True or not isinstance(user, dict) or not user.get("id"):
                    raise HTTPException(status_code=403, detail="Este panel es solo para el titular de la encuesta.") from None
                session = {"email": user.get("email", "")}
            email = str(session.get("email", "")).strip().casefold()
            if not owner_email or not hmac.compare_digest(owner_email.encode(), email.encode()):
                raise HTTPException(status_code=403, detail="Este panel es solo para el titular de la encuesta.")
        except HTTPException as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail, headers=HEADERS) from None
        except (ValueError, TypeError, UnicodeError):
            raise HTTPException(status_code=401, headers=HEADERS) from None

    @admin.get("/admin/encuesta", include_in_schema=False)
    def admin_page():
        # The public shell contains no survey data or session secrets.
        return FileResponse(Path(__file__).with_name("admin-encuesta.html"), headers=HEADERS)

    @admin.get("/admin/encuesta/resumen", include_in_schema=False)
    def admin_summary(request: Request):
        verify(request)
        path = db_path()
        if not storage_ready():
            return JSONResponse({"detail": "Todavía no se habilitó la encuesta."}, status_code=503, headers=HEADERS)
        rows = {profile: dict.fromkeys(OPTIONS["interes"], 0) for profile in OPTIONS["perfil"]}
        try:
            is_open = survey_is_open()
            for _, profile, _, interest, _ in all_rows(path):
                if profile in rows and interest in rows[profile]:
                    rows[profile][interest] += 1
        except (sqlite3.Error, OSError, ValueError, KeyError):
            return JSONResponse({"detail": "No se pudo leer el resumen."}, status_code=503, headers=HEADERS)
        total = {option: sum(row[option] for row in rows.values()) for option in OPTIONS["interes"]}
        return JSONResponse({"total": total, "por_perfil": rows, "open": is_open}, headers=HEADERS)

    @admin.post("/admin/encuesta/estado", include_in_schema=False)
    async def set_state(request: Request):
        verify(request)
        wanted = request.query_params.get("open")
        if wanted not in ("true", "false"):
            raise HTTPException(status_code=400, headers=HEADERS)
        try:
            result = await run_in_threadpool(hostinger_call, "set-open", open=wanted == "true")
            return JSONResponse({"open": result["open"] is True}, headers=HEADERS)
        except (OSError, ValueError, KeyError):
            return JSONResponse({"detail": "No se pudo cambiar el estado."}, status_code=503, headers=HEADERS)

    @admin.get("/admin/encuesta/resultados.csv", include_in_schema=False)
    def admin_csv(request: Request):
        verify(request)
        return csv_results()

    return admin
