"""AD-134: the per-machine schema of `runners` and the columns the dispatch card fills."""

from app.models import DiscoverTurn, Epic, Project, Runner, TaskCard


def test_runner_model_is_per_machine() -> None:
    columns = set(Runner.__table__.columns.keys())
    assert columns == {
        "id",
        "owner_id",
        "token_id",
        "name",
        "max_parallel",
        "version",
        "system_info",
        "online",
        "last_seen_at",
        "created_at",
        "updated_at",
    }
    unique_index = any(
        index.unique and [column.name for column in index.columns] == ["token_id"]
        for index in Runner.__table__.indexes
    )
    assert Runner.__table__.c.token_id.unique or unique_index


def test_projects_no_longer_limit_parallelism() -> None:
    assert "max_parallel" not in Project.__table__.columns


def test_requested_by_id_exists_on_the_three_tables() -> None:
    for model in (TaskCard, Epic, DiscoverTurn):
        column = model.__table__.c.requested_by_id
        assert column.nullable is True
