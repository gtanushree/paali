"""The vocabulary of a handover: languages, classes, hazards, limits and note fields.

Everything a safety decision depends on (hazard, machine state, limit, class) is an enum or a
number, so it is rendered into every language by reviewed templates and never machine-translated.
Only the short free-text phrases (problem, action, pending) carry the operator's own words.
"""

import secrets
from datetime import datetime
from enum import IntEnum, StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Language(StrEnum):
    """Languages with reviewed templates. The plan's other eight are added the same way."""

    HINDI = "hi"
    TAMIL = "ta"
    ENGLISH = "en"

    @property
    def bcp47(self) -> str:
        return f"{self.value}-IN"


class Role(StrEnum):
    OPERATOR = "operator"
    SUPERVISOR = "supervisor"
    PLANT_HEAD = "plant_head"
    ADMIN = "admin"


class NoteClass(IntEnum):
    """Ordered, so `max()` raises a class and nothing ever lowers one by accident."""

    INFO = 0
    PENDING = 1
    SAFETY_CRITICAL = 2

    @property
    def label(self) -> str:
        return self.name.lower()


class Hazard(StrEnum):
    GUARD_BYPASSED = "guard_bypassed"
    INTERLOCK_BYPASSED = "interlock_bypassed"
    LEAK = "leak"
    OVERHEATING = "overheating"
    ELECTRICAL = "electrical"
    TEMPORARY_FIX = "temporary_fix"
    MAINTENANCE_IN_PROGRESS = "maintenance_in_progress"
    PERMIT_OPEN = "permit_open"
    ABNORMAL_NOISE = "abnormal_noise"
    VIBRATION = "vibration"
    FIRE_RISK = "fire_risk"
    OTHER = "other"


class MachineState(StrEnum):
    RUNNING = "running"
    RUNNING_RESTRICTED = "running_restricted"
    STOPPED = "stopped"
    LOCKED_OUT = "locked_out"


class LimitParameter(StrEnum):
    SPEED = "speed"
    TEMPERATURE = "temperature"
    PRESSURE = "pressure"
    LOAD = "load"
    OTHER = "other"


class Unit(StrEnum):
    PERCENT = "percent"
    CELSIUS = "celsius"
    BAR = "bar"
    RPM = "rpm"
    KG = "kg"
    AMP = "amp"
    NONE = "none"


class Limit(BaseModel):
    model_config = ConfigDict(frozen=True)

    parameter: LimitParameter
    bound: Literal["max", "min"] = "max"
    value: float
    unit: Unit = Unit.NONE


class Phrase(BaseModel):
    """One short free-text phrase: the speaker's words, and the same in English."""

    model_config = ConfigDict(frozen=True)

    src: str
    en: str


# A field the speaker answered with "nothing" is NONE_SAID, which is different from not said.
NONE_SAID = "none"
FreeField = Phrase | Literal["none"] | None


class NoteFields(BaseModel):
    """The four fields of the plan, plus the safety-bearing structure around them."""

    model_config = ConfigDict(frozen=True)

    problem: Phrase | None = None
    action: FreeField = None
    state: MachineState | None = None
    pending: FreeField = None
    limit: Limit | None = None
    hazards: tuple[Hazard, ...] = ()
    permit_no: str | None = None

    def missing(self) -> list[str]:
        """Fields still unknown, in the order Paali asks for them."""
        order = ("problem", "action", "state", "pending")
        return [name for name in order if getattr(self, name) is None]

    def merged(self, update: "NoteFields") -> "NoteFields":
        """This draft with every field the update states replacing ours."""
        changes = {
            name: value
            for name in type(self).model_fields
            if (value := getattr(update, name)) not in (None, ())
        }
        return self.model_copy(update=changes)


def new_id(prefix: str) -> str:
    """Opaque, prefixed, random: `n_4f2a9c1e0b7d`."""
    return f"{prefix}_{secrets.token_hex(6)}"


def tag_code() -> str:
    """A printed tag's code: 12 base32 characters, unrelated to the machine id."""
    alphabet = "ABCDEFGHJKMNPQRSTVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(12))


class ShiftDef(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    start: str = Field(pattern=r"^\d{2}:\d{2}$")
    hours: int = Field(default=8, ge=1, le=12)


class Rung(BaseModel):
    """One step of the escalation ladder."""

    model_config = ConfigDict(frozen=True)

    role: Role
    after_minutes: int = Field(ge=0)
    attempts: int = Field(default=2, ge=1, le=5)
    retry_minutes: int = Field(default=3, ge=1)


class ShiftInstance(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    name: str
    starts_at: datetime
    ends_at: datetime
