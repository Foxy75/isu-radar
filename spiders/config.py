"""Load and validate per-portal spider configuration from YAML."""

from __future__ import annotations

from pathlib import Path
from typing import Literal
from urllib.parse import quote_plus

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator

DEFAULT_USER_AGENT = "IsuRadarBot/0.1 (+https://github.com/isu-radar)"


class DiscoveryConfig(BaseModel):
    """How article URLs are discovered for a portal."""

    type: Literal["listing", "rss", "sitemap", "search"] = "listing"
    urls: list[str] = Field(default_factory=list)
    url_template: str | None = None
    queries: list[str] = Field(default_factory=list)
    max_pages: int = Field(default=1, ge=1)

    def expanded_urls(self) -> list[str]:
        """Return concrete discovery URLs, expanding search templates."""
        if self.type != "search" or self.urls or not self.url_template:
            return list(self.urls)
        queries = self.queries or [""]
        return [
            self.url_template.format(query=quote_plus(query), page=page)
            for query in queries
            for page in range(1, self.max_pages + 1)
        ]


class JsonLdConfig(BaseModel):
    """JSON-LD fields used instead of or as fallback for CSS selectors."""

    body: str | None = None
    published_at: str | None = None
    author: str | None = None


class DateConfig(BaseModel):
    """Rules for turning a portal date string into a UTC ISO timestamp."""

    format: str | None = None
    regex: str | None = None
    timezone: str = "Asia/Jakarta"

    @model_validator(mode="after")
    def _format_required_for_text_dates(self) -> DateConfig:
        if self.regex is not None and self.format is None:
            raise ValueError("date.format is required when date.regex is set")
        return self


class SelectorConfig(BaseModel):
    """CSS selectors for article detail pages."""

    title: str
    body: str | None = None
    canonical_url: str | None = None
    published_at: str | None = None
    author: str | None = None


class PortalConfig(BaseModel):
    """Complete configuration for one news portal."""

    name: str = Field(pattern=r"^[a-z0-9_]+$")
    source_name: str
    base_url: str
    start_urls: list[str] = Field(default_factory=list)
    discovery: DiscoveryConfig = Field(default_factory=DiscoveryConfig)
    discoveries: list[DiscoveryConfig] = Field(default_factory=list)
    allowed_domains: list[str] = Field(min_length=1)
    link_selector: str | None = None
    link_allow: str | None = None
    body_ignore: list[str] = Field(default_factory=list)
    max_articles: int = Field(default=20, ge=1)
    max_links_per_page: int | None = Field(default=None, ge=1)
    download_delay: float = Field(default=1.0, ge=0)
    concurrent_requests_per_domain: int = Field(default=1, ge=1)
    adaptive: bool = True
    fetch_articles: bool = True
    user_agent: str = DEFAULT_USER_AGENT
    max_retries: int = Field(default=2, ge=0)
    language: str = "id"
    is_active: bool = True
    config_path: str | None = None
    selectors: SelectorConfig
    date: DateConfig = Field(default_factory=DateConfig)
    json_ld: JsonLdConfig | None = None

    @field_validator("allowed_domains")
    @classmethod
    def _normalize_domains(cls, domains: list[str]) -> list[str]:
        return [domain.lower().lstrip(".") for domain in domains]

    def discovery_entries(self) -> list[DiscoveryConfig]:
        """Return the primary discovery plus any extra discoveries."""
        return [self.discovery, *self.discoveries]

    def iter_discovery_urls(self) -> list[tuple[str, DiscoveryConfig]]:
        """Return every concrete discovery URL paired with its config."""
        return [
            (url, discovery)
            for discovery in self.discovery_entries()
            for url in discovery.expanded_urls()
        ]

    @model_validator(mode="after")
    def _validate_portal_fields(self) -> PortalConfig:
        if (
            not self.discovery.urls
            and not self.discovery.url_template
            and self.start_urls
        ):
            self.discovery.urls = list(self.start_urls)

        expanded = [url for url, _ in self.iter_discovery_urls()]
        if expanded:
            self.start_urls = expanded
        elif not self.start_urls:
            raise ValueError("start_urls or discovery.urls is required")

        for discovery in self.discovery_entries():
            if discovery.type == "search" and not (
                discovery.url_template or discovery.urls
            ):
                raise ValueError(
                    "search discovery requires url_template or urls"
                )
            if discovery.type in {"listing", "search"} and not self.link_selector:
                raise ValueError(
                    "link_selector is required for listing/search discovery"
                )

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
        raise TypeError(f"portal config must be a mapping: {path}")
    data.setdefault("config_path", path.as_posix())
    return PortalConfig.model_validate(data)


def load_all_configs(
    config_dir: Path | None = None, *, active_only: bool = False
) -> list[PortalConfig]:
    """Load every YAML portal config in ``config_dir`` sorted by filename."""
    directory = config_dir or (Path(__file__).parent / "configs")
    configs = [load_config(path) for path in sorted(directory.glob("*.yaml"))]
    if active_only:
        return [config for config in configs if config.is_active]
    return configs
