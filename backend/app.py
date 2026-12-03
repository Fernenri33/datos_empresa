import os
import json
from uuid import uuid4
from typing import Any, Dict, List

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from backend.config import BASE_DIR, AUTH_DB_PATH, DATA_DB_PATH, AUTH_COOKIE_SECURE, AUTH_SESSION_HOURS
from backend.auth import AuthStore, COOKIE_NAME, LoginRateLimited
from backend.data_store import DataStore
from backend.services.ai_service import AIService
from backend.services.pdf_service import PDFService
from backend.utils.csv_utils import infer_business_columns, parse_csv_text, parse_json_text
from backend.utils.metrics import build_business_metrics
from backend.utils.charts import build_charts

app = FastAPI(title="Dashboard Empresarial IA")
app.state.auth_store = AuthStore(AUTH_DB_PATH, session_seconds=AUTH_SESSION_HOURS * 3600)
app.state.data_store = DataStore(DATA_DB_PATH)


@app.middleware('http')
async def require_login(request: Request, call_next):
    public = {'/login', '/api/auth/login', '/register', '/api/auth/register', '/health',
              '/static/styles.css', '/static/login.js', '/static/register.js',
              '/static/chat.js', '/static/chat.css'}
    # Same-origin requests only; protect cookie-authenticated actions and login from CSRF.
    origin = request.headers.get('origin')
    if request.method not in {'GET', 'HEAD', 'OPTIONS'} and (
        (origin and origin != str(request.base_url).rstrip('/')) or
        request.headers.get('sec-fetch-site') == 'cross-site'
    ):
        return JSONResponse({'detail': 'Solicitud de origen no permitido.'}, status_code=403)
    if request.url.path not in public:
        email = await run_in_threadpool(request.app.state.auth_store.session_email, request.cookies.get(COOKIE_NAME))
        if not email:
            response = (JSONResponse({'detail': 'Tu sesión terminó. Inicia sesión para continuar.'}, status_code=401)
                        if request.url.path.startswith('/api/') or 'text/html' not in request.headers.get('accept', '') and request.url.path != '/'
                        else RedirectResponse('/login', status_code=303))
            response.headers['Cache-Control'] = 'no-store'
            response.delete_cookie(COOKIE_NAME, path='/', secure=AUTH_COOKIE_SECURE, httponly=True, samesite='strict')
            return response
        request.state.email = email
    response = await call_next(request)
    response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['Referrer-Policy'] = 'same-origin'
    return response

app.mount("/static", StaticFiles(directory=os.path.join(BASE_DIR, "frontend")), name="static")


class UploadPayload(BaseModel):
    filename: str = Field(..., min_length=1)
    content: str = Field(..., min_length=1)


class LoginPayload(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=1, max_length=1024)


@app.get('/login', include_in_schema=False)
def login_page(request: Request):
    if request.app.state.auth_store.session_email(request.cookies.get(COOKIE_NAME)):
        return RedirectResponse('/', status_code=303)
    return FileResponse(os.path.join(BASE_DIR, 'frontend', 'login.html'))


@app.post('/api/auth/login')
def login(payload: LoginPayload, request: Request):
    store = request.app.state.auth_store
    try:
        store.check_login_limit(request.client.host if request.client else 'unknown', payload.email)
    except LoginRateLimited as exc:
        raise HTTPException(status_code=429, detail='Demasiados intentos. Espera un minuto e inténtalo de nuevo.', headers={'Retry-After': str(exc.retry_after)})
    email = store.authenticate(payload.email, payload.password)
    if not email:
        raise HTTPException(status_code=401, detail='Correo o contraseña incorrectos.')
    store.end_session(request.cookies.get(COOKIE_NAME))
    token = store.create_session(email)
    response = JSONResponse({'email': email})
    response.set_cookie(COOKIE_NAME, token, max_age=store.session_seconds, httponly=True,
                        secure=AUTH_COOKIE_SECURE, samesite='strict', path='/')
    return response

class RegisterPayload(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=12, max_length=1024)


@app.get('/register', include_in_schema=False)
def register_page(request: Request):
    if request.app.state.auth_store.session_email(request.cookies.get(COOKIE_NAME)):
        return RedirectResponse('/', status_code=303)
    return FileResponse(os.path.join(BASE_DIR, 'frontend', 'register.html'))


@app.post('/api/auth/register')
def register(payload: RegisterPayload, request: Request):
    store = request.app.state.auth_store
    try:
        store.check_login_limit(request.client.host if request.client else 'unknown', payload.email)
    except LoginRateLimited as exc:
        raise HTTPException(
            status_code=429,
            detail='Demasiados intentos. Espera un minuto e inténtalo de nuevo.',
            headers={'Retry-After': str(exc.retry_after)}
        )
    try:
        email = store.create_user(payload.email, payload.password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    store.end_session(request.cookies.get(COOKIE_NAME))
    token = store.create_session(email)
    response = JSONResponse({'email': email})
    response.set_cookie(
        COOKIE_NAME, token, max_age=store.session_seconds, httponly=True,
        secure=AUTH_COOKIE_SECURE, samesite='strict', path='/'
    )
    return response

@app.get('/api/auth/me')
def current_user(request: Request):
    return {'email': request.state.email}


@app.post('/api/auth/logout')
def logout(request: Request):
    request.app.state.auth_store.end_session(request.cookies.get(COOKIE_NAME))
    response = JSONResponse({'message': 'Sesión cerrada.'})
    response.delete_cookie(COOKIE_NAME, path='/', secure=AUTH_COOKIE_SECURE, httponly=True, samesite='strict')
    return response


class AnalyzePayload(BaseModel):
    rows: List[Dict[str, Any]]
    metrics: Dict[str, Any]


class ExportReport(BaseModel):
    filename: str = Field(..., min_length=1)
    rows: List[Dict[str, Any]] = Field(..., min_length=1)
    analysis: str = ''
    status: str = ''


class ExportPayload(BaseModel):
    reports: List[ExportReport] = Field(..., min_length=1)
    report_text: str


class SaveDatasetPayload(BaseModel):
    filename: str = Field(..., min_length=1, max_length=255)
    rows: List[Dict[str, Any]] = Field(..., min_length=1)


class ChatPayload(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)
    dataset_ids: List[str] = Field(default_factory=list)
    session_datasets: List[SaveDatasetPayload] = Field(default_factory=list)
    history: List[Dict[str, str]] = Field(default_factory=list)
    conversation_id: str | None = None


class ConversationTitle(BaseModel):
    title: str = Field(..., min_length=1, max_length=120)


@app.get('/api/conversations')
def list_conversations(request: Request):
    return {'conversations': request.app.state.data_store.list_conversations(request.state.email)}


@app.get('/api/conversations/{conversation_id}')
def get_conversation(conversation_id: str, request: Request):
    conversation = request.app.state.data_store.get_conversation(request.state.email, conversation_id)
    if not conversation:
        raise HTTPException(status_code=404, detail='Conversación no encontrada.')
    return conversation


@app.patch('/api/conversations/{conversation_id}')
def rename_conversation(conversation_id: str, payload: ConversationTitle, request: Request):
    if not payload.title.strip():
        raise HTTPException(status_code=400, detail='Escribe un nombre para la conversación.')
    if not request.app.state.data_store.edit_conversation(request.state.email, conversation_id, payload.title.strip()):
        raise HTTPException(status_code=404, detail='Conversación no encontrada.')
    return {'updated': True}


@app.delete('/api/conversations/{conversation_id}')
def delete_conversation(conversation_id: str, request: Request):
    if not request.app.state.data_store.edit_conversation(request.state.email, conversation_id):
        raise HTTPException(status_code=404, detail='Conversación no encontrada.')
    return {'deleted': True}


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.post("/api/upload")
def upload_data(payload: UploadPayload):
    content = payload.content
    file_name = payload.filename.lower()

    try:
        if file_name.endswith('.csv'):
            rows = parse_csv_text(content)
        elif file_name.endswith('.json'):
            rows = parse_json_text(content)
        else:
            raise ValueError("Formato no soportado. Usa CSV o JSON.")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"No se pudo leer el archivo: {exc}")

    if not rows:
        raise HTTPException(status_code=400, detail="El archivo no contiene filas válidas.")

    inferred_columns = infer_business_columns(rows)
    metrics = build_business_metrics(rows, inferred_columns)

    return {
        "rows": rows,
        "metrics": metrics,
        "inferred_columns": inferred_columns,
        "filename": payload.filename,
        "charts": build_charts(rows),
    }


@app.post("/api/analyze")
def analyze_data(payload: AnalyzePayload):
    try:
        ai_service = AIService()
        analysis = ai_service.analyze(build_business_metrics(payload.rows, infer_business_columns(payload.rows)), payload.rows)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Error al consultar OpenAI: {exc}")

    return {"analysis": analysis}


@app.post("/api/datasets")
def save_dataset(payload: SaveDatasetPayload, request: Request):
    dataset_id = request.app.state.data_store.save_dataset(
        request.state.email,
        payload.filename,
        payload.rows,
    )
    return {"id": dataset_id, "filename": payload.filename}


@app.get("/api/datasets")
def list_datasets(request: Request):
    return {"datasets": request.app.state.data_store.list_datasets(request.state.email)}


@app.get("/api/datasets/{dataset_id}")
def get_dataset(dataset_id: str, request: Request):
    stored = request.app.state.data_store.get_dataset(request.state.email, dataset_id)
    if not stored:
        raise HTTPException(status_code=404, detail="Archivo no encontrado.")
    try:
        rows = json.loads(stored['content'])
    except json.JSONDecodeError:
        raise HTTPException(status_code=500, detail="El archivo guardado no contiene datos válidos.")
    inferred_columns = infer_business_columns(rows)
    return {
        "id": stored['id'],
        "filename": stored['filename'],
        "rows": rows,
        "inferred_columns": inferred_columns,
        "metrics": build_business_metrics(rows, inferred_columns),
        "charts": build_charts(rows),
        "created_at": stored['created_at'],
    }


@app.delete('/api/datasets')
def delete_all_datasets(request: Request):
    return {'deleted': request.app.state.data_store.delete_all_datasets(request.state.email)}


@app.delete("/api/datasets/{dataset_id}")
def delete_dataset(dataset_id: str, request: Request):
    deleted = request.app.state.data_store.delete_dataset(request.state.email, dataset_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Archivo no encontrado.")
    return {"deleted": True}


@app.get("/chat")
def chat_page():
    return FileResponse(os.path.join(BASE_DIR, "frontend", "chat.html"))


@app.get("/api/chat/messages")
def chat_messages(request: Request, dataset_id: str = None):
    if dataset_id:
        if not request.app.state.data_store.get_dataset(request.state.email, dataset_id):
            raise HTTPException(status_code=404, detail="Archivo no encontrado.")
    return {"messages": request.app.state.data_store.list_messages(request.state.email, dataset_id)}


@app.post("/api/chat")
def chat_with_data(payload: ChatPayload, request: Request):
    if payload.conversation_id:
        conversation = request.app.state.data_store.get_conversation(request.state.email, payload.conversation_id)
        if not conversation:
            raise HTTPException(status_code=404, detail='Conversación no encontrada.')
        try:
            answer = AIService().chat(conversation['datasets'], conversation['messages'], payload.message)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f'Error al consultar OpenAI: {exc}')
        if not request.app.state.data_store.save_conversation_turn(request.state.email, payload.conversation_id, payload.message, answer):
            raise HTTPException(status_code=404, detail='Conversación eliminada durante la consulta.')
        return {'answer': answer, 'conversation_id': payload.conversation_id}
    datasets = []
    for dataset_id in payload.dataset_ids:
        stored = request.app.state.data_store.get_dataset(request.state.email, dataset_id)
        if not stored:
            raise HTTPException(status_code=404, detail="Uno de los archivos seleccionados ya no existe.")
        try:
            rows = json.loads(stored['content'])
        except json.JSONDecodeError:
            raise HTTPException(status_code=500, detail="El archivo guardado no contiene datos válidos.")
        datasets.append({'filename': stored['filename'], 'rows': rows})

    datasets.extend({'filename': item.filename, 'rows': item.rows} for item in payload.session_datasets)
    if not datasets:
        raise HTTPException(status_code=400, detail="Selecciona al menos un archivo para iniciar el chat.")

    dataset_id = payload.dataset_ids[0] if payload.dataset_ids and not payload.session_datasets else None
    history = (request.app.state.data_store.list_messages(request.state.email, dataset_id)
               if dataset_id else payload.history[-20:])
    if dataset_id:
        request.app.state.data_store.add_message(request.state.email, dataset_id, 'user', payload.message)
    try:
        ai_service = AIService()
        answer = ai_service.chat(datasets, history, payload.message)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Error al consultar OpenAI: {exc}")
    if dataset_id:
        request.app.state.data_store.add_message(request.state.email, dataset_id, 'assistant', answer)
    return {"answer": answer}


@app.post('/api/conversations')
def create_conversation(payload: ChatPayload, request: Request):
    datasets = []
    for dataset_id in payload.dataset_ids:
        stored = request.app.state.data_store.get_dataset(request.state.email, dataset_id)
        if not stored:
            raise HTTPException(status_code=404, detail='Archivo no encontrado.')
        datasets.append({'filename': stored['filename'], 'rows': json.loads(stored['content'])})
    datasets.extend({'filename': item.filename, 'rows': item.rows} for item in payload.session_datasets)
    if not datasets:
        raise HTTPException(status_code=400, detail='Selecciona al menos un archivo.')
    conversation_id = request.app.state.data_store.create_conversation(request.state.email, payload.message.strip()[:120] or 'Nuevo chat', datasets)
    return {'id': conversation_id}


@app.post("/api/export-pdf")
def export_pdf(payload: ExportPayload):
    # Export a snapshot of the existing report; never regenerate it with AI.
    reports = [{
        'filename': report.filename,
        'analysis': report.analysis,
        'status': report.status,
        'metrics': build_business_metrics(report.rows, infer_business_columns(report.rows)),
        'charts': build_charts(report.rows),
    } for report in payload.reports]
    output_dir = os.path.join(BASE_DIR, "exports")
    os.makedirs(output_dir, exist_ok=True)
    file_name = f'analisis_{uuid4().hex}.pdf'
    output_path = os.path.join(output_dir, file_name)
    PDFService.build_collection_pdf('Análisis Empresarial', reports, payload.report_text, output_path)
    return {"download_url": f"/api/download-pdf?file={file_name}"}


@app.get("/api/download-pdf")
def download_pdf(file: str):
    if os.path.basename(file) != file or "/" in file or "\\" in file:
        raise HTTPException(status_code=400, detail="Nombre de archivo inválido")
    file_path = os.path.join(BASE_DIR, "exports", file)
    if not os.path.isfile(file_path):
        raise HTTPException(status_code=404, detail="Archivo PDF no encontrado")
    return FileResponse(file_path, media_type="application/pdf", filename=file)


@app.get("/files/{file_name}")
def serve_pdf_file(file_name: str):
    file_path = os.path.join(BASE_DIR, "exports", file_name)
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="Archivo no encontrado")
    return FileResponse(file_path, media_type="application/pdf", filename=file_name)


@app.get("/")
def serve_frontend():
    return FileResponse(os.path.join(BASE_DIR, "frontend", "index.html"))
