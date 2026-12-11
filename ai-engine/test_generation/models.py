"""Pydantic schemas for generated regression tests and sandbox execution results."""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field

from project_intelligence.models import EvidenceSpan


class GeneratedRegressionTest(BaseModel):
    """Generated JUnit + sandboxed contract test reproducing a semantic mismatch."""

    test_id: str
    finding_id: str
    project_id: str | None = None
    language: Literal["java_and_pytest"] = "java_and_pytest"
    junit_filename: str
    junit_code: str
    contract_test_filename: str
    contract_test_code: str
    citations: list[EvidenceSpan] = Field(default_factory=list)


class SandboxExecutionResult(BaseModel):
    """Execution outcome from running a generated test in a disposable Docker sandbox."""

    test_id: str
    finding_id: str
    project_id: str | None = None
    reproduced: bool
    resulting_status: Literal["VERIFIED", "SUSPECTED"]
    exit_code: int
    timed_out: bool = False
    sandbox_image: str
    docker_flags: list[str] = Field(default_factory=list)
    stdout: str = ""
    stderr: str = ""
    duration_ms: int = 0
