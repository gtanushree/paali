from collections.abc import AsyncGenerator
from datetime import UTC, datetime

import pytest

from paali.demo.seed import DemoIds, demo_start, seed_plant
from paali.demo.shift import Clock
from paali.log.plantlog import PlantLog
from paali.log.store import Store, open_store
from paali.services import Services, offline

PLANT = "pl_test00000001"


@pytest.fixture
async def store() -> AsyncGenerator[Store]:
    async with open_store(":memory:") as s:
        yield s


@pytest.fixture
def clock() -> Clock:
    return Clock(demo_start(datetime(2026, 12, 1, tzinfo=UTC).date()))


@pytest.fixture
async def ids(store: Store, clock: Clock) -> DemoIds:
    return await seed_plant(store, PLANT, clock(), sandbox=False)


@pytest.fixture
async def log(store: Store, ids: DemoIds, clock: Clock) -> PlantLog:
    return await PlantLog.load(store, PLANT, clock)


@pytest.fixture
def services() -> Services:
    return offline()
