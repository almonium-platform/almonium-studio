SRC = "src/almonium_studio/catalog/models.py"
OLD = "almonium_studio.catalog.models"
FACADE = True
M = "almonium_studio.catalog.models."
PARTS = {
    M + "base": ("What every stored record has.", "TimestampedModel"),
    M + "library": (
        "The books themselves: works, editions, their chapters and paragraphs, and what was removed.",
        "Work RemovalReason source_upload_path Edition SourceDownload Chapter ContentBlock "
        "ContentBlockRevision EditionTombstone CoverDecision SourceShape",
    ),
    M + "runs": (
        "What was done to a book and what it cost: pipeline runs, their artifacts, the AI ledger.",
        "METADATA_FIELD_LABELS METADATA_PROVENANCE_PHRASES PipelineRun AlignmentEvidencePack "
        "EditionArtifact ModelConfiguration PromptTemplate AIRun ProductionTick",
    ),
    M + "alignment": (
        "Which paragraph and sentence of one edition answers which of another.",
        "BlockAlignment ChapterAlignment AlignmentGroupReview ReaderAlignmentRevision "
        "ReaderAlignmentPair ReaderAlignmentChapter AlignmentJudgment",
    ),
    M + "review": (
        "What a check or a reader found in a text, and what was decided about it.",
        "GlossNote TextQualityFinding QAWarning ReviewDecision UserErrorReport",
    ),
    M + "spending": (
        "Plan accounts, API keys, their meters and caps, and the calls made for work outside.",
        "PlanMeterReading ProviderBudget SpendGuardReport PlanCall PlanWorker PlanAccountPause "
        "PlanAccount PlanRouting ApiKeyAccount OutsideRequest",
    ),
    M + "switches": (
        "What the owner switches on and off, and the lists of books to make.",
        "PublishSwitch FactorySwitch BookPause PreparedBookQueue",
    ),
    M + "sync": (
        "Keeping the library in step between environments.",
        "EditionFingerprint EditionChange SyncPeerEdition SyncRun",
    ),
    M + "dictionary": (
        "Where books meet the dictionary: entry writers, missing senses, book sentences as examples.",
        "LexiconWriter LexiconPublishRun LexiconGap PassageResolution ExampleCandidate BookExample "
        "ExampleWord ExampleBuild DemandHeadword ExampleAsk",
    ),
}
REST = M + "MISSING"
