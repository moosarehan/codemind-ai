"""Workspace management."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import audit, get_current_user, require_workspace
from app.database.models import Repository, User, Workspace, WorkspaceMembership
from app.database.session import get_db

router = APIRouter(prefix="/api/workspaces", tags=["workspaces"])


class WorkspaceIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)


def ws_out(db: Session, ws: Workspace, role: str) -> dict:
    count = db.scalar(select(func.count()).select_from(Repository).where(Repository.workspace_id == ws.id))
    return {"id": ws.id, "name": ws.name, "owner_id": ws.owner_id, "role": role, "repository_count": count,
            "created_at": ws.created_at}


@router.get("")
def list_workspaces(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(Workspace, WorkspaceMembership.role).join(
        WorkspaceMembership, WorkspaceMembership.workspace_id == Workspace.id).where(WorkspaceMembership.user_id == user.id)
        .order_by(Workspace.created_at)).all()
    return [ws_out(db, ws, role) for ws, role in rows]


@router.post("", status_code=201)
def create_workspace(body: WorkspaceIn, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ws = Workspace(name=body.name.strip(), owner_id=user.id)
    db.add(ws)
    db.flush()
    db.add(WorkspaceMembership(workspace_id=ws.id, user_id=user.id, role="owner"))
    db.commit()
    audit(db, user.id, "workspace.create", "workspace", ws.id, request)
    return ws_out(db, ws, "owner")


@router.get("/{workspace_id}")
def get_workspace(workspace_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ws = require_workspace(db, user, workspace_id)
    role = db.scalar(select(WorkspaceMembership.role).where(WorkspaceMembership.workspace_id == ws.id,
                                                            WorkspaceMembership.user_id == user.id))
    return ws_out(db, ws, role)


@router.delete("/{workspace_id}", status_code=204)
async def delete_workspace(workspace_id: str, request: Request, user: User = Depends(get_current_user),
                           db: Session = Depends(get_db)):
    from app.api.repositories import delete_repository_everywhere

    ws = require_workspace(db, user, workspace_id, "owner")
    repo_ids = list(db.scalars(select(Repository.id).where(Repository.workspace_id == ws.id)))
    for rid in repo_ids:
        await delete_repository_everywhere(request.app, rid)
    db.delete(db.get(Workspace, ws.id))
    db.commit()
    audit(db, user.id, "workspace.delete", "workspace", workspace_id, request)
