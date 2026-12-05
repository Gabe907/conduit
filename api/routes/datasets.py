import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from api.security import get_current_user, require_role
from shared.db import get_db
from shared.models import Dataset, User, UserRole
from shared.storage import generate_download_url, generate_upload_url

router = APIRouter(prefix="/datasets", tags=["datasets"])


class UploadUrlRequest(BaseModel):
    name: str
    size_bytes: int | None = None


class UploadUrlResponse(BaseModel):
    dataset_id: uuid.UUID
    object_key: str
    upload_url: str


class DownloadUrlResponse(BaseModel):
    dataset_id: uuid.UUID
    name: str
    download_url: str


@router.post("/upload-url", response_model=UploadUrlResponse, status_code=status.HTTP_201_CREATED)
async def create_upload_url(
    body: UploadUrlRequest,
    current_user: User = Depends(require_role(UserRole.ADMIN, UserRole.MEMBER)),
    db: AsyncSession = Depends(get_db),
):
    dataset_id = uuid.uuid4()
    object_key = f"orgs/{current_user.org_id}/datasets/{dataset_id}/{body.name}"

    dataset = Dataset(
        id=dataset_id,
        org_id=current_user.org_id,
        uploaded_by=current_user.id,
        name=body.name,
        object_key=object_key,
        size_bytes=body.size_bytes,
    )
    db.add(dataset)
    await db.commit()

    upload_url = generate_upload_url(object_key)
    return UploadUrlResponse(
        dataset_id=dataset_id,
        object_key=object_key,
        upload_url=upload_url,
    )


@router.get("/{dataset_id}/download-url", response_model=DownloadUrlResponse)
async def get_download_url(
    dataset_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Dataset).where(
            Dataset.id == dataset_id,
            Dataset.org_id == current_user.org_id,
        )
    )
    dataset = result.scalar_one_or_none()
    if not dataset:
        raise HTTPException(status_code=404, detail="Dataset not found")

    download_url = generate_download_url(dataset.object_key)
    return DownloadUrlResponse(
        dataset_id=dataset.id,
        name=dataset.name,
        download_url=download_url,
    )