from typing import Annotated
from fastapi import APIRouter
from fastapi import Request
from fastapi import Path, Query 

router = APIRouter()

@router.get("/login/{provider}")
async def login(request: Request, provider: Annotated[str, Path(...)], state: Annotated[str | None, Query()] = None):
    redirect = request.url_for('callback', provider=provider)
    print(redirect)

@router.get("/callback/{provider}") 
async def callback(request: Request, provider: Annotated[str, Path(...)]):  
    request.session['session'] = ['12345'] 
#    return RedirectResponse(url='client_redirect_url')


""" 
    async def redirect(self, request: Request, provider: str, state: str):
        redirect = request.url_for('callback', provider=provider)
        if provider == 'google':
           return await self.oauth.google.authorize_redirect(request, redirect, state=quote(dumps({'client_redirect_url': state})))

    async def callback(self, request: Request, provider: str):     
        request.session['session'] = ['12345']
        if provider == 'google':
            token = await self.oauth.google.authorize_access_token(request)     
            print(token)
        state = loads(unquote(request.query_params["state"]))
        return RedirectResponse(url=state['client_redirect_url']) 
"""