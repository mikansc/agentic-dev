from pydantic import BaseModel


class MeRead(BaseModel):
    username: str
    # Display only; the frontend decides on `permissions`.
    is_admin: bool
    permissions: list[str]
