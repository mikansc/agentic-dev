import uuid

from fastapi import APIRouter, Response, status

from app.api.deps import SessionDep
from app.schemas.repo_template import RepoTemplateCreate, RepoTemplateRead, RepoTemplateUpdate
from app.services import repo_templates as service

# Global template catalog: accessible to any authenticated user with write scope (D1, D5, D16).
router = APIRouter(prefix="/repo-templates", tags=["repo-templates"])


@router.get("", response_model=list[RepoTemplateRead])
async def list_repo_templates(session: SessionDep) -> list[RepoTemplateRead]:
    return await service.list_templates(session)


@router.get("/{template_id}", response_model=RepoTemplateRead)
async def get_repo_template(template_id: uuid.UUID, session: SessionDep) -> RepoTemplateRead:
    template = await service.get_template(session, template_id)
    return RepoTemplateRead.model_validate(template)


@router.post("", response_model=RepoTemplateRead, status_code=status.HTTP_201_CREATED)
async def create_repo_template(data: RepoTemplateCreate, session: SessionDep) -> RepoTemplateRead:
    return await service.create_template(session, data)


@router.put("/{template_id}", response_model=RepoTemplateRead)
async def update_repo_template(
    template_id: uuid.UUID, data: RepoTemplateUpdate, session: SessionDep
) -> RepoTemplateRead:
    return await service.update_template(session, template_id, data)


@router.delete("/{template_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_repo_template(template_id: uuid.UUID, session: SessionDep) -> Response:
    await service.delete_template(session, template_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
