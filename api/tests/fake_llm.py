"""A chat model that returns prepared answers and remembers what it was sent. No API calls."""

from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult

USAGE = {"input_tokens": 1000, "output_tokens": 400, "total_tokens": 1400}


class FakeChat(BaseChatModel):
    """Each answer is a dict (arguments of a structured answer), an AIMessage or an exception."""

    answers: list[Any]
    received: list[list[BaseMessage]] = []
    model_name: str = "openai/gpt-oss-20b"
    tool_name: str = ""

    @property
    def _llm_type(self) -> str:
        return "fake"

    def bind_tools(self, tools: Any, **kwargs: Any) -> "FakeChat":
        self.tool_name = getattr(tools[0], "__name__", "")
        return self

    def _generate(self, messages: list[BaseMessage], *args: Any, **kwargs: Any) -> ChatResult:
        self.received.append(messages)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, dict):
            call = {"name": self.tool_name, "args": answer, "id": f"call-{len(self.received)}"}
            answer = AIMessage("", tool_calls=[call], usage_metadata=USAGE)
        return ChatResult(generations=[ChatGeneration(message=answer)])

    @property
    def sent_text(self) -> str:
        """Everything the model was sent, as one text."""
        return "\n".join(str(message.content) for batch in self.received for message in batch)


def tool_answer(name: str, **args: Any) -> AIMessage:
    """A model answer that calls one tool."""
    call = {"name": name, "args": args, "id": f"call-{name}-{len(str(args))}"}
    return AIMessage("", tool_calls=[call], usage_metadata=USAGE)


# The Exception Analyst with nothing to say: the exceptions are kept without explanation.
NO_EXPLANATION = tool_answer("ExceptionAnalysis", items=[])
