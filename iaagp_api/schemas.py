"""Request and response models. They describe the API in /docs and check
request shapes; the decision rules themselves stay in reviewer.record_decision."""
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from review import REASONS
from reviewer import DECISIONS

# Literal types become enums in /openapi.json and unions in generated TypeScript.
ReasonCode = Literal[tuple(REASONS)]
DecisionValue = Literal[DECISIONS]
FindingStatus = Literal['undecided', 'decided']
ErrorCode = Literal[
    'invalid_request', 'invalid_input', 'invalid_csv', 'invalid_encoding', 'invalid_as_of',
    'invalid_decision', 'account_mismatch', 'file_too_large', 'run_not_found',
    'finding_not_found', 'dataset_not_found', 'not_found', 'http_error',
    'database_read_only', 'database_error', 'internal_error',
]
REASON_CODE_HELP = 'Stable reason code: ' + '; '.join(f'`{c}` = {d}' for c, d in REASONS.items()) + '.'


class ErrorDetail(BaseModel):
    code: ErrorCode = Field(description='Stable error code for programs. The message is for people.')
    message: str
    problems: list[str] = Field([], description='One entry per input problem, or empty.')


class Reason(BaseModel):
    code: ReasonCode = Field(description=REASON_CODE_HELP)
    description: str = Field(description='Human-readable text, as shown by the CLI and stored.')


class ReasonCounts(BaseModel):
    """Findings per reason code. Every code is always present."""
    unknown_owner: int
    owner_not_active: int
    admin_outside_it: int
    expired_grant: int


class ErrorResponse(BaseModel):
    error: ErrorDetail


class Meta(BaseModel):
    name: str
    version: str
    decisions: list[DecisionValue]
    finding_statuses: list[FindingStatus]
    finding_reasons: list[Reason]
    max_page_size: int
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
    findings_by_reason: dict[str, int] = Field(description='Keyed by description. Prefer findings_by_reason_code.')
    findings_by_reason_code: ReasonCounts
    findings_by_latest_decision: dict[str, int]


class Summary(BaseModel):
    runs: int
    grants_reviewed: int
    findings: int
    undecided: int
    decided: int
    decisions_recorded: int
    findings_by_reason: dict[str, int] = Field(
        description='Keyed by description. A finding can have several reasons, so these can '
                    'sum to more than `findings`. Prefer findings_by_reason_code.')
    findings_by_reason_code: ReasonCounts
    findings_by_latest_decision: dict[str, int]
    latest_run: Optional[Run]


class Finding(BaseModel):
    id: int
    run_id: int
    record: int = Field(description='CSV record number in the grants file (header is record 1).')
    account: str
    access: str
    reasons: list[str] = Field(description='Human-readable descriptions, as stored.')
    reason_codes: list[Optional[ReasonCode]] = Field(
        description='Stable codes in the same order as `reasons` (null only for a description '
                    'this version does not recognise). ' + REASON_CODE_HELP)
    latest_decision: Optional[DecisionValue]
    decision_count: int


class FindingPage(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[Finding]


class Decision(BaseModel):
    sequence: int = Field(description='Position in the history, oldest first.')
    decision: DecisionValue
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
    reason_codes: list[Optional[ReasonCode]]
    evidence: Evidence
    latest_decision: Optional[DecisionValue]
    decisions: list[Decision]


class DecisionHistory(BaseModel):
    finding_id: int
    account: str
    decisions: list[Decision]


class DecisionIn(BaseModel):
    """Checked by the same function the CLI uses (reviewer.record_decision)."""
    model_config = ConfigDict(extra='forbid')
    # No length limit of its own: record_decision accepts only an exact match
    # with the stored grant ID, so any cap here could only make findings with
    # long (but importable) IDs impossible to review.
    account: str = Field(description=(
        "Must equal the finding's grant account ID after trimming (case-sensitive). "
        'No separate length limit: any ID that could be imported can be confirmed. '
        'The ID is never truncated or changed.'))
    decision: str = Field(max_length=64, description=(
        'One of: ' + ', '.join(DECISIONS) + '. Matched case-insensitively and stored in this form.'))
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
