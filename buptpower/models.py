from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, model_validator

Name = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=32, pattern=r"^[\p{L}\p{N}（）()·._ -]+$"
    ),
]
Secret = Annotated[str, StringConstraints(strip_whitespace=True, min_length=8, max_length=128)]
Level = Annotated[float, Field(ge=0, le=100000, allow_inf_nan=False)]


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Local(Payload):
    code: Secret


class Binding(Payload):
    campus: Literal["西土城", "沙河"]
    building: Name
    number: Name

    @model_validator(mode="after")
    def canonical_number(self):
        # Only this building's prefixed room label has been verified.
        if self.campus == "西土城" and self.building == "学五楼" and "-" in self.number:
            prefix, _, digits = self.number.partition("-")
            if prefix != "5" or not digits.isascii() or not digits.isdigit():
                raise ValueError("请核对学五楼房间号")
            self.number = digits
        return self


class Prefs(Payload):
    threshold: float = Field(ge=0.1, le=10000, allow_inf_nan=False)
    subscribed: bool
    email_on: bool


class Email(Payload):
    email: EmailStr


class Pin(Payload):
    code: str = Field(pattern="^[0-9]{6}$")


class Entry(Payload):
    remaining: Level
    observed: int | None = None


class Report(Entry):
    remaining: Level | None = None
    status: Literal["ok", "reauth", "limited", "unavailable", "room_mismatch"]
    lease: Secret


class Pair(Payload):
    code: Secret


class DemoAction(Payload):
    action: Literal["low", "recover", "stale", "reset", "switch"]
