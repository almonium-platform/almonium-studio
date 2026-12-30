from django.contrib.postgres.operations import AddIndexConcurrently
from django.db import migrations, models


class AddLedgerIndex(AddIndexConcurrently):
    """Keep live purchases writable during the build. SQLite needs an ordinary index."""

    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        if schema_editor.connection.vendor == "postgresql":
            return super().database_forwards(app_label, schema_editor, from_state, to_state)
        migrations.AddIndex.database_forwards(self, app_label, schema_editor, from_state, to_state)

    def database_backwards(self, app_label, schema_editor, from_state, to_state):
        if schema_editor.connection.vendor == "postgresql":
            return super().database_backwards(app_label, schema_editor, from_state, to_state)
        migrations.AddIndex.database_backwards(self, app_label, schema_editor, from_state, to_state)


class Migration(migrations.Migration):
    atomic = False
    dependencies = [("catalog", "0137_grammar_translations")]
    operations = [
        AddLedgerIndex(
            model_name="airun",
            index=models.Index(fields=["input_hash"], name="catalog_airun_input_idx"),
        )
    ]
