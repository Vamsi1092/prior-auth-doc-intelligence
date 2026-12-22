"""Migrations downgrade to base and upgrade again; models and migrations do not drift."""

import pytest
from alembic import command
from sqlalchemy import Engine

from tests.integration.conftest import alembic_config

pytestmark = pytest.mark.integration


def test_downgrade_to_base_and_upgrade_again(engine: Engine, test_url: str) -> None:
    config = alembic_config(test_url)
    engine.dispose()  # release pooled connections so DDL is not blocked

    command.downgrade(config, "base")
    command.upgrade(config, "head")
    command.check(config)  # raises if autogenerate would produce new operations
