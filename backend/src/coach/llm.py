"""The only place that talks to language models. LangChain handles the different providers."""

import asyncio
import logging
from collections.abc import Awaitable
from enum import StrEnum
from typing import Any

from langchain.chat_models import BaseChatModel, init_chat_model
from langchain.messages import AIMessage, AnyMessage
from pydantic import BaseModel

from coach.config import Settings

logger = logging.getLogger(__name__)


class AgentRole(StrEnum):
    LEARNING = "learning"
    RETRIEVAL = "retrieval"
    GENERATION = "generation"
    EVALUATION = "evaluation"


class ModelError(Exception):
    """The model gave no usable reply."""


class Models:
    """Gives each agent its model."""

    def __init__(self, settings: Settings):
        self._settings = settings
        self._open: dict[str, BaseChatModel] = {}

    async def chat(
        self, role: AgentRole, messages: list[AnyMessage], tools: list[dict[str, Any]]
    ) -> AIMessage:
        """Get a reply, which can ask for tools to be used."""
        return await self._reply(self._get(role).bind_tools(tools).ainvoke(messages))

    async def write[T: BaseModel](
        self, role: AgentRole, output_type: type[T], messages: list[AnyMessage]
    ) -> tuple[T, AIMessage]:
        """Get a reply as an `output_type`, along with the raw message."""
        model = self._get(role).with_structured_output(
            output_type, method="json_schema", include_raw=True
        )
        reply = await self._reply(model.ainvoke(messages))
        if reply["parsed"] is None:
            raise ModelError(f"The reply had the wrong format: {reply['parsing_error']}")
        return reply["parsed"], reply["raw"]

    def _get(self, role: AgentRole) -> BaseChatModel:
        name = self._settings.agent_models.get(role, self._settings.model)
        if name not in self._open:
            try:
                self._open[name] = init_chat_model(name, max_retries=2)
            except Exception as error:  # such as a missing key or an unknown provider
                raise ModelError(f"Can't use {name}: {error}") from error
        return self._open[name]

    async def _reply(self, request: Awaitable[Any]) -> Any:
        seconds = self._settings.model_timeout
        try:
            return await asyncio.wait_for(request, seconds)
        except TimeoutError as error:
            logger.warning("A model didn't answer in time")
            raise ModelError(f"The model didn't answer within {seconds:.0f} seconds.") from error
        except Exception as error:  # every provider has its own error types
            logger.warning("A model request failed: %s", error)
            raise ModelError(str(error)) from error
