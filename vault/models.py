"""디자인 저장소 모델."""

from datetime import timedelta
from typing import ClassVar

from django.db import models
from django.db.models import Q
from sandcorp_kit.core.clock import now
from sandcorp_kit.core.fields import FieldRule, FieldRules
from sandcorp_kit.core.models import TenantScoped
from sandcorp_kit.core.transitions import NOW, Edge, StateMachine
from sandcorp_kit.storage.models import StoredFile

QUEUE_DELAY = timedelta(minutes=10)


class DesignRequest(TenantScoped):
    class Track(models.TextChoices):
        COPY = "A"
        SKILL = "B"

    class SourceType(models.TextChoices):
        URL = "url"
        REPO = "repo"
        SKILL = "skill"

    class Status(models.TextChoices):
        QUEUED = "queued"
        RUNNING = "running"
        READY = "ready"
        FAILED = "failed"

    track = models.CharField(max_length=1, choices=Track.choices)
    source_type = models.CharField(max_length=8, choices=SourceType.choices)
    source = models.CharField(max_length=1500)
    source_key = models.CharField(max_length=1600)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.QUEUED)
    requested_by = models.CharField(max_length=191, blank=True, default="")
    error = models.TextField(blank=True, default="")
    webhook_sent_at = models.DateTimeField(null=True, blank=True)
    webhook_attempts = models.PositiveSmallIntegerField(default=0)
    claim_id = models.CharField(max_length=36, blank=True, default="")
    claimed_at = models.DateTimeField(null=True, blank=True)
    claim_expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=now)
    updated_at = models.DateTimeField(default=now)

    kit_fields: ClassVar[FieldRules] = {"claim_id": FieldRule(secret=True)}
    kit_display: ClassVar[str] = "source_key"

    class Meta:
        constraints = [  # noqa: RUF012 — Django Meta
            models.UniqueConstraint(
                fields=["tenant", "source_key"],
                condition=Q(status__in=["queued", "running"]),
                name="vault_one_active_request_per_source",
            )
        ]
        indexes = [  # noqa: RUF012 — Django Meta
            # fencing 이 claim_id 로 찾는다. 빈 값은 담지 않는다.
            models.Index(
                fields=["claim_id"], condition=~Q(claim_id=""), name="vault_request_claim_id"
            )
        ]

    def __str__(self) -> str:
        return self.source_key

    @property
    def delayed(self) -> bool:
        """대기 지연: queued 로 10분을 넘겼다."""
        return self.status == self.Status.QUEUED and now() - self.created_at > QUEUE_DELAY

    @property
    def state_label(self) -> str:
        if self.delayed:
            return "대기 지연"
        return {"queued": "대기", "running": "진행", "ready": "완료", "failed": "실패"}[self.status]


_STATUS = DesignRequest.Status
# 요청 상태는 이 간선으로만 바뀐다.
REQUEST_STATES = StateMachine(
    DesignRequest,
    kinds={
        _STATUS.QUEUED: "open",
        _STATUS.RUNNING: "leased",
        _STATUS.READY: "done",
        _STATUS.FAILED: "failed",
    },
    initial=[_STATUS.QUEUED],
    edges={
        "claim": Edge([_STATUS.QUEUED], _STATUS.RUNNING),
        "reclaim": Edge([_STATUS.RUNNING], _STATUS.RUNNING, where=Q(claim_expires_at__lte=NOW)),
        "submit": Edge([_STATUS.RUNNING], _STATUS.READY),
        "fail": Edge([_STATUS.RUNNING], _STATUS.FAILED),
    },
)


class Design(TenantScoped):
    request = models.OneToOneField(DesignRequest, on_delete=models.PROTECT, related_name="design")
    slug = models.SlugField(max_length=64)
    version = models.PositiveIntegerField()
    hidden = models.BooleanField(default=False)
    name = models.CharField(max_length=60)
    source = models.JSONField()
    theme = models.CharField(max_length=5)
    summary = models.CharField(max_length=60)
    tokens = models.JSONField()
    layering = models.CharField(max_length=120)
    rules = models.JSONField()
    fits = models.JSONField()
    prompt_line = models.CharField(max_length=200)
    example_html = models.TextField()
    design_md = models.TextField()
    skill_md = models.TextField()
    created_at = models.DateTimeField(default=now)

    kit_display: ClassVar[str] = "name"

    class Meta:
        constraints = [  # noqa: RUF012 — Django Meta
            models.UniqueConstraint(fields=["slug", "version"], name="vault_design_slug_version")
        ]

    def __str__(self) -> str:
        return f"{self.slug} v{self.version}"


class Screenshot(TenantScoped):
    class Kind(models.TextChoices):
        ORIGINAL = "original"
        EXAMPLE = "example"

    class Viewport(models.TextChoices):
        DESKTOP = "desktop"
        MOBILE = "mobile"

    class Status(models.TextChoices):
        PENDING = "pending"
        COMPLETE = "complete"

    request = models.ForeignKey(DesignRequest, on_delete=models.PROTECT, related_name="screenshots")
    design = models.ForeignKey(
        Design, null=True, blank=True, on_delete=models.PROTECT, related_name="screenshots"
    )
    kind = models.CharField(max_length=8, choices=Kind.choices)
    viewport = models.CharField(max_length=7, choices=Viewport.choices)
    page = models.PositiveSmallIntegerField(default=0)  # source.pages 의 순번
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PENDING)
    file = models.ForeignKey(StoredFile, on_delete=models.PROTECT, related_name="+")
    width = models.PositiveIntegerField(null=True, blank=True)
    height = models.PositiveIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(default=now)

    def __str__(self) -> str:
        return f"{self.kind}.{self.viewport}.{self.page}"
