"""Local constrained chat fixture. No tokenizer, model, SQL or BI calls."""

import json
from typing import Literal

from jsonschema import Draft202012Validator, FormatChecker
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from ...http.contract import ROOT, WORKFLOW, InvalidWire, decode, encode

PROFILE = WORKFLOW["profiles"]["development"]
SCHEMA = json.loads((ROOT / "contracts/agent.schema.json").read_text())
VALIDATOR = Draft202012Validator(SCHEMA, format_checker=FormatChecker())
CASES = json.loads((ROOT / "examples/agent.json").read_text())["accepted"]
FIXTURES = dict(
    zip(("fixture:t4", "fixture:t5", "fixture:clarify", "fixture:lookup"), CASES, strict=True)
)
ALIAS = "kestrel-synthetic"


class Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class Message(Strict):
    role: Literal["user"]
    content: str = Field(min_length=1, max_length=8000)


class Chat(Strict):
    model: Literal["kestrel-synthetic"]
    messages: list[Message] = Field(min_length=1, max_length=1)
    temperature: Literal[0] = 0
    stream: Literal[False] = False
    max_tokens: int = Field(ge=1, le=PROFILE["output_cap"])

    @field_validator("temperature", mode="before")
    @classmethod
    def integer_zero(cls, value):
        if type(value) is not int:
            raise ValueError("integer_required")
        return value

    @field_validator("stream", mode="before")
    @classmethod
    def boolean_false(cls, value):
        if value is not False:
            raise ValueError("boolean_required")
        return value


class Reply(Strict):
    role: Literal["assistant"]
    content: str


class Choice(Strict):
    index: Literal[0]
    finish_reason: Literal["stop"]
    message: Reply

    @field_validator("index", mode="before")
    @classmethod
    def integer_index(cls, value):
        if type(value) is not int:
            raise ValueError("integer_required")
        return value


class Completion(Strict):
    id: str
    object: Literal["chat.completion"]
    model: Literal["kestrel-synthetic"]
    choices: list[Choice] = Field(min_length=1, max_length=1)


def complete(chat: Chat) -> Completion:
    # Synthetic budget counts UTF-8 bytes including the fixture envelope, never real tokens.
    if len(encode(chat.model_dump())) > PROFILE["input_cap"]:
        raise InvalidWire("input_budget")
    key = chat.messages[0].content
    if key not in FIXTURES:
        raise InvalidWire("unknown_fixture")
    proposal = FIXTURES[key]
    if not VALIDATOR.is_valid(proposal):
        raise InvalidWire("invalid_fixture")
    payload = encode(proposal)
    if len(payload) > chat.max_tokens:
        raise InvalidWire("output_budget")
    return Completion(
        id="synthetic-" + key.split(":")[1],
        object="chat.completion",
        model=ALIAS,
        choices=[
            Choice(
                index=0, finish_reason="stop", message=Reply(role="assistant", content=payload.decode())
            )
        ],
    )


def read_fixture(chat: Chat, data: bytes) -> dict:
    """Verify a synthetic exchange exactly. No tool dispatch or live model eligibility."""
    try:
        reply = Completion.model_validate(decode(data))
    except ValidationError:
        raise InvalidWire("invalid_completion") from None
    proposal = decode(reply.choices[0].message.content.encode(), chat.max_tokens)
    if not VALIDATOR.is_valid(proposal) or reply != complete(chat):
        raise InvalidWire("fixture_mismatch")
    return proposal
