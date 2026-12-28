from fastapi import APIRouter, Depends, Request, Response

from server.controllers.dependencies import RegistrationService, check_client
from server.controllers.errors import sign_in_redirect
from server.controllers.forms import CredentialForm, render_form

router = APIRouter(tags=["Registration"], dependencies=[Depends(check_client)])


@router.get("/sign-up")
async def sign_up(request: Request) -> Response:
    return await render_form(request, "sign-up.html")


@router.post("/sign-up")
async def register(form: CredentialForm, registration: RegistrationService) -> Response:
    await registration.register(username=form.username, password=form.password.get_secret_value())
    return sign_in_redirect()
