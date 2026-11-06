from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import Timestamps, UUIDPrimaryKey


class ProviderProfile(UUIDPrimaryKey, Timestamps, Base):
    """An endpoint and token an agent's model runs against (perfis de provedor, D1).

    The token is kept Fernet-encrypted and is write-only: no API response carries it, encrypted or not.
    """

    __tablename__ = "provider_profiles"

    name: Mapped[str] = mapped_column(String(200), unique=True)
    base_url: Mapped[str] = mapped_column(String(500))
    token_encrypted: Mapped[str] = mapped_column(String(1000))
