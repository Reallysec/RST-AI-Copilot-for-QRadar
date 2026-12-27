# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Pydantic request/response models for the gateway API.

These live in a dedicated module — deliberately kept as plaintext Python —
so that `main.py` can be Cython-compiled (see `_cython_build.py`) without
compiling Pydantic model classes. They carry no license-enforcement logic.
"""

from typing import Literal

from pydantic import BaseModel, Field

# Shared, realistic bounds so out-of-range input is rejected at the API edge
# (HTTP 422) instead of leaking into Ariel searches / loops as a 500.
_MAX_WINDOW_MINUTES = 7 * 24 * 60  # 7 days
_MAX_QUESTION_LEN = 8000
_MAX_AQL_LEN = 20_000
_MAX_ID_LEN = 256

# 用户级「深度思考」开关：on → 让模型充分推理（等 1–2 分钟），off → 不推理，
# 不传 → 各步自己的默认档。provider 上的 reasoning 覆盖仍优先（llm_reasoning.resolve）。
Reasoning = Literal["on", "off"] | None


class TimeWindowMixin(BaseModel):
    """界面时间筛选器（ISO 或 epoch）。两个都空 = 不加窗口。"""
    since: str | None = Field(default=None, max_length=64)
    until: str | None = Field(default=None, max_length=64)


class GenerateRequest(TimeWindowMixin):
    question: str = Field(..., max_length=_MAX_QUESTION_LEN)
    # Ariel 数据库：events | flows。空 = events。
    source: str = Field(default="events", max_length=16)
    conversation_id: str | None = Field(default=None, max_length=_MAX_ID_LEN)
    reasoning: Reasoning = None


class AppliedTimeWindow(BaseModel):
    since: str | None = None
    until: str | None = None
    mode: str | None = None
    question_text: str | None = None
    unsupported: bool = False


class GenerateResponse(BaseModel):
    aql: str | None
    explanation: str
    confidence: str
    confidence_reason: str | None = None
    prompt_version: str
    conversation_id: str | None = None
    source: str = "events"
    time_window: AppliedTimeWindow | None = None


class ExecuteRequest(TimeWindowMixin):
    aql: str = Field(..., max_length=_MAX_AQL_LEN)
    rows: int = Field(default=50, ge=1, le=1000)
    question: str | None = Field(default=None, max_length=_MAX_QUESTION_LEN)
    # 问题里明确说了时间 → 模型写的时间子句优先（见 aql.apply_window）。
    question_has_time: bool = False


class ConsoleLinkRequest(BaseModel):
    aql: str = Field(..., max_length=_MAX_AQL_LEN)


class ExplainLogRequest(BaseModel):
    source: str | None = Field(default=None, max_length=16)
    doc: dict


class ExplainResultRequest(BaseModel):
    source: str | None = Field(default=None, max_length=16)
    question: str = Field(default="", max_length=2000)
    aql: str = Field(..., max_length=_MAX_AQL_LEN)
    rows: list[dict] = Field(default_factory=list, max_length=50)
    total: int | None = None


class SuggestAnglesRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=500)
    existing: list[str] = Field(default_factory=list, max_length=20)
    lang: str = Field(default="zh", max_length=5)


class InvestigateRequest(BaseModel):
    offense_id: int | None = None
    offense: dict | None = None
    window_minutes: int = Field(default=30, ge=1, le=_MAX_WINDOW_MINUTES)
    reasoning: Reasoning = None


class FeedbackRequest(BaseModel):
    question: str = Field(..., max_length=_MAX_QUESTION_LEN)
    source: str = Field(default="events", max_length=16)
    aql: str | None = Field(default=None, max_length=_MAX_AQL_LEN)
    correct: bool
    comment: str | None = Field(default=None, max_length=_MAX_QUESTION_LEN)
    suggested_aql: str | None = Field(default=None, max_length=_MAX_AQL_LEN)
    prompt_version: str | None = Field(default=None, max_length=_MAX_ID_LEN)
    aql_was_edited: bool | None = None


class ActivateRequest(BaseModel):
    license_key: str = Field(..., max_length=8192)
    # Version of LICENSE-COMMERCIAL.md the administrator was shown and agreed to.
    accepted_terms: str | None = Field(default=None, max_length=16)


class DetectionRuleRequest(BaseModel):
    question: str = Field(..., max_length=_MAX_QUESTION_LEN)
    rule_type_hint: str | None = Field(default=None, max_length=_MAX_ID_LEN)
    reasoning: Reasoning = None


class TriageBatchRequest(BaseModel):
    # 给了 offenses 就研判这些；不给就按 window_minutes 从 QRadar 拉 OPEN 的。
    offenses: list[dict] | None = Field(default=None, max_length=5000)
    window_minutes: int = Field(default=24 * 60, ge=1, le=_MAX_WINDOW_MINUTES)
    max_offenses: int = Field(default=100, ge=1, le=1000)
    max_clusters_to_llm: int = Field(default=30, ge=1, le=100)
    reasoning: Reasoning = None


class IncidentReportRequest(BaseModel):
    offense_id: int | None = None
    offense: dict | None = None
    investigation: dict | None = None
    window_minutes: int = Field(default=30, ge=1, le=_MAX_WINDOW_MINUTES)
    include_evidence: bool = True
    evidence_limit: int = Field(default=10, ge=1, le=1000)


class OffenseActionRequest(BaseModel):
    note: str | None = Field(default=None, max_length=2000)
    closing_reason_id: int | None = None
    assigned_to: str | None = Field(default=None, max_length=128)
    follow_up: bool | None = None


# scrypt 的耗时随密码长度增长；登录前就能调，所以给个上限。
_MAX_USERNAME_LEN = 256
_MAX_PASSWORD_LEN = 1024


class LoginRequest(BaseModel):
    username: str = Field(..., max_length=_MAX_USERNAME_LEN)
    password: str = Field(..., max_length=_MAX_PASSWORD_LEN)


class UserCreateRequest(BaseModel):
    username: str = Field(..., max_length=_MAX_USERNAME_LEN)
    password: str = Field(..., max_length=_MAX_PASSWORD_LEN)
    role: str


class UserUpdateRequest(BaseModel):
    password: str | None = Field(default=None, max_length=_MAX_PASSWORD_LEN)
    role: str | None = None
    disabled: bool | None = None


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(..., max_length=_MAX_PASSWORD_LEN)
    new_password: str = Field(..., max_length=_MAX_PASSWORD_LEN)


class LLMProvidersSaveRequest(BaseModel):
    providers: list[dict]


class ReportRequest(BaseModel):
    period: str = "daily"  # daily | weekly | monthly
    start: str | None = None
    end: str | None = None
