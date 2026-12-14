"""GitHub (OAuth or fine-grained read-only token) and Jira integration endpoints.

Tokens are validated against the provider, encrypted at rest and never returned to the client.
"""
from __future__ import annotations

import time

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import audit, encrypt_secret, get_current_user
from app.database.models import IntegrationCredential, User
from app.database.session import get_db
from app.integrations.github import GitHubClient, GitHubError, new_oauth_state, oauth_authorize_url, oauth_exchange_code

router = APIRouter(prefix="/api/integrations", tags=["integrations"])
_oauth_states: dict[str, tuple[str, float]] = {}


class TokenIn(BaseModel):
    token: str = Field(min_length=20, max_length=300)


def cred_out(c: IntegrationCredential) -> dict:
    return {"id": c.id, "provider": c.provider, "account_login": c.account_login, "scopes": c.scopes,
            "created_at": c.created_at}


@router.get("")
def list_integrations(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    s = get_settings()
    creds = db.scalars(select(IntegrationCredential).where(IntegrationCredential.user_id == user.id)).all()
    return {"credentials": [cred_out(c) for c in creds],
            "github_oauth_configured": bool(s.github_client_id and s.github_client_secret),
            "jira_configured": bool(s.jira_base_url and s.jira_email and s.jira_api_token)}


@router.post("/github/token", status_code=201)
def add_github_token(body: TokenIn, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Store a fine-grained personal access token (recommended: read-only Contents, Issues, Pull requests, Metadata)."""
    client = GitHubClient(body.token)
    try:
        info = client.user()
    except GitHubError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Token rejected by GitHub: {exc}") from exc
    finally:
        client.close()
    cred = IntegrationCredential(user_id=user.id, provider="GITHUB", encrypted_token=encrypt_secret(body.token),
                                 account_login=info.get("login"), scopes="fine-grained/pat")
    db.add(cred)
    db.commit()
    audit(db, user.id, "integration.github_token", "credential", cred.id, request)
    return cred_out(cred)


@router.get("/github/oauth/start")
def github_oauth_start(user: User = Depends(get_current_user)):
    try:
        state = new_oauth_state()
        _oauth_states[state] = (user.id, time.time())
        return {"authorize_url": oauth_authorize_url(state)}
    except GitHubError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc


@router.get("/github/oauth/callback")
def github_oauth_callback(code: str, state: str, request: Request, db: Session = Depends(get_db)):
    entry = _oauth_states.pop(state, None)
    if not entry or time.time() - entry[1] > 600:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid or expired OAuth state")
    user_id = entry[0]
    try:
        tok = oauth_exchange_code(code)
        client = GitHubClient(tok["access_token"])
        login = client.user().get("login")
        client.close()
    except GitHubError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    cred = IntegrationCredential(user_id=user_id, provider="GITHUB", encrypted_token=encrypt_secret(tok["access_token"]),
                                 account_login=login, scopes=tok.get("scope"))
    db.add(cred)
    db.commit()
    audit(db, user_id, "integration.github_oauth", "credential", cred.id, request)
    return RedirectResponse(f"{get_settings().frontend_url}/import?github=connected")


@router.delete("/{credential_id}", status_code=204)
def delete_credential(credential_id: str, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cred = db.get(IntegrationCredential, credential_id)
    if not cred or cred.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Credential not found")
    db.delete(cred)
    db.commit()
    audit(db, user.id, "integration.delete", "credential", credential_id, request)
