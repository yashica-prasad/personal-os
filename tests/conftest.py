from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from personal_os.db import init_db
from personal_os.llm.base import ChatMessage, ChatResponse
from personal_os.repository import Repository


@pytest.fixture
def session():
    engine = create_engine("sqlite://", poolclass=StaticPool,
                           connect_args={"check_same_thread": False})
    init_db(engine)
    with Session(engine) as s:
        yield s


@pytest.fixture
def repo(session):
    return Repository(session)


class FakeLLMProvider:
    """Scripted provider: returns queued responses and records every call."""

    def __init__(self, responses: list):
        self.responses = list(responses)
        self.chat_calls: list[list[ChatMessage]] = []

    def chat(self, messages, tools=None) -> ChatResponse:
        self.chat_calls.append(list(messages))
        if not self.responses:
            raise AssertionError("FakeLLMProvider ran out of scripted responses")
        return self.responses.pop(0)

    def structured(self, messages, schema):
        return self.responses.pop(0)


@pytest.fixture
def fake_provider_cls():
    return FakeLLMProvider
