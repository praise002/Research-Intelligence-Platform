"""Shapes that model output is validated against."""

from typing import Literal

from pydantic import BaseModel, Field

from src.alerts.enums import SignalType


class QueryGeneratorOutput(BaseModel):
    web: list[str] = Field(min_length=1)  # general web search
    news: list[str] = Field(min_length=1)  # news and press
    social: list[str] = Field(min_length=1)  # reviews and community discussion


class RelevanceOutput(BaseModel):
    unrelated: list[int]  # numbers of the sources about something else


class FactualityOutput(BaseModel):
    verdict: Literal["clean", "contradicts_source", "fabricated"]
    # Used once to correct a report and never stored (R-PIP-11).
    correction_hint: str | None = None


class EvaluationOutput(BaseModel):
    coverage: int = Field(ge=1, le=5)
    accuracy: int = Field(ge=1, le=5)
    actionability: int = Field(ge=1, le=5)
    structure: int = Field(ge=1, le=5)
    feedback: str

    @property
    def overall(self) -> float:
        """The average of the four dimensions, computed here rather than asked."""
        scores = (self.coverage, self.accuracy, self.actionability, self.structure)
        return sum(scores) / len(scores)


class DetectedChange(BaseModel):
    type: SignalType
    summary: str
    source: int  # the number of the source that shows it


class ChangesOutput(BaseModel):
    changes: list[DetectedChange]  # the important ones only; often none
