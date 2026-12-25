import json
from datetime import timedelta

from django.utils import timezone

from almonium_studio.storage import backups


def _write(tmp_path, data):
    (tmp_path / "_ops").mkdir()
    (tmp_path / "_ops" / "backups.json").write_text(json.dumps(data))


def _repository(name, size, latest):
    return {
        "name": name,
        "label": name,
        "stats": {"total_size": size, "total_uncompressed_size": size * 2, "snapshots_count": 3},
        "latest": latest.isoformat(),
    }


def test_nothing_is_shown_where_no_backup_job_measured(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path

    assert backups.status() is None


def test_the_bucket_is_measured_against_the_free_ten_gigabytes(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    now = timezone.now()
    _write(
        tmp_path,
        {
            "measured_at": now.isoformat(),
            "repositories": [
                _repository("laptop", 2 * 10**9, now),
                _repository("server", 6 * 10**9, now - timedelta(hours=10)),
            ],
        },
    )

    status = backups.status()

    assert status["stored"] == "8.0 GB"
    assert status["percent_of_free"] == 80
    assert status["monthly_usd"] == 0
    assert not status["attention"]
    assert [row["snapshots"] for row in status["repositories"]] == [3, 3]


def test_storage_above_the_free_share_is_priced_and_a_silent_repository_is_flagged(
    settings, tmp_path
):
    settings.MEDIA_ROOT = tmp_path
    now = timezone.now()
    _write(
        tmp_path,
        {
            "measured_at": now.isoformat(),
            "repositories": [
                _repository("laptop", 110 * 10**9, now),
                _repository("server", 10**9, now - timedelta(days=3)),
            ],
        },
    )

    status = backups.status()

    # 101 GB over the free 10 GB at $6.95 per TB
    assert status["monthly_usd"] == 0.7
    assert status["attention"]
    assert [row["stale"] for row in status["repositories"]] == [False, True]


def test_an_unreadable_file_shows_nothing(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    (tmp_path / "_ops").mkdir()
    (tmp_path / "_ops" / "backups.json").write_text("{not json")

    assert backups.status() is None
