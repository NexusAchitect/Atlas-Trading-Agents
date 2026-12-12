from pydantic import EmailStr, Field

from app.schemas.common import Contract


class Register(Contract):
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)
    name: str = Field(min_length=2, max_length=80)


class Login(Contract):
    email: EmailStr
    password: str = Field(max_length=128)
    otp: str | None = Field(default=None, pattern=r"^\d{6}$")


class TokenInput(Contract):
    token: str = Field(min_length=20, max_length=128)


class Forgot(Contract):
    email: EmailStr


class Reset(TokenInput):
    password: str = Field(min_length=12, max_length=128)


class StepUp(Contract):
    password: str = Field(max_length=128)


class OTPInput(Contract):
    otp: str = Field(pattern=r"^\d{6}$")


class RecoverInput(Contract):
    email: EmailStr
    password: str = Field(max_length=128)
    code: str = Field(min_length=8, max_length=64)
