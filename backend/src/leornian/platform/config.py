import os
from dataclasses import dataclass, field

from leornian.platform.language_channel import LanguageChannel


@dataclass(frozen=True)
class Settings:
    database_url: str = field(
        repr=False,
        default_factory=lambda: os.environ.get(
            "LEORNIAN_DATABASE_URL",
            "postgresql://leornian@127.0.0.1:5448/leornian",
        ),
    )
    broker_url: str = field(
        default_factory=lambda: os.environ.get("LEORNIAN_BROKER_URL", "redis://127.0.0.1:6388/0")
    )
    redispatch_seconds: int = field(
        default_factory=lambda: int(os.environ.get("LEORNIAN_REDISPATCH_SECONDS", "15"))
    )
    model_enabled: bool = field(
        default_factory=lambda: os.environ.get("LEORNIAN_MODEL_ENABLED", "false").lower() == "true"
    )
    model_configuration_mode: str = field(
        default_factory=lambda: os.environ.get("LEORNIAN_MODEL_CONFIGURATION_MODE", "user")
    )
    credential_master_file: str = field(
        default_factory=lambda: os.environ.get("LEORNIAN_CREDENTIAL_MASTER_FILE", ""),
        repr=False,
    )
    model_network_guard: bool = False
    workspace_home: str = field(default_factory=lambda: os.getenv("DEEPTUTOR_HOME", ""))
    workspace_owner_file: str = field(
        default_factory=lambda: os.getenv("LEORNIAN_WORKSPACE_OWNER_FILE", "")
    )
    model_local_endpoint: bool = False
    model_protocol: str = "chat_completions"
    model_profile_timeout: int | None = None
    model_capacity_source: str = "operator-channel-declaration"
    model_reasoning_effort: str = ""
    model_token_rates: dict | None = None
    model_channel: LanguageChannel = field(default_factory=LanguageChannel, repr=False)
    material_check_days: int = field(
        default_factory=lambda: int(os.environ.get("LEORNIAN_MATERIAL_CHECK_DAYS", "30"))
    )
    material_review_days: int = field(
        default_factory=lambda: int(os.environ.get("LEORNIAN_MATERIAL_REVIEW_DAYS", "180"))
    )
    material_completion_grace_days: int = field(
        default_factory=lambda: int(os.environ.get("LEORNIAN_MATERIAL_COMPLETION_GRACE_DAYS", "30"))
    )
    material_source_timeout_seconds: int = field(
        default_factory=lambda: int(
            os.environ.get("LEORNIAN_MATERIAL_SOURCE_TIMEOUT_SECONDS", "30")
        )
    )
    material_source_max_redirects: int = field(
        default_factory=lambda: int(os.environ.get("LEORNIAN_MATERIAL_SOURCE_MAX_REDIRECTS", "4"))
    )
    material_source_check_seconds: int = field(
        default_factory=lambda: int(
            os.environ.get("LEORNIAN_MATERIAL_SOURCE_CHECK_SECONDS", "86400")
        )
    )
    material_storage_dir: str = field(
        default_factory=lambda: os.environ.get(
            "LEORNIAN_MATERIAL_STORAGE_DIR",
            os.path.join(
                os.environ.get("LOCALAPPDATA", os.path.expanduser("~/.local/share")),
                "Leornian",
                "materials",
            ),
        ),
        repr=False,
    )
    model_base_url: str = field(
        default_factory=lambda: os.environ.get("LEORNIAN_MODEL_BASE_URL", "").rstrip("/")
    )
    model_name: str = field(default_factory=lambda: os.environ.get("LEORNIAN_MODEL_NAME", ""))
    model_api_key: str = field(
        default_factory=lambda: os.environ.get("LEORNIAN_MODEL_API_KEY", ""), repr=False
    )
    model_thinking: str = field(
        default_factory=lambda: os.environ.get("LEORNIAN_MODEL_THINKING", "")
    )
    model_stage_thinking: str = field(
        default_factory=lambda: os.environ.get("LEORNIAN_MODEL_STAGE_THINKING", "{}")
    )
    model_timeout: float = 40.0
    run_lease_seconds: int = 120
    heartbeat_seconds: float = 20.0
    delivery_enabled: bool = True
    course_adaptive_routing: bool = True
    course_inline_scope: bool = True
    planning_facts_first: bool = field(default_factory=lambda: os.environ.get(
        "LEORNIAN_PLANNING_FACTS_FIRST", "false",
    ).lower() == "true")
    planning_evidence_window: bool = field(default_factory=lambda: os.environ.get(
        "LEORNIAN_PLANNING_EVIDENCE_WINDOW", "false",
    ).lower() == "true")
    planning_ordered_window: bool = field(default_factory=lambda: os.environ.get(
        "LEORNIAN_PLANNING_ORDERED_WINDOW", "false",
    ).lower() == "true")
    course_stable_facts: bool = field(default_factory=lambda: os.environ.get(
        "LEORNIAN_COURSE_STABLE_FACTS", "false",
    ).lower() == "true")
    planning_focused_review: bool = field(default_factory=lambda: os.environ.get(
        "LEORNIAN_PLANNING_FOCUSED_REVIEW", "false",
    ).lower() == "true")
    course_focused_review: bool = field(default_factory=lambda: os.environ.get(
        "LEORNIAN_COURSE_FOCUSED_REVIEW", "false",
    ).lower() == "true")
    planning_shared_review: bool = field(default_factory=lambda: os.environ.get(
        "LEORNIAN_PLANNING_SHARED_REVIEW", "false",
    ).lower() == "true")
    course_split_excerpts: bool = field(default_factory=lambda: os.environ.get(
        "LEORNIAN_COURSE_SPLIT_EXCERPTS", "false",
    ).lower() == "true")
    planning_aligned_review: bool = field(default_factory=lambda: os.environ.get(
        "LEORNIAN_PLANNING_ALIGNED_REVIEW", "false",
    ).lower() == "true")
    course_fact_review: bool = field(default_factory=lambda: os.environ.get(
        "LEORNIAN_COURSE_FACT_REVIEW", "false",
    ).lower() == "true")
    planning_review_assignment: bool = field(default_factory=lambda: os.environ.get(
        "LEORNIAN_PLANNING_REVIEW_ASSIGNMENT", "false",
    ).lower() == "true")
    course_verified_turn: bool = field(default_factory=lambda: os.environ.get(
        "LEORNIAN_COURSE_VERIFIED_TURN", "false",
    ).lower() == "true")
    planning_review_rows: bool = field(default_factory=lambda: os.environ.get(
        "LEORNIAN_PLANNING_REVIEW_ROWS", "false",
    ).lower() == "true")
    course_compact_selection: bool = field(default_factory=lambda: os.environ.get(
        "LEORNIAN_COURSE_COMPACT_SELECTION", "false",
    ).lower() == "true")
    planning_review_frame: bool = field(default_factory=lambda: os.environ.get(
        "LEORNIAN_PLANNING_REVIEW_FRAME", "false",
    ).lower() == "true")
    course_draft_facts: bool = field(default_factory=lambda: os.environ.get(
        "LEORNIAN_COURSE_DRAFT_FACTS", "false",
    ).lower() == "true")
    planning_review_envelope: bool = field(default_factory=lambda: os.environ.get(
        "LEORNIAN_PLANNING_REVIEW_ENVELOPE", "false",
    ).lower() == "true")
    course_claim_scope: bool = field(default_factory=lambda: os.environ.get(
        "LEORNIAN_COURSE_CLAIM_SCOPE", "false",
    ).lower() == "true")
    course_context_enabled: bool = field(default_factory=lambda: os.environ.get(
        "LEORNIAN_COURSE_CONTEXT_ENABLED", "true",
    ).lower() == "true")
    course_context_prewarm: bool = field(default_factory=lambda: os.environ.get(
        "LEORNIAN_COURSE_CONTEXT_PREWARM", "false",
    ).lower() == "true")
    course_dialogue_prefix: bool = field(default_factory=lambda: os.environ.get(
        "LEORNIAN_COURSE_DIALOGUE_PREFIX", "false",
    ).lower() == "true")
    course_snapshot_prefix: bool = field(default_factory=lambda: os.environ.get(
        "LEORNIAN_COURSE_SNAPSHOT_PREFIX", "false",
    ).lower() == "true")
    course_indexed_history: bool = False
    course_role_journal: bool = False
    course_activity_prefix: bool = False
    course_context_idle_minutes: int = field(
        default_factory=lambda: int(os.environ.get("LEORNIAN_COURSE_CONTEXT_IDLE_MINUTES", "30"))
    )
    model_context_tokens: int = field(
        default_factory=lambda: int(os.environ.get("LEORNIAN_MODEL_CONTEXT_TOKENS", "0"))
    )
    model_max_output_tokens: int = field(
        default_factory=lambda: int(os.environ.get("LEORNIAN_MODEL_MAX_OUTPUT_TOKENS", "0"))
    )
    model_output_budget_multiplier: int = 1
    runner_token: str = field(
        default_factory=lambda: os.environ.get("LEORNIAN_RUNNER_TOKEN", ""),
        repr=False,
    )
    cors_origins: tuple[str, ...] = (
        "http://127.0.0.1:5178",
        "http://localhost:5178",
        "http://tauri.localhost",
        "tauri://localhost",
    )
