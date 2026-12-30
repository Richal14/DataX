"""Validated request bodies."""
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


Contamination = Literal["auto"] | Annotated[float, Field(gt=0, le=0.5)]


class Preferences(Request):
    weights: dict[str, float]
    iqr_k: float = Field(gt=0, le=10)
    contamination: Contamination
    n_estimators: int = Field(ge=10, le=1000)
    random_state: int = Field(ge=0, le=2**31 - 1)


class UpdateSession(Request):
    preferences: Preferences


class UpdateDataset(Request):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)


class ValidityRule(Request):
    min: float | None = None
    max: float | None = None
    pattern: str | None = Field(default=None, max_length=300)
    allowed: list[str] | None = Field(default=None, max_length=500)
    unique: bool = False


class RunQuality(Request):
    weights: dict[str, float] | None = None
    rules: dict[str, ValidityRule] | None = None


class RunAnomalies(Request):
    k: float = Field(default=1.5, gt=0, le=10)
    iqr_columns: list[str] | None = None
    forest_columns: list[str] | None = None
    contamination: Contamination = 0.05
    n_estimators: int = Field(default=200, ge=10, le=1000)
    random_state: int = Field(default=42, ge=0, le=2**31 - 1)


class RunDrift(Request):
    """Either two datasets, or one dataset split at a cutoff of a time column."""

    current_dataset_id: int
    reference_dataset_id: int | None = None
    time_column: str | None = None
    cutoff: str | None = Field(default=None, max_length=40)
    columns: list[str] | None = None


class ProposeRepair(Request):
    action: str = Field(max_length=40)
    params: dict[str, Any] = Field(default_factory=dict)


class Decision(Request):
    note: str = Field(default="", max_length=1000)


class TrainModel(Request):
    dataset_id: int
    name: str = Field(min_length=1, max_length=200)
    target: str
    failure_value: str
    features: list[str] = Field(min_length=1, max_length=200)
    time_column: str | None = None
    test_fraction: float = Field(default=0.25, ge=0.1, le=0.5)
    n_estimators: int = Field(default=300, ge=10, le=1000)
    max_depth: int | None = Field(default=None, ge=1, le=100)
    min_samples_leaf: int = Field(default=2, ge=1, le=100)
    balance_classes: bool = True
    threshold: float = Field(default=0.5, gt=0, lt=1)
    random_state: int = Field(default=42, ge=0, le=2**31 - 1)


class ScoreDataset(Request):
    dataset_id: int
    group_column: str | None = None


class ScoreSingle(Request):
    values: dict[str, str | float | bool | None]


NODE_KINDS = Literal["source", "ingestion", "preprocessing", "validation", "transformation", "training", "output"]


class GraphNode(Request):
    id: str = Field(min_length=1, max_length=64)
    kind: NODE_KINDS
    label: str = Field(min_length=1, max_length=120)
    x: float
    y: float
    dataset_id: int | None = None
    pipeline: str | None = Field(default=None, max_length=200)  # value in the history's pipeline column


class GraphEdge(Request):
    source: str
    target: str


class HistoryBinding(Request):
    dataset_id: int
    pipeline_column: str
    status_column: str
    failure_value: str
    time_column: str | None = None
    model_id: int | None = None


class SaveGraph(Request):
    name: str = Field(min_length=1, max_length=200)
    nodes: list[GraphNode] = Field(max_length=200)
    edges: list[GraphEdge] = Field(max_length=1000)
    history: HistoryBinding | None = None
