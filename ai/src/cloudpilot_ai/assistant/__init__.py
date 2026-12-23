"""Answers questions about one environment from what CloudPilot can see there, and may propose a
change. It has no tools: it says what it wants to look at, and the backend looks with the request
and the rights of the person who asked (ADR-067)."""

from cloudpilot_ai.assistant.contracts import Answer, Change, Look, Note, Proposal, Question, Step
from cloudpilot_ai.assistant.rules import without_a_model
from cloudpilot_ai.assistant.think import MOST_ROUNDS, next_step

__all__ = [
    "MOST_ROUNDS",
    "Answer",
    "Change",
    "Look",
    "Note",
    "Proposal",
    "Question",
    "Step",
    "next_step",
    "without_a_model",
]
