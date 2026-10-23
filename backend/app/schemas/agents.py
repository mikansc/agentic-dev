from pydantic import BaseModel, ConfigDict, Field


class AgentSpec(BaseModel):
    """One agent step in a phase or column pipeline. List position defines execution order."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    model: str | None = None
    prompt: str = ""
    skills: list[str] = Field(default_factory=list)
    # Optional explicit shell command for the runner instead of invoking an LLM agent CLI.
    command: str | None = None
