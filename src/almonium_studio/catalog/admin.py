from django import forms
from django.contrib import admin

from almonium_studio.alignment.alignment_evidence import payload_for
from almonium_studio.alignment.tasks import align_edition_to_source
from almonium_studio.catalog.models import (
    AIRun,
    AlignmentGroupReview,
    BlockAlignment,
    Chapter,
    ChapterAlignment,
    ContentBlock,
    ContentBlockRevision,
    Edition,
    EditionArtifact,
    EditionTombstone,
    ModelConfiguration,
    PipelineRun,
    PromptTemplate,
    QAWarning,
    ReviewDecision,
    TextQualityFinding,
    UserErrorReport,
    Work,
)
from almonium_studio.catalog.tasks import (
    analyze_edition_lexicon,
    analyze_edition_source_quality,
    split_edition_sentences,
)
from almonium_studio.languages import LANGUAGE_CHOICES


class WorkAdminForm(forms.ModelForm):
    original_language = forms.ChoiceField(
        choices=LANGUAGE_CHOICES,
        help_text="Select the ISO 639-1 language code used by the original work.",
    )

    class Meta:
        model = Work
        fields = "__all__"


class EditionAdminForm(forms.ModelForm):
    language = forms.ChoiceField(
        choices=LANGUAGE_CHOICES,
        help_text="Select the ISO 639-1 language code for this edition.",
    )

    class Meta:
        model = Edition
        fields = "__all__"


@admin.register(Work)
class WorkAdmin(admin.ModelAdmin):
    form = WorkAdminForm
    list_display = ("title", "author", "original_language", "updated_at")
    search_fields = ("title", "author", "slug")
    prepopulated_fields = {"slug": ("author", "title")}


class ChapterInline(admin.TabularInline):
    model = Chapter
    extra = 0
    fields = ("sequence", "title")
    show_change_link = True


@admin.register(Edition)
class EditionAdmin(admin.ModelAdmin):
    form = EditionAdminForm
    list_display = (
        "title",
        "language",
        "cefr_level",
        "edition_type",
        "status",
        "word_count",
        "updated_at",
    )
    list_filter = ("status", "edition_type", "language", "cefr_level")
    search_fields = ("title", "author", "slug", "work__title")
    readonly_fields = ("source_sha256", "word_count", "created_at", "updated_at")
    autocomplete_fields = ("work", "source_edition")
    inlines = (ChapterInline,)
    actions = (
        "queue_sentence_splitting",
        "queue_lexical_analysis",
        "queue_source_quality_scan",
        "queue_source_alignment",
    )

    @admin.action(description="Queue sentence splitting")
    def queue_sentence_splitting(self, request, queryset):
        for edition_id in queryset.values_list("id", flat=True):
            split_edition_sentences.delay(str(edition_id))

    @admin.action(description="Queue lexical analysis")
    def queue_lexical_analysis(self, request, queryset):
        for edition_id in queryset.values_list("id", flat=True):
            analyze_edition_lexicon.delay(str(edition_id))

    @admin.action(description="Queue source-text QA scan")
    def queue_source_quality_scan(self, request, queryset):
        for edition_id in queryset.values_list("id", flat=True):
            analyze_edition_source_quality.delay(str(edition_id))

    @admin.action(description="Queue inferred alignment to the canonical edition")
    def queue_source_alignment(self, request, queryset):
        for edition in queryset.filter(parallel_role=Edition.ParallelRole.STANDALONE):
            if edition.inferred_alignment_source is not None:
                align_edition_to_source.delay(str(edition.id))


@admin.register(Chapter)
class ChapterAdmin(admin.ModelAdmin):
    list_display = ("edition", "sequence", "title", "analysis_role")
    list_filter = ("edition__language",)
    search_fields = ("edition__title", "title")
    autocomplete_fields = ("edition",)


@admin.register(ContentBlock)
class ContentBlockAdmin(admin.ModelAdmin):
    list_display = ("block_id", "edition", "chapter", "block_type", "sequence")
    list_filter = ("block_type", "edition__language")
    search_fields = ("block_id", "text", "edition__title")
    autocomplete_fields = ("edition", "chapter")
    readonly_fields = ("block_id", "source_ref", "created_at", "updated_at")


@admin.register(PipelineRun)
class PipelineRunAdmin(admin.ModelAdmin):
    list_display = ("edition", "stage", "status", "progress", "created_at")
    list_filter = ("stage", "status")
    search_fields = ("edition__title", "idempotency_key", "error")
    readonly_fields = ("idempotency_key", "input_hash", "created_at", "updated_at")


@admin.register(QAWarning)
class QAWarningAdmin(admin.ModelAdmin):
    list_display = ("code", "edition", "severity", "resolved_at", "created_at")
    list_filter = ("severity", "code", "resolved_at")
    search_fields = ("message", "edition__title", "source_ref")


@admin.register(ReviewDecision)
class ReviewDecisionAdmin(admin.ModelAdmin):
    list_display = ("edition", "reviewer", "decision", "actionable_warning_count", "created_at")
    list_filter = ("decision",)
    search_fields = ("edition__title", "reviewer__username", "notes")
    readonly_fields = (
        "edition",
        "reviewer",
        "decision",
        "notes",
        "source_sha256",
        "actionable_warning_count",
        "created_at",
        "updated_at",
    )


admin.site.register(ModelConfiguration)
admin.site.register(PromptTemplate)
admin.site.register(AIRun)
admin.site.register(UserErrorReport)
admin.site.register(BlockAlignment)
admin.site.register(ChapterAlignment)
admin.site.register(AlignmentGroupReview)
admin.site.register(ContentBlockRevision)


class EditionArtifactForm(forms.ModelForm):
    class Meta:
        model = EditionArtifact
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.evidence_pack_id:
            self.initial["payload"] = payload_for(self.instance)

    def save(self, commit=True):
        if self.instance.evidence_pack_id:
            self.instance.evidence_pack_id = None
        return super().save(commit=commit)


@admin.register(EditionArtifact)
class EditionArtifactAdmin(admin.ModelAdmin):
    form = EditionArtifactForm
    raw_id_fields = ("chapter", "pipeline_run")


admin.site.register(TextQualityFinding)


@admin.register(EditionTombstone)
class EditionTombstoneAdmin(admin.ModelAdmin):
    """Read-only: a purge record nobody can edit is the point of keeping it."""

    list_display = ("title", "edition_slug", "language", "reason", "was_published", "purged_at")
    list_filter = ("reason", "was_published")
    search_fields = ("title", "author", "edition_slug", "work_slug", "notes")
    readonly_fields = tuple(
        field.name for field in EditionTombstone._meta.fields if field.name != "id"
    )

    def has_add_permission(self, request) -> bool:
        return False

    def has_change_permission(self, request, obj=None) -> bool:
        return False
