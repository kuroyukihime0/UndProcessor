from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field


class PathMappingItem(BaseModel):
    source_prefix: str = Field(default="", alias="from")
    target_prefix: str = Field(default="", alias="to")

    model_config = {"populate_by_name": True}


class SettingsModel(BaseModel):
    openai_base_url: str = Field(default="https://api.openai.com/v1")
    openai_api_key: str = Field(default="")
    openai_model: str = Field(default="gpt-4o-mini")
    openai_temperature: float = Field(default=0.1, ge=0.0, le=2.0)
    openai_timeout: int = Field(default=60, ge=5, le=300)
    max_concurrency: int = Field(default=3, ge=1, le=10)
    global_prompt: str = Field(default="")
    allow_ai_audio_inference: bool = Field(default=True)
    preserve_existing_track_name: bool = Field(default=True)
    subtitle_sample_lines: int = Field(default=24, ge=5, le=80)
    skip_hardlinks_default: bool = Field(default=True)
    emby_db_path: str = Field(default="/emby-data/library.db")
    emby_path_mappings: List[Dict[str, str]] = Field(default_factory=list)
    emby_exclude_external_subtitles: bool = Field(default=True)
    emby_include_explicit_und: bool = Field(default=True)


class SettingsUpdate(BaseModel):
    openai_base_url: Optional[str] = None
    openai_api_key: Optional[str] = None
    openai_model: Optional[str] = None
    openai_temperature: Optional[float] = Field(default=None, ge=0.0, le=2.0)
    openai_timeout: Optional[int] = Field(default=None, ge=5, le=300)
    max_concurrency: Optional[int] = Field(default=None, ge=1, le=10)
    global_prompt: Optional[str] = None
    allow_ai_audio_inference: Optional[bool] = None
    preserve_existing_track_name: Optional[bool] = None
    subtitle_sample_lines: Optional[int] = Field(default=None, ge=5, le=80)
    skip_hardlinks_default: Optional[bool] = None
    emby_db_path: Optional[str] = None
    emby_path_mappings: Optional[List[Dict[str, str]]] = None
    emby_exclude_external_subtitles: Optional[bool] = None
    emby_include_explicit_und: Optional[bool] = None


class EmbyScanRequest(BaseModel):
    db_path: Optional[str] = None
    path_mappings: Optional[List[Dict[str, str]]] = None
    include_audio: bool = True
    include_subtitles: bool = True
    mkv_only: bool = True
    exclude_external_subtitles: Optional[bool] = None
    include_explicit_und: Optional[bool] = None


class RuleTrackAction(BaseModel):
    selector: str = Field(
        default="*",
        min_length=1,
        max_length=16,
        description="轨道选择器：a1/a2/s1/s2/a*/s*/t1/*",
    )
    language: str = Field(default="", max_length=24)
    language_ietf: str = Field(default="", max_length=24)
    name: Optional[str] = Field(default=None, max_length=120)
    set_default: Optional[bool] = None
    set_forced: Optional[bool] = None


class FixedRuleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    enabled: bool = True
    priority: int = Field(default=100, ge=1, le=9999)
    track_type: Literal["all", "audio", "subtitles"] = "all"
    match_field: Literal["file_name", "file_path", "track_name", "language_ietf", "codec", "any"] = "file_name"
    match_mode: Literal["contains", "regex", "equals"] = "contains"
    pattern: str = Field(min_length=1)
    case_sensitive: bool = False
    target_language: str = Field(default="", max_length=24)
    target_language_ietf: str = Field(default="", max_length=24)
    target_name: Optional[str] = Field(default=None, max_length=120)
    set_default: Optional[bool] = None
    set_forced: Optional[bool] = None
    actions: List[RuleTrackAction] = Field(default_factory=list)
    auto_approve: bool = True
    notes: str = ""


class FixedRuleUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    enabled: Optional[bool] = None
    priority: Optional[int] = Field(default=None, ge=1, le=9999)
    track_type: Optional[Literal["all", "audio", "subtitles"]] = None
    match_field: Optional[Literal["file_name", "file_path", "track_name", "language_ietf", "codec", "any"]] = None
    match_mode: Optional[Literal["contains", "regex", "equals"]] = None
    pattern: Optional[str] = Field(default=None, min_length=1)
    case_sensitive: Optional[bool] = None
    target_language: Optional[str] = Field(default=None, max_length=24)
    target_language_ietf: Optional[str] = Field(default=None, max_length=24)
    target_name: Optional[str] = Field(default=None, max_length=120)
    set_default: Optional[bool] = None
    set_forced: Optional[bool] = None
    actions: Optional[List[RuleTrackAction]] = None
    auto_approve: Optional[bool] = None
    notes: Optional[str] = None


class RuleTestTrack(BaseModel):
    selector: str = Field(default="a1")
    track_type: Literal["audio", "subtitles"] = "audio"
    type_index: int = Field(default=1, ge=1)
    number: int = Field(default=2, ge=1)
    track_name: str = ""
    codec: str = ""


class RuleTestRequest(BaseModel):
    file_path: str = ""
    track_type: Literal["audio", "subtitles"] = "subtitles"
    track_name: str = ""
    codec: str = ""
    type_index: int = Field(default=1, ge=1)
    tracks: Optional[List[RuleTestTrack]] = None


class PromptProfileCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = ""
    prompt_text: str = Field(min_length=1)
    is_default: bool = False


class PromptProfileUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    description: Optional[str] = None
    prompt_text: Optional[str] = Field(default=None, min_length=1)
    is_default: Optional[bool] = None


class CreateTaskRequest(BaseModel):
    paths: List[str] = Field(min_length=1)
    recursive: bool = True
    und_only: bool = True
    include_audio: bool = True
    include_subtitles: bool = True
    use_fixed_rules: bool = True
    use_ai: bool = True
    ai_audio_inference: Optional[bool] = None
    extract_text_subtitles: bool = True
    skip_hardlinks: bool = True
    profile_id: Optional[int] = None
    task_hint: str = ""


class ProposalUpdateRequest(BaseModel):
    approved: Optional[bool] = None
    proposed_language: Optional[str] = None
    proposed_language_ietf: Optional[str] = None
    proposed_name: Optional[str] = None
    proposed_default: Optional[bool] = None
    proposed_forced: Optional[bool] = None


class BatchProposalApprovalRequest(BaseModel):
    mode: Literal[
        "select_all",
        "deselect_all",
        "select_high_confidence",
        "select_fixed_rules",
        "select_subtitles_only",
    ]


class ApplyTaskRequest(BaseModel):
    proposal_ids: Optional[List[int]] = None
    break_hardlinks: bool = False


class TestOpenAIRequest(BaseModel):
    openai_base_url: Optional[str] = None
    openai_api_key: Optional[str] = None
    openai_model: Optional[str] = None
    openai_timeout: Optional[int] = None


class TrackInfo(BaseModel):
    id: int
    number: int
    uid: Optional[str] = None
    type: str
    codec: str = ""
    language: str = "und"
    language_ietf: str = ""
    name: str = ""
    default_track: bool = False
    forced_track: bool = False
    is_text_subtitle: bool = False
    is_und: bool = False
    extra: Dict[str, Any] = Field(default_factory=dict)
