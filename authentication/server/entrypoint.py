from pathlib import Path as FilePath
from typing import Annotated
from fastapi import FastAPI
from fastapi import Request 
from fastapi import Query
from fastapi import Path
from fastapi import status
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates 

from server.endpoints import authentication
  
server_dir = FilePath(__file__).resolve().parent
templates = Jinja2Templates(directory=server_dir / "templates")
static = StaticFiles(directory=server_dir / "static")

api = FastAPI()
api.mount('/static', static, name="static") 
api.include_router(authentication.router, prefix="/api")

@api.get('/sign-in')
async def get_sign_in_form(request: Request, state: Annotated[str | None, Query()] = None): 
    return templates.TemplateResponse(request=request, name='sign-in.html', context={'state': state})

@api.post('/sign-in/{provider}')
async def send_sign_in_form(request: Request, provider: Annotated[str, Path(...)], state: Annotated[str, Query(...)]): 
    url = request.url_for('login', provider=provider).include_query_params(state=state) 
    return RedirectResponse(url=url, status_code=status.HTTP_303_SEE_OTHER)

@api.get("/sign-up")
async def get_sign_up_form(request: Request, state: Annotated[str | None, Query()] = None):
    return templates.TemplateResponse(request=request, name="sign-up.html", context={"state": state})
