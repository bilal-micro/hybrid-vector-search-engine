from django.core.management.base import BaseCommand, CommandError

from product.servicess.engine import Engine


class Command(BaseCommand):
    help = "Sync product embeddings into PostgreSQL pgvector storage."

    def add_arguments(self, parser):
        parser.add_argument(
            "--rebuild",
            action="store_true",
            help="Re-encode Product rows from PostgreSQL instead of importing a flat vector file.",
        )
        parser.add_argument(
            "--missing-only",
            action="store_true",
            help="With --rebuild, only encode rows where embedding IS NULL.",
        )
        parser.add_argument(
            "--from-file",
            dest="from_file",
            default=None,
            help="Path to a legacy product_vectors.txt file to import.",
        )
        parser.add_argument(
            "--batch-size",
            dest="batch_size",
            type=int,
            default=256,
            help="Batch size for encoding and bulk_update operations.",
        )

    def handle(self, *args, **options):
        batch_size = options["batch_size"]
        if batch_size < 1:
            raise CommandError("--batch-size must be >= 1.")

        if options["rebuild"]:
            updated = Engine.train_all(
                batch_size=batch_size,
                missing_only=options["missing_only"],
            )
            self.stdout.write(
                self.style.SUCCESS(f"Rebuilt and stored {updated} product embeddings in pgvector.")
            )
            return

        if options["missing_only"]:
            raise CommandError("--missing-only requires --rebuild.")

        try:
            stats = Engine.import_vectors_file(
                file_path=options["from_file"],
                batch_size=batch_size,
            )
        except FileNotFoundError as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write(
            self.style.SUCCESS(
                "Vector import finished: "
                f"parsed={stats['parsed']} updated={stats['updated']} "
                f"skipped={stats['skipped']} missing_in_db={stats['missing_in_db']}"
            )
        )
