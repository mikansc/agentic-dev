from pydantic import BaseModel, ConfigDict


class ErrorResponse(BaseModel):
    """Body of a DomainError and of AuthMiddleware's refusals; some codes add fields (e.g. `usages`, `active`)."""

    model_config = ConfigDict(extra="allow")

    detail: str
    code: str
