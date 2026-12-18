"""
The golden dataset (R-OPS-3): for each competitor, the sources collected once and
saved, so that every run writes its report from the same material. The files in
evals/golden_dataset/snapshots are the master copy; LangSmith gets a copy.
"""

import hashlib
import json
import uuid
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, Field, ValidationError

SNAPSHOTS = (
    Path(__file__).resolve().parents[2] / "evals" / "golden_dataset" / "snapshots"
)


class KnownFact(BaseModel):
    """Something a good report should say. Not scored yet."""

    fact: str
    source_url: str
    verified: bool = False  # set by a person who checked it against the source


class SavedSource(BaseModel):
    url: str
    source_type: str
    content: str = Field(min_length=1)
    credibility_score: float
    is_post: bool = False


class Snapshot(BaseModel):
    slug: str = Field(pattern=r"^[a-z0-9-]+$")  # also the file name
    competitor_name: str = Field(min_length=1)
    competitor_url: str
    captured_at: datetime
    sources: list[SavedSource] = Field(min_length=1)
    known_facts: list[KnownFact] = []

    def inputs(self) -> dict:
        """What a run is given: the facts to check against are not part of it."""
        return self.model_dump(mode="json", exclude={"captured_at", "known_facts"})


def load_snapshots(folder: Path = SNAPSHOTS) -> list[Snapshot]:
    snapshots = []
    for path in sorted(folder.glob("*.json")):
        try:
            snapshots.append(Snapshot.model_validate_json(path.read_text()))
        except ValidationError as exc:
            raise ValueError(f"{path.name} is not a valid snapshot: {exc}") from exc
    return snapshots


def dataset_name(snapshots: list[Snapshot]) -> str:
    """
    Changes whenever the material does, so experiments in one dataset always
    compare like with like.
    """
    material = json.dumps([item.inputs() for item in snapshots], sort_keys=True)
    return f"arcip-golden-{hashlib.sha256(material.encode()).hexdigest()[:8]}"


def example_id(dataset: str, slug: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"{dataset}/{slug}")


def sync_dataset(client, snapshots: list[Snapshot]) -> str:
    """
    Makes sure LangSmith holds the dataset, adding only the examples it lacks,
    and returns its name. `client` is a `langsmith.Client`.
    """
    name = dataset_name(snapshots)
    if not client.has_dataset(dataset_name=name):
        client.create_dataset(name, description="ARCIP golden source snapshots")
    saved = {example.id for example in client.list_examples(dataset_name=name)}
    missing = [
        {"id": example_id(name, item.slug), "inputs": item.inputs()}
        for item in snapshots
        if example_id(name, item.slug) not in saved
    ]
    if missing:
        client.create_examples(dataset_name=name, examples=missing)
    return name
