"""Request and response models. They describe the API in /docs and check
request shapes; the decision rules themselves stay in reviewer.record_decision."""
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field


class ErrorDetail(BaseModel):
    code: str
    message: str
    problems: list[str] = []


class ErrorResponse(BaseModel):
    error: ErrorDetail


class Meta(BaseModel):
    name: str
    version: str
    decisions: list[str]
    finding_statuses: list[str]
    reviewer_identity: str
    notice: str


class Health(BaseModel):
    status: str
    database: str
    database_exists: bool


class Run(BaseModel):
    id: int
    review_date: str
    staff_file: str
    grants_file: str
    grants_reviewed: int
    imported_at_utc: str
    findings: int
    undecided: int
    decided: int


class RunDetail(Run):
    findings_by_reason: dict[str, int]
    findings_by_latest_decision: dict[str, int]


class Summary(BaseModel):
    runs: int
    grants_reviewed: int
    findings: int
    undecided: int
    decided: int
    decisions_recorded: int
    findings_by_reason: dict[str, int] = Field(
        description='A finding can have several reasons, so these can sum to more than `findings`.')
    findings_by_latest_decision: dict[str, int]
    latest_run: Optional[Run]


class Finding(BaseModel):
    id: int
    run_id: int
    record: int = Field(description='CSV record number in the grants file (header is record 1).')
    account: str
    access: str
    reasons: list[str]
    latest_decision: Optional[str]
    decision_count: int


class FindingPage(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[Finding]


class Decision(BaseModel):
    sequence: int = Field(description='Position in the history, oldest first.')
    decision: str
    reviewer_self_reported: str
    reviewer_verified: bool = Field(False, description='Always false: there is no login.')
    rationale: str
    decided_at_utc: str


class Evidence(BaseModel):
    grant: dict[str, Any] = Field(description='Original grant row as imported, untrimmed.')
    owner: Optional[dict[str, Any]] = Field(
        description='Original staff row as imported, or null for an unknown owner.')


class FindingDetail(BaseModel):
    id: int
    run_id: int
    record: int
    account: str
    access: str
    review_date: str
    staff_file: str
    grants_file: str
    imported_at_utc: str
    reasons: list[str]
    evidence: Evidence
    latest_decision: Optional[str]
    decisions: list[Decision]


class DecisionHistory(BaseModel):
    finding_id: int
    account: str
    decisions: list[Decision]


class DecisionIn(BaseModel):
    """Checked by the same function the CLI uses (reviewer.record_decision)."""
    model_config = ConfigDict(extra='forbid')
    account: str = Field(max_length=64, description="Must match the finding's grant account ID.")
    decision: str = Field(max_length=64, description='Recommend revocation | Accept exception | Escalate')
    reviewer: str = Field(max_length=100, description='Self-reported name. Not verified.')
    rationale: str = Field(max_length=2000)


class DecisionRecorded(BaseModel):
    finding_id: int
    account: str
    decision: Decision
    history_length: int
    notice: str


class Dataset(BaseModel):
    name: str
    description: str
    staff_file: str
    grants_file: str


class DatasetImportIn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    as_of: Optional[str] = Field(None, description="Review date as YYYY-MM-DD. Default: today's local date.")


class ImportResult(BaseModel):
    run: RunDetail
    message: str
