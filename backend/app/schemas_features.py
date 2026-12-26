from typing import Literal

from pydantic import BaseModel, Field, field_validator


class PredictionCreate(BaseModel):
    innings: int = Field(ge=1)
    over: int = Field(ge=1, le=50)
    bucket: Literal["0-5", "6-10", "11+"]


class ChatCreate(BaseModel):
    text: str = Field(min_length=1, max_length=500)

    @field_validator("text")
    @classmethod
    def text_must_contain_content(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Message cannot be blank")
        return value


class AskCreate(BaseModel):
    question: str = Field(min_length=1, max_length=500)
