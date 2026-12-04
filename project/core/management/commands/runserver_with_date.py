from datetime import datetime

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from time_machine import travel


class Command(BaseCommand):
    help = (
        "Runs the Django development server with a custom date, "
        "overriding datetime.now() using time_machine."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--date",
            required=True,
            help="Set a custom date (YYYY-MM-DD) for the application.",
        )
        parser.add_argument(
            "--port",
            default="8000",
            help="Port number for the server (default: 8000).",
        )
        parser.add_argument(
            "--noreload",
            action="store_true",
            help="Disable the auto-reloader.",
        )

    def handle(self, *args, **options):
        try:
            day = datetime.strptime(options["date"], "%Y-%m-%d")
        except ValueError as e:
            raise CommandError("Invalid date format. Use YYYY-MM-DD.") from e

        runserver_options = {
            "addrport": f"127.0.0.1:{options['port']}",
            "use_reloader": not options["noreload"],
        }
        with travel(day, tick=False):
            call_command("runserver", **runserver_options)
