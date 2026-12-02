"""Load and validate per-portal spider configuration from YAML."""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator


class JsonLdConfig(BaseModel):
    """JSON-LD fields used instead of CSS selectors."""

    body: str | None = None
    published_at: str | None = None


class DateConfig(BaseModel):
    """Rules for turning a portal date string into an ISO timestamp."""

    format: str | None = None
    regex: str | None = None
    timezone: str = "Asia/Jakarta"

    @model_validator(mode="after")
    def _format_required_for_text_dates(self) -> "DateConfig":
        if self.regex is not None and self.format is None:
            raise ValueError("date.format is required when date.regex is set")
        return self


class SelectorConfig(BaseModel):
    """CSS selectors for article detail pages."""

    title: str
    body: str | None = None
    canonical_url: str | None = None
    published_at: str | None = None


class PortalConfig(BaseModel):
    """Complete configuration for one news portal."""

    name: str = Field(pattern=r"^[a-z0-9_]+$")
    source_name: str
    base_url: str
    start_urls: list[str] = Field(min_length=1)
    allowed_domains: list[str] = Field(min_length=1)
    link_selector: str
    link_allow: str | None = None
    body_ignore: list[str] = Field(default_factory=list)
    max_articles: int = Field(default=20, ge=1)
    download_delay: float = Field(default=1.0, ge=0)
    concurrent_requests_per_domain: int = Field(default=1, ge=1)
    selectors: SelectorConfig
    date: DateConfig = Field(default_factory=DateConfig)
    json_ld: JsonLdConfig | None = None

    @field_validator("allowed_domains")
    @classmethod
    def _normalize_domains(cls, domains: list[str]) -> list[str]:
        return [domain.lower().lstrip(".") for domain in domains]

    @model_validator(mode="after")
    def _body_source_required(self) -> "PortalConfig":
        has_selector = self.selectors.body is not None
        has_json_ld = self.json_ld is not None and self.json_ld.body is not None
        if not (has_selector or has_json_ld):
            raise ValueError("selectors.body or json_ld.body is required")
        return self


def load_config(path: Path) -> PortalConfig:
    """Read a portal YAML file and return a validated configuration."""
    with path.open(encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    if not isinstance(data, dict):
        raise ValueError(f"portal config must be a mapping: {path}")
    return PortalConfig.model_validate(data)
