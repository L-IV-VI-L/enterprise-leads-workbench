import sqlite3
from contextlib import asynccontextmanager, closing, contextmanager
from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .auth import (
    SESSION_COOKIE,
    SESSION_SECONDS,
    create_session,
    initialize_auth,
    revoke_session,
    session_valid,
)
from .config import AI_DB, ALLOWED_HOSTS, FRONTEND_DIR, PUBLIC_ORIGIN
from .writer import (
    MODEL_NAME,
    CompanyProfile,
    DraftInput,
    GenerationRequest,
    WritingError,
    character_count,
    generate_mail,
    model_configured,
)


STATIC_FILES = {
    'index.html': 'text/html',
    'login.html': 'text/html',
    'login.js': 'text/javascript',
    'login.css': 'text/css',
    'login-background-wide.webp': 'image/webp',
    'login-background-night.webp': 'image/webp',
    'juguang-logo.png': 'image/png',
    'app.css': 'text/css',
    'tokens.css': 'text/css',
    'app.js': 'text/javascript',
    'ai-writing.js': 'text/javascript',
    'company-data.js': 'text/javascript',
}
PUBLIC_PATHS = {
    '/login',
    '/login/',
    '/login.html',
    '/login.js',
    '/login.css',
    '/login-background-wide.webp',
    '/login-background-night.webp',
    '/juguang-logo.png',
    '/app.css',
    '/tokens.css',
    '/api/auth/login',
    '/healthz',
}


@contextmanager
def database():
    with closing(sqlite3.connect(AI_DB, timeout=5)) as connection, connection:
        connection.row_factory = sqlite3.Row
        yield connection


@asynccontextmanager
async def lifespan(_app):
    initialize_auth()
    AI_DB.parent.mkdir(parents=True, exist_ok=True)
    with database() as connection:
        connection.executescript('''
            CREATE TABLE IF NOT EXISTS company_profile (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                document TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS mail_drafts (
                id TEXT PRIMARY KEY,
                document TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
        ''')
    yield


app = FastAPI(
    title='企业线索工作台',
    version='0.1.0',
    lifespan=lifespan,
    openapi_url=None if PUBLIC_ORIGIN else '/openapi.json',
    redirect_slashes=False,
)


class LoginInput(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=100)


@app.middleware('http')
async def require_authentication(request: Request, call_next):
    path = request.url.path
    origin = request.headers.get('origin')
    expected_origin = PUBLIC_ORIGIN or str(request.base_url).rstrip('/')
    if request.method not in {'GET', 'HEAD', 'OPTIONS'} and origin and origin != expected_origin:
        response = JSONResponse({'detail': '请求来源无效。'}, status_code=403)
    elif path in PUBLIC_PATHS or await run_in_threadpool(session_valid, request.cookies.get(SESSION_COOKIE)):
        response = await call_next(request)
    elif path in {'/', '/index.html'}:
        response = RedirectResponse('/login', status_code=303)
    else:
        response = JSONResponse({'detail': '请登录后继续。'}, status_code=401)
    response.headers['Cache-Control'] = 'no-store'
    return response


app.add_middleware(TrustedHostMiddleware, allowed_hosts=ALLOWED_HOSTS)


@app.get('/healthz', status_code=204, include_in_schema=False)
def health():
    return Response(status_code=204)


@app.get('/login/', include_in_schema=False)
@app.get('/login.html', include_in_schema=False)
def redirect_login():
    return RedirectResponse('/login', status_code=303)


@app.get('/login', include_in_schema=False)
def login_page(request: Request):
    if session_valid(request.cookies.get(SESSION_COOKIE)):
        return RedirectResponse('/', status_code=303)
    return asset('login.html')


@app.post('/api/auth/login', status_code=204)
def login(credentials: LoginInput, request: Request, response: Response):
    token = create_session(credentials.username.strip(), credentials.password, request.cookies.get(SESSION_COOKIE))
    if token is None:
        raise HTTPException(status_code=401, detail='账号或密码错误。')
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=SESSION_SECONDS,
        httponly=True,
        secure=bool(PUBLIC_ORIGIN) or request.url.scheme == 'https',
        samesite='strict',
    )


@app.get('/api/auth/session', status_code=204)
def check_session():
    return Response(status_code=204)


@app.post('/api/auth/logout', status_code=204)
def logout(request: Request, response: Response):
    revoke_session(request.cookies.get(SESSION_COOKIE))
    response.delete_cookie(
        SESSION_COOKIE,
        httponly=True,
        secure=bool(PUBLIC_ORIGIN) or request.url.scheme == 'https',
        samesite='strict',
    )


@app.exception_handler(RequestValidationError)
async def bad_input(_request, error):
    details = error.errors()
    invalid_variable = any('工作台支持的邮件变量' in item.get('msg', '') for item in details)
    message = '请使用工作台支持的邮件变量。' if invalid_variable else '请检查必填项、字数范围和字段长度。'
    return JSONResponse({'detail': message}, status_code=422)


@app.get('/api/ai-writing/status')
def ai_status():
    return {'model': MODEL_NAME, 'configured': model_configured()}


@app.get('/api/ai-writing/profile', response_model=CompanyProfile | None)
def read_profile():
    with database() as connection:
        row = connection.execute('SELECT document FROM company_profile WHERE id = 1').fetchone()
    return CompanyProfile.model_validate_json(row['document']) if row else None


@app.put('/api/ai-writing/profile', response_model=CompanyProfile)
def save_profile(profile: CompanyProfile):
    with database() as connection:
        connection.execute('''
            INSERT INTO company_profile (id, document) VALUES (1, ?)
            ON CONFLICT(id) DO UPDATE SET document = excluded.document
        ''', (profile.model_dump_json(),))
    return profile


@app.post('/api/ai-writing/generate')
async def generate(request: GenerationRequest):
    try:
        return await generate_mail(request)
    except WritingError as error:
        raise HTTPException(status_code=error.status_code, detail=str(error)) from error


def draft_response(draft_id, draft, updated_at):
    return {'id': draft_id, **draft.model_dump(), 'updated_at': updated_at, 'character_count': character_count(draft.body)}


@app.get('/api/ai-writing/drafts')
def list_drafts():
    with database() as connection:
        rows = connection.execute('SELECT * FROM mail_drafts ORDER BY updated_at DESC, id').fetchall()
    return [draft_response(row['id'], DraftInput.model_validate_json(row['document']), row['updated_at']) for row in rows]


@app.post('/api/ai-writing/drafts', status_code=201)
def create_draft(draft: DraftInput):
    draft_id = str(uuid4())
    updated_at = datetime.now(timezone.utc).isoformat()
    with database() as connection:
        connection.execute('INSERT INTO mail_drafts VALUES (?, ?, ?)', (draft_id, draft.model_dump_json(), updated_at))
    return draft_response(draft_id, draft, updated_at)


@app.put('/api/ai-writing/drafts/{draft_id}')
def update_draft(draft_id: UUID, draft: DraftInput):
    updated_at = datetime.now(timezone.utc).isoformat()
    with database() as connection:
        row = connection.execute('UPDATE mail_drafts SET document = ?, updated_at = ? WHERE id = ?',
                                 (draft.model_dump_json(), updated_at, str(draft_id)))
        if not row.rowcount:
            raise HTTPException(status_code=404, detail='找不到这篇文稿，请返回列表刷新。')
    return draft_response(str(draft_id), draft, updated_at)


@app.get('/', include_in_schema=False)
def index():
    return asset('index.html')


@app.get('/{name}', include_in_schema=False)
def asset(name: str):
    media_type = STATIC_FILES.get(name)
    if not media_type:
        raise HTTPException(status_code=404, detail='页面不存在。')
    return FileResponse(FRONTEND_DIR / name, media_type=media_type)
