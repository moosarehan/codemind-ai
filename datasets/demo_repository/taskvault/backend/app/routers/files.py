"""File management endpoints."""
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import Response

from ..dependencies import get_db
from ..models import User
from ..rbac import require_permission
from ..schemas import FileOut
from ..services import file_service

router = APIRouter(prefix="/api/files", tags=["files"])


def _out(f) -> FileOut:
    return FileOut(id=f.id, filename=f.filename, size_bytes=f.size_bytes, content_type=f.content_type)


@router.post("", response_model=FileOut, status_code=201)
async def upload(file: UploadFile = File(...), db=Depends(get_db), user: User = Depends(require_permission("files:write"))):
    content = await file.read()
    try:
        stored = file_service.save_file(db, user, file.filename or "upload", content,
                                        file.content_type or "application/octet-stream")
    except file_service.FileRejected as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return _out(stored)


@router.get("", response_model=list[FileOut])
def list_my_files(db=Depends(get_db), user: User = Depends(require_permission("files:read"))):
    return [_out(f) for f in file_service.list_files(db, user)]


@router.get("/{file_id}")
def download(file_id: int, db=Depends(get_db), user: User = Depends(require_permission("files:read"))):
    stored = file_service.get_file(db, file_id)
    if stored is None or stored.owner_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found")
    return Response(file_service.read_file(stored), media_type=stored.content_type,
                    headers={"Content-Disposition": f'attachment; filename="{stored.filename}"'})


@router.delete("/{file_id}", status_code=204)
def delete(file_id: int, db=Depends(get_db), user: User = Depends(require_permission("files:delete"))):
    stored = file_service.get_file(db, file_id)
    if stored is None or stored.owner_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found")
    file_service.delete_file(db, user, stored)
