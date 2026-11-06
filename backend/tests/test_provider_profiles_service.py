"""Provider profile service: encryption, token replacement, uniqueness and the guarded delete (perfis de provedor, D1/D3)."""

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.crypto import decrypt
from app.models import ModelCatalogEntry, ProviderProfile
from app.schemas.provider_profiles import ProviderProfileCreate, ProviderProfileUpdate
from app.services import provider_profiles as service
from app.services.errors import ConflictError, NotFoundError, ProviderProfileInUseError
from tests.conftest import run_db


def new(name: str = "GLM", token: str = "secret") -> ProviderProfileCreate:
    return ProviderProfileCreate(name=name, base_url="https://api.example.com", token=token)


def test_create_encrypts_the_token_and_reads_without_it(client: object) -> None:
    async def work(session: AsyncSession) -> tuple[str, str, str]:
        read = await service.create_profile(session, new())
        stored = await session.scalar(select(ProviderProfile.token_encrypted).where(ProviderProfile.id == read.id))
        assert stored is not None
        return read.model_dump_json(), stored, decrypt(stored)

    dumped, stored, plain = run_db(work)
    assert plain == "secret" and stored != "secret"
    assert "token_configured\":true" in dumped
    assert "secret" not in dumped and stored not in dumped


def test_update_keeps_the_token_unless_a_new_one_is_sent(client: object) -> None:
    async def work(session: AsyncSession) -> tuple[str, str, str]:
        profile_id = (await service.create_profile(session, new())).id
        await service.update_profile(session, profile_id, ProviderProfileUpdate(name="Renamed", token=""))
        kept = decrypt((await service.get_profile(session, profile_id)).token_encrypted)
        await service.update_profile(session, profile_id, ProviderProfileUpdate(base_url="https://other.example.com"))
        still = decrypt((await service.get_profile(session, profile_id)).token_encrypted)
        await service.update_profile(session, profile_id, ProviderProfileUpdate(token="replaced"))
        return kept, still, decrypt((await service.get_profile(session, profile_id)).token_encrypted)

    assert run_db(work) == ("secret", "secret", "replaced")


def test_repeated_name_is_a_conflict_but_keeping_your_own_is_not(client: object) -> None:
    async def work(session: AsyncSession) -> None:
        first = await service.create_profile(session, new("A"))
        await service.create_profile(session, new("B"))
        with pytest.raises(ConflictError):
            await service.create_profile(session, new("A"))
        with pytest.raises(ConflictError):
            await service.update_profile(session, first.id, ProviderProfileUpdate(name="B"))
        await service.update_profile(session, first.id, ProviderProfileUpdate(name="A"))

    run_db(work)


def test_unknown_profile_is_not_found(client: object) -> None:
    async def work(session: AsyncSession) -> None:
        with pytest.raises(NotFoundError):
            await service.update_profile(session, uuid.uuid4(), ProviderProfileUpdate(name="X"))
        with pytest.raises(NotFoundError):
            await service.delete_profile(session, uuid.uuid4())

    run_db(work)


def test_delete_is_refused_with_the_models_and_works_once_they_are_unlinked(client: object) -> None:
    async def work(session: AsyncSession) -> list[str]:
        profile_id = (await service.create_profile(session, new())).id
        for title in ("Zeta", "Alpha"):
            session.add(ModelCatalogEntry(title=title, identifier=title.lower(), provider_profile_id=profile_id))
        await session.commit()
        with pytest.raises(ProviderProfileInUseError) as error:
            await service.delete_profile(session, profile_id)
        assert error.value.code == "provider_profile_in_use"
        for entry in (await session.scalars(select(ModelCatalogEntry))).all():
            entry.provider_profile_id = None
        await session.commit()
        await service.delete_profile(session, profile_id)
        assert await session.scalar(select(ProviderProfile).where(ProviderProfile.id == profile_id)) is None
        return [m["title"] for m in error.value.extra["models"]]

    assert run_db(work) == ["Alpha", "Zeta"]
