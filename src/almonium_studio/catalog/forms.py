from __future__ import annotations

from django import forms

from almonium_studio.catalog.models import Edition, EditionTombstone, Work
from almonium_studio.ingest.source import SUPPORTED_SOURCE_EXTENSIONS
from almonium_studio.languages import LANGUAGE_CHOICES
from almonium_studio.sources.intake import create_source_edition
from almonium_studio.translations.ai_translation import REGISTER_CHOICES

DETECT_CHOICE = ("", "Detect from the file")
CEFR_PENDING_CHOICE = ("", "Estimate later")


class EditionUploadForm(forms.Form):
    """Upload a source; only the file is required.

    The file header and the metadata stage supply title, author, language, a
    description, the first-publication year, and both slugs. Fill a field only
    to pin it: whatever you type is never overridden by detection.
    """

    source_file = forms.FileField(
        validators=[],
        widget=forms.ClearableFileInput(attrs={"accept": ".epub,.xml", "data-drop-input": "true"}),
    )
    edition_type = forms.ChoiceField(
        choices=Edition.EditionType.choices,
        initial=Edition.EditionType.ORIGINAL,
        required=False,
        help_text="Original for the source text; otherwise choose the kind of derived version.",
    )
    work = forms.ModelChoiceField(
        queryset=Work.objects.filter(visibility="public").order_by("title"),
        required=False,
        empty_label="A new work",
        help_text=(
            "Required for a translation or abridgement of a work already in the "
            "catalogue; the new edition joins it and is read on its own."
        ),
    )
    cefr_level = forms.ChoiceField(
        label="CEFR level",
        choices=(CEFR_PENDING_CHOICE, *Edition.CEFRLevel.choices),
        required=False,
        help_text="Current editorial estimate; needed before publication, not before upload.",
    )

    # Optional pins. Everything below is detected when left blank.
    work_slug = forms.SlugField(
        max_length=160,
        required=False,
        help_text="Derived from the detected title, for example pride-and-prejudice.",
        widget=forms.TextInput(attrs={"placeholder": "pride-and-prejudice"}),
    )
    work_title = forms.CharField(
        max_length=500,
        required=False,
        help_text="Work = the underlying literary work, for example Pride and Prejudice.",
        widget=forms.TextInput(attrs={"placeholder": "Pride and Prejudice"}),
    )
    author = forms.CharField(
        max_length=300,
        required=False,
        widget=forms.TextInput(attrs={"placeholder": "Jane Austen"}),
    )
    description = forms.CharField(
        widget=forms.Textarea(
            attrs={"placeholder": "A novel about Elizabeth Bennet and Mr Darcy.", "rows": 3}
        ),
        required=False,
        help_text="Written by the metadata stage when left blank.",
    )
    original_language = forms.ChoiceField(
        choices=(DETECT_CHOICE, *LANGUAGE_CHOICES),
        required=False,
        help_text="Language of the original work, for example English (en).",
    )
    publication_year = forms.IntegerField(
        min_value=1,
        max_value=9999,
        required=False,
        help_text="Year the original work was first published, for example 1813.",
        widget=forms.NumberInput(attrs={"placeholder": "1813"}),
    )
    cover_url = forms.URLField(
        label="Cover URL",
        max_length=1000,
        required=False,
        assume_scheme="https",
        help_text="Optional public-domain cover URL; a typographic cover is used otherwise.",
        widget=forms.URLInput(
            attrs={"placeholder": "https://example.org/pride-and-prejudice-cover.jpg"}
        ),
    )
    edition_slug = forms.SlugField(
        max_length=180,
        required=False,
        help_text="Derived from the work slug, language, and type when left blank.",
        widget=forms.TextInput(attrs={"placeholder": "pride-and-prejudice-en-original"}),
    )
    edition_title = forms.CharField(
        max_length=500,
        required=False,
        help_text="Edition = this specific uploaded text/version; usually Pride and Prejudice.",
        widget=forms.TextInput(attrs={"placeholder": "Pride and Prejudice"}),
    )
    language = forms.ChoiceField(
        choices=(DETECT_CHOICE, *LANGUAGE_CHOICES),
        required=False,
        help_text="Language of this uploaded edition, for example English (en).",
    )

    PRIMARY_FIELDS = ("edition_type", "work", "cefr_level")

    @property
    def primary_fields(self):
        return [self[name] for name in self.PRIMARY_FIELDS]

    @property
    def override_fields(self):
        skip = {"source_file", *self.PRIMARY_FIELDS}
        return [field for field in self if field.name not in skip]

    def clean_source_file(self):
        source = self.cleaned_data["source_file"]
        if not any(
            source.name.lower().endswith(extension) for extension in SUPPORTED_SOURCE_EXTENSIONS
        ):
            raise forms.ValidationError("Only EPUB and TEI XML files are supported.")
        return source

    def clean_edition_type(self):
        return self.cleaned_data.get("edition_type") or Edition.EditionType.ORIGINAL

    def clean(self):
        cleaned_data = super().clean()
        edition_type = cleaned_data.get("edition_type")
        work = cleaned_data.get("work")
        work_slug = cleaned_data.get("work_slug")
        derived = edition_type and edition_type != Edition.EditionType.ORIGINAL
        if derived and not (work or work_slug):
            self.add_error("work", "Select the work this version belongs to.")
        if work and work_slug and work.slug != work_slug:
            self.add_error("work_slug", "The slug names a different work than the one selected.")
        return cleaned_data

    def save(self) -> Edition:
        data = dict(self.cleaned_data)
        data["cefr_level"] = data.get("cefr_level") or None
        return create_source_edition(**data)


class EditionMetadataForm(forms.Form):
    """Review and confirm the detected metadata of a catalogue edition."""

    work_slug = forms.SlugField(max_length=160)
    work_title = forms.CharField(max_length=500)
    author = forms.CharField(max_length=300)
    description = forms.CharField(widget=forms.Textarea(attrs={"rows": 3}), required=False)
    original_language = forms.ChoiceField(choices=LANGUAGE_CHOICES)
    publication_year = forms.IntegerField(min_value=1, max_value=9999, required=False)
    cover_url = forms.URLField(max_length=1000, required=False, assume_scheme="https")
    edition_slug = forms.SlugField(max_length=180)
    edition_title = forms.CharField(max_length=500)
    language = forms.ChoiceField(choices=LANGUAGE_CHOICES)
    cefr_level = forms.ChoiceField(
        label="CEFR level",
        choices=(CEFR_PENDING_CHOICE, *Edition.CEFRLevel.choices),
        required=False,
        help_text=(
            "Chapter analysis sets this when it completes. Choosing another level "
            "overrides it until you pick “Estimate later” again."
        ),
    )

    @classmethod
    def for_edition(cls, edition: Edition, data=None) -> EditionMetadataForm:
        from almonium_studio.catalog.metadata import _edition_owns_work
        from almonium_studio.levels.adaptation_quality import adaptation_target

        work = edition.work
        owns_work = _edition_owns_work(edition)
        form = cls(
            data,
            initial={
                "work_slug": work.slug,
                "work_title": work.title,
                "author": edition.author,
                # A derived edition describes itself in its own language; the
                # work's blurb is what readers see while it has none.
                "description": work.description if owns_work else edition.description,
                "original_language": work.original_language,
                "publication_year": work.publication_year,
                "cover_url": work.cover_url,
                "edition_slug": edition.slug,
                "edition_title": edition.title,
                "language": edition.language,
                # An adaptation defaults to the level it was generated for; the
                # editor still has to confirm it, and may pick another.
                "cefr_level": edition.cefr_level or adaptation_target(edition) or "",
            },
        )
        if not owns_work:
            form.fields["description"].label = "Description (this edition)"
            form.fields[
                "description"
            ].help_text = "In this edition's language. Blank shows the work's description."
        return form


class ParallelTranslationForm(forms.Form):
    """Request a generated parallel edition from a canonical original."""

    target_language = forms.ChoiceField(
        choices=LANGUAGE_CHOICES,
        label="Translate into",
        help_text="A new parallel edition is created; the original is never modified.",
    )
    register = forms.ChoiceField(
        choices=REGISTER_CHOICES,
        initial="period-faithful",
        label="Literary register",
    )
    tier = forms.ChoiceField(
        choices=(
            ("quality", "Quality — best literary register (recommended)"),
            ("draft", "Draft — cheaper, for a throwaway sample"),
        ),
        initial="quality",
        label="Model tier",
    )
    mode = forms.ChoiceField(
        choices=(
            ("direct", "Direct — finishes in minutes, full price (recommended)"),
            ("batch", "Batch — half price, up to 24 hours"),
        ),
        initial="direct",
        label="Execution",
        help_text=(
            "Both produce identical text and the same block-for-block alignment. "
            "Batch halves the cost but depends on the provider's Batch service."
        ),
    )

    def __init__(self, *args, source_edition: Edition | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.source_edition = source_edition
        if source_edition is not None:
            self.fields["target_language"].choices = [
                (code, label) for code, label in LANGUAGE_CHOICES if code != source_edition.language
            ]

    def clean_target_language(self) -> str:
        language = self.cleaned_data["target_language"]
        if self.source_edition is None:
            return language
        if language == self.source_edition.language:
            raise forms.ValidationError("Choose a language other than the original.")
        return language


class HoldForm(forms.Form):
    """Why an edition is kept off Almonium, asked when it is taken down."""

    hold_reason = forms.ChoiceField(
        choices=Edition.HoldReason.choices,
        error_messages={"required": "Say why the edition is taken down."},
    )
    hold_note = forms.CharField(max_length=500, required=False)

    def store(self, edition: Edition) -> None:
        Edition.objects.filter(pk=edition.pk).update(
            hold_reason=self.cleaned_data["hold_reason"],
            hold_note=self.cleaned_data["hold_note"].strip(),
        )


class EditionPurgeForm(forms.Form):
    """Confirm an irreversible removal by naming the edition being removed."""

    reason = forms.ChoiceField(choices=EditionTombstone.Reason.choices)
    notes = forms.CharField(widget=forms.Textarea(attrs={"rows": 2}), required=False)
    confirm_slug = forms.CharField(max_length=180)

    def __init__(self, *args, edition: Edition, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.edition = edition

    def clean_confirm_slug(self) -> str:
        value = self.cleaned_data["confirm_slug"].strip()
        if value != self.edition.slug:
            raise forms.ValidationError("Type the edition slug exactly to confirm.")
        return value
