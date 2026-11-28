from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def digest(value) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Document(Model):
    id: str
    source_id: str
    source_name: str
    source_record_id: str
    title: str
    url: str
    body: str = Field(max_length=120_000)
    published_at: str | None = None
    publication_precision: Literal["second", "minute", "day", "unknown"] = "unknown"
    collected_at: str
    category: str
    evidence_kind: Literal["company_disclosure", "official_release", "media_report", "opinion"]
    content_status: Literal["full_text", "feed_text", "metadata_only", "partial_text"]
    symbols: list[str] = Field(default_factory=list)
    subject_names: list[str] = Field(default_factory=list)
    source_version: str | None = None
    grouping_key: str | None = None
    body_processing_version: str | None = None
    limitations: list[str] = Field(default_factory=list)
    metadata: dict = Field(default_factory=dict)

    @field_validator("url")
    @classmethod
    def safe_link(cls, value):
        from urllib.parse import urlsplit
        parsed = urlsplit(value)
        if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
            raise ValueError("invalid_source_link")
        return value

    @field_validator("collected_at")
    @classmethod
    def aware_time(cls, value):
        if datetime.fromisoformat(value.replace("Z", "+00:00")).tzinfo is None:
            raise ValueError("collection_time_requires_timezone")
        return value

    @property
    def version(self):
        # Arrival time does not manufacture a source revision.
        excluded = {"collected_at"}
        if self.body_processing_version is None:
            excluded.add('body_processing_version')
        if not self.metadata:
            excluded.add('metadata')  # Preserve historical input versions.
        return digest(self.model_dump(exclude=excluded))


class Collection(Model):
    source_id: str
    status: Literal["partial", "empty", "failed", "not_configured", "gap"]
    documents: list[Document] = Field(default_factory=list)
    coverage: str
    error: str | None = None
    cursor: str | None = None


class Need(Model):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    question: str = Field(min_length=1, max_length=1000)
    keywords: list[str] = Field(default_factory=list, max_length=20)
    symbols: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("keywords", "symbols")
    @classmethod
    def clean_terms(cls, values):
        return list(dict.fromkeys(v.strip() for v in values if v.strip() and len(v) <= 80))


class Evidence(Model):
    document_id: str
    document_version: str
    quote: str = Field(min_length=4, max_length=800)


class Claim(Model):
    text: str = Field(min_length=1, max_length=2000)
    evidence: list[Evidence] = Field(min_length=1, max_length=6)


class Interpretation(Claim):
    condition: str = Field(min_length=1, max_length=1000)


class Analysis(Model):
    summary: str = Field(min_length=1, max_length=2000)
    reported_facts: list[Claim] = Field(min_length=1, max_length=12)
    interpretations: list[Interpretation] = Field(default_factory=list, max_length=12)
    counterevidence: list[Claim] = Field(default_factory=list, max_length=12)
    unknowns: list[str] = Field(min_length=1, max_length=12)
    research_questions: list[str] = Field(min_length=1, max_length=8)


def verify_analysis(analysis: Analysis, documents: list[dict]) -> None:
    index = {(d["id"], d["version"]): d for d in documents}
    for claim in [*analysis.reported_facts, *analysis.interpretations, *analysis.counterevidence]:
        for evidence in claim.evidence:
            document = index.get((evidence.document_id, evidence.document_version))
            if document is None or document["content_status"] == "metadata_only":
                raise ValueError("unavailable_evidence_reference")
            if evidence.quote not in document["body"]:
                raise ValueError("quote_not_in_source_version")


def restore_layout_quotes(analysis: Analysis, documents: list[dict]) -> int:
    """Restore only whitespace differences to a unique, literal source substring."""
    index = {(d['id'], d['version']): d for d in documents}
    restored = 0
    for claim in [*analysis.reported_facts, *analysis.interpretations, *analysis.counterevidence]:
        for evidence in claim.evidence:
            document = index.get((evidence.document_id, evidence.document_version))
            if not document or evidence.quote in document['body']:
                continue
            body = document['body']
            offsets = [i for i, char in enumerate(body) if not char.isspace()]
            compact = ''.join(body[i] for i in offsets)
            quote = ''.join(evidence.quote.split())
            at = compact.find(quote)
            if not quote or at < 0 or compact.find(quote, at + 1) >= 0:
                continue
            literal = body[offsets[at]:offsets[at + len(quote) - 1] + 1]
            if len(literal) > 800:
                continue
            evidence.quote = literal
            restored += 1
    return restored
