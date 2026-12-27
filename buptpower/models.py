from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

Name = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=32, pattern=r"^[\p{L}\p{N}（）()·._ -]+$"
    ),
]
Level = Annotated[float, Field(ge=0, le=100000, allow_inf_nan=False)]


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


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


class LoginEmail(Email):
    @field_validator("email", mode="before")
    @classmethod
    def plain_address(cls, value):
        if not isinstance(value, str):
            raise ValueError("请填写邮箱地址")
        value = value.strip()
        if not value.isascii() or value.count("@") != 1 or any(ch in value for ch in "<>"):
            raise ValueError("请直接填写邮箱地址")
        return value


class LoginPin(LoginEmail, Pin):
    pass


class Entry(Payload):
    remaining: Level
    observed: int | None = None


class DemoAction(Payload):
    action: Literal["low", "recover", "stale", "reset", "switch"]


class Room(Binding):
    floor: int = Field(ge=1, le=99)

    @model_validator(mode="after")
    def check_floor(self):
        if (
            self.campus == "西土城"
            and self.building == "学五楼"
            and not (
                self.number.isascii()
                and self.number.isdigit()
                and 3 <= len(self.number) <= 4
                and int(self.number[:-2]) == self.floor
            )
        ):
            raise ValueError("请核对学五楼的楼层和房间号")
        return self


class Authorization(Payload):
    room: Room
    monitor: bool = False


class PlanState(Payload):
    room: Room
    enabled: bool


class Plan(Payload):
    room: Room
    threshold: float = Field(ge=0.1, le=10000, allow_inf_nan=False)
    email_on: bool
    enabled: bool
    low_alert: bool
    daily: str | None = Field(default=None, pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")

    @model_validator(mode="after")
    def has_alert(self):
        if self.enabled and not (self.daily or self.low_alert):
            raise ValueError("请至少开启一种提醒")
        return self
