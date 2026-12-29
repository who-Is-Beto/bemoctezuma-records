"""Copy production (Railway) data into the local dev database.

Local equivalent of the prod -> stage DB sync
(`.github/workflows/sync-stage.yml`), as a single command:

    python manage.py copy_prod_to_local

Reads PG_* from `.env` (production) and writes into the database configured
in `.env.local`. Takes the local schema back to prod's migration, truncates
local tables, copies every row, fixes sequences and migrates forward again: the
pending migrations run on real prod data, like in a deploy. Prod is only ever READ.

Requires:
- local Postgres running (see README, "Base de datos local PostgreSQL")
- `.env` (prod) and `.env.local` (local) present
- the local role to be SUPERUSER (`moctezuma_dev` already is)

Options:
    --yes          skip the confirmation prompt (it truncates the local DB)
    --skip-migrate don't touch the schema (it already matches prod's)
"""

import os
import subprocess
import sys

import psycopg2
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db.migrations.loader import MigrationLoader
from dotenv import dotenv_values

COPY_SCRIPT = "scripts/copy_prod_to_local.py"


class Command(BaseCommand):
    help = (
        "Copy current production data into the local dev database "
        "(prod is never written, only read)."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--yes",
            action="store_true",
            help="Skip the confirmation prompt (the local DB gets truncated).",
        )
        parser.add_argument(
            "--skip-migrate",
            action="store_true",
            help="Don't touch the schema (use if it already matches prod's).",
        )

    def handle(self, *args, **options):
        self._check_env_files()
        local_env = self._connect_local()
        self._check_local_superuser(local_env)

        self._confirm(options["yes"])
        migrate = not options["skip_migrate"]
        if migrate:
            target = self._prod_migration()
            self.stdout.write(self.style.MIGRATE_HEADING(f"Esquema local a la versión de producción ({target})…"))
            call_command("migrate", interactive=False, verbosity=0)
            call_command("migrate", "apiApp", target, interactive=False, verbosity=0)
        try:
            self._run_copy_script()
        finally:
            # Also after a failed copy: the code always finds its own schema.
            if migrate:
                self.stdout.write(self.style.MIGRATE_HEADING("Aplicando tus migraciones pendientes…"))
                call_command("migrate", interactive=False, verbosity=options["verbosity"])
        self.stdout.write(self.style.SUCCESS("Listo: la base local es un espejo de producción."))

    def _prod_migration(self):
        """The last apiApp migration applied in prod (read-only)."""
        env = dotenv_values(".env")
        try:
            conn = psycopg2.connect(
                dbname=env.get("PG_DB"), host=env.get("PG_HOST"), port=env.get("PG_PORT"),
                user=env.get("PG_USER"), password=env.get("PG_PASSWORD"),
            )
        except psycopg2.OperationalError as exc:
            raise CommandError(f"No se pudo conectar a producción; no se tocó nada ({exc}).") from exc
        with conn.cursor() as cur:
            cur.execute("SELECT name FROM django_migrations WHERE app = 'apiApp'")
            applied = {row[0] for row in cur.fetchall()}
        conn.close()
        known = {name for app, name in MigrationLoader(None).disk_migrations if app == "apiApp"}
        if not applied or applied - known:
            raise CommandError(
                "Producción tiene migraciones que esta rama no; actualiza tu código primero. "
                f"No se tocó nada. {', '.join(sorted(applied - known))}"
            )
        return max(applied)

    def _check_env_files(self):
        for name in (".env", ".env.local"):
            if not os.path.isfile(name):
                raise CommandError(
                    f"Falta el archivo {name}. Crea uno siguiendo el README: "
                    "`.env` con las credenciales de producción y `.env.local` "
                    "con las locales (PG_HOST/PORT/USER/PASSWORD/DB)."
                )

    def _connect_local(self):
        local_env = dotenv_values(".env.local")
        missing = [k for k in ("PG_HOST", "PG_PORT", "PG_USER", "PG_PASSWORD", "PG_DB")
                   if not local_env.get(k)]
        if missing:
            raise CommandError(
                f".env.local no define {' , '.join(missing)} (ver README)."
            )
        try:
            conn = psycopg2.connect(
                dbname=local_env["PG_DB"],
                host=local_env["PG_HOST"],
                port=local_env["PG_PORT"],
                user=local_env["PG_USER"],
                password=local_env["PG_PASSWORD"],
            )
        except psycopg2.OperationalError as exc:
            raise CommandError(
                "No se pudo conectar al Postgres local (" + str(exc) + ").\n"
                "Arranca el servidor primero:\n"
                "  macOS: brew services start postgresql@14\n"
                "  Linux: sudo systemctl start postgresql\n"
                "Verifica con: pg_isready -h 127.0.0.1 -p 5432"
            ) from exc
        return conn

    def _check_local_superuser(self, conn):
        with conn.cursor() as cur:
            cur.execute("SELECT rolsuper FROM pg_roles WHERE rolname = current_user")
            is_super = cur.fetchone()[0]
        conn.close()
        if not is_super:
            self.stderr.write(self.style.WARNING(
                "Aviso: el rol local no es SUPERUSER. El script usa "
                "session_replication_role = replica, así que la copia puede "
                "fallar por el orden de las FK."
            ))

    def _confirm(self, yes):
        if yes:
            return
        answer = input(
            "Esto VACÍA la base local y la reemplaza con datos de producción. "
            "¿Continuar? [y/N] "
        )
        if answer.strip().lower() not in ("y", "yes"):
            self.stdout.write("Abortado.")
            raise SystemExit(0)

    def _run_copy_script(self):
        script = os.path.join(settings.BASE_DIR, COPY_SCRIPT)
        self.stdout.write(f"Copiando datos de producción a local ({COPY_SCRIPT})…")
        rc = subprocess.call([sys.executable, script], cwd=settings.BASE_DIR)
        if rc != 0:
            raise CommandError("La copia falló — revisa la salida del script.")
