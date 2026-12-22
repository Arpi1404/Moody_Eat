"""Environment-driven settings for the Places API."""

import re
from functools import lru_cache

from pydantic import Field, field_validator
from pydantic.alias_generators import to_snake
from pydantic.fields import AliasChoices
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    google_places_api_key: str = Field(default="", validation_alias="GOOGLE_PLACES_API_KEY")

    # The text model that writes quest intros and place blurbs: any provider
    # with a chat-completions endpoint. All three are needed; with one missing,
    # nothing is sent and fallback text is used.
    text_model_url: str = Field(default="", validation_alias="TEXT_MODEL_URL")
    text_model_name: str = Field(default="", validation_alias="TEXT_MODEL_NAME")
    text_model_api_key: str = Field(
        default="", validation_alias="TEXT_MODEL_API_KEY", repr=False
    )

    # A trial (HANDOFF item 35): the same text model is asked two things while
    # a plan is built. Both are off unless set, and a slow or unusable answer
    # leaves the plan as the rules made it.
    # What the area is known for, by name; each name is confirmed on Google.
    plan_ai_known_for: bool = Field(default=False, validation_alias="PLAN_AI_KNOWN_FOR")
    # A read of the finished plan: keep, swap or drop each stop.
    plan_ai_review: bool = Field(default=False, validation_alias="PLAN_AI_REVIEW")
    # The most either question may add to the wait for a plan, in seconds.
    plan_ai_timeout_seconds: float = Field(
        default=4.0, ge=1.0, le=15.0, validation_alias="PLAN_AI_TIMEOUT_SECONDS"
    )
    # Two plain rules the trial's review showed were worth having, with no
    # model in them (HANDOFF item 35): no film that would end after 23:00, and
    # no stop more than 2 km from the one before it while a nearer place will
    # do. Off unless set, so the plans stay as they were until it is.
    plan_near_and_early: bool = Field(default=False, validation_alias="PLAN_NEAR_AND_EARLY")

    # Places API (New) carries priceLevel + priceRange (INR) which the legacy
    # Nearby Search almost never returns for Indian places. Set to false to
    # fall back to the legacy endpoint without a deploy (e.g. if the key does
    # not have "Places API (New)" enabled in the Google Cloud console).
    use_new_places_api: bool = Field(default=True, validation_alias="PLACES_USE_NEW_API")

    default_radius_meters: int = Field(default=3000, ge=100, validation_alias="DEFAULT_RADIUS_METERS")
    max_radius_meters: int = Field(default=10000, ge=100, validation_alias="MAX_RADIUS_METERS")
    max_limit: int = Field(default=20, ge=1, le=20, validation_alias="MAX_LIMIT")

    request_timeout_seconds: float = Field(default=6.0, ge=1.0, validation_alias="PLACES_REQUEST_TIMEOUT_SECONDS")
    provider_max_retries: int = Field(default=1, ge=0, le=5, validation_alias="PLACES_PROVIDER_MAX_RETRIES")
    max_nearby_pages: int = Field(default=1, ge=1, le=3, validation_alias="PLACES_MAX_NEARBY_PAGES")
    category_concurrency: int = Field(default=3, ge=1, le=8, validation_alias="PLACES_CATEGORY_CONCURRENCY")

    cache_ttl_seconds: int = Field(default=600, ge=60, validation_alias="PLACES_CACHE_TTL_SECONDS")
    rate_limit_per_minute: int = Field(default=60, ge=0, validation_alias="PLACES_RATE_LIMIT_PER_MINUTE")
    rate_limit_enabled: bool = Field(default=True, validation_alias="PLACES_RATE_LIMIT_ENABLED")

    # Location suggestions (the dropdown under the "Where?" field) lean towards
    # wherever the user is — the frontend sends a rough position with each
    # request. Set a country code here (e.g. "in") to also keep suggestions
    # inside one country; empty means anywhere.
    suggest_region_code: str = Field(default="", validation_alias="SUGGEST_REGION_CODE")
    # Typing fires a request every few keystrokes, so suggestions get their
    # own, larger allowance and cannot use up the one for searches.
    suggest_rate_limit_per_minute: int = Field(
        default=120, ge=0, validation_alias="SUGGEST_RATE_LIMIT_PER_MINUTE"
    )

    # SHA-256 of the key in the private feedback inbox link (/inbox), as 64 hex
    # characters. Make one with `python -m scripts.feedback_key`. Anything else,
    # including nothing, means the inbox is locked for everyone.
    feedback_inbox_key_hash: str = Field(
        default="", validation_alias="FEEDBACK_INBOX_KEY_HASH", repr=False
    )

    @field_validator("feedback_inbox_key_hash", mode="before")
    @classmethod
    def _inbox_hash_or_unset(cls, value: object) -> str:
        text = str(value or "").strip().lower()
        return text if re.fullmatch(r"[0-9a-f]{64}", text) else ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
