"""Read the ledger for money paid twice; with --record, keep the report for the dashboard."""

from __future__ import annotations

from django.core.management.base import BaseCommand

from almonium_studio.spending.spend_guard import guard_report, record_report


class Command(BaseCommand):
    help = "Report identical paid requests, twin editions, re-asked windows and purged paid text."

    def add_arguments(self, parser):
        parser.add_argument("--record", action="store_true", help="Keep the report for the pages.")

    def handle(self, *args, **options):
        report = guard_report()
        kept = record_report(report) if options["record"] else None
        self.stdout.write(
            f"Checked {report['checked_runs']} AI runs: {report['new_duplicate_calls']} call(s) "
            f"paid twice in the last {report['window_hours']} h (${report['new_duplicate_usd']}), "
            f"{report['total_duplicate_calls']} ever (${report['total_duplicate_usd']}); "
            f"{len(report['twins'])} twin edition group(s); {report['reasked_windows']} window(s) "
            f"re-asked; ${report['purged_usd']} of paid text purged in the window."
        )
        if uncertain := report.get("uncertain_retries"):
            self.stdout.write(
                f"{uncertain} call(s) retried with the earlier charge unknown in the window."
            )
        if report["refused_calls"]:
            self.stdout.write(
                f"Paid for answers that were refused: ${report['refused_usd']} over "
                f"{report['refused_calls']} call(s) in the window."
            )
            for entry in report["refused"][:5]:
                self.stdout.write(
                    f"  x{entry['calls']} {entry['work']} {entry['model']} ${entry['usd']}"
                )
        if report["cut_off_days"] or report["cut_off_unfinished"]:
            self.stdout.write(
                f"Cut off with their worker: {report['cut_off_calls']} call(s) in the window, "
                f"at least ${report['cut_off_sent_usd']} already sent; "
                f"{report['cut_off_unfinished']} left unfinished in the ledger."
            )
            for day in report["cut_off_days"]:
                self.stdout.write(
                    f"  {day['day']}  {day['calls']} call(s)  about {day['sent_tokens']} tokens "
                    f"sent  ${day['sent_usd']}"
                )
            for entry in report["cut_off_work"][:5]:
                self.stdout.write(
                    f"  unfinished x{entry['calls']} {entry['work']} {entry['model']}"
                )
        modal = report["modal_embeddings"]
        if modal["runs"]:
            self.stdout.write(
                f"Modal embeddings: {modal['runs']} alignment run(s), "
                f"{modal['gpu_seconds']} GPU s, ${modal['usd']} "
                f"(${modal['failed_usd']} in failed runs)."
            )
        for twin in report["twins"]:
            self.stdout.write(self.style.WARNING(f"  twins: {', '.join(twin)}"))
        for entry in report["duplicates"][:5]:
            self.stdout.write(
                f"  x{entry['calls']} {entry['stage']}/{entry['version']} {entry['model']}"
                f" extra ${entry['extra_usd']}"
            )
        if kept is not None:
            self.stdout.write(f"Recorded as {kept.id}.")
