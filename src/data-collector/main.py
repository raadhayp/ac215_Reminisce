"""data-collector: a one-shot job that runs before the processor.

1. Load the synthetic sets named in SYNTHETIC_SETS (seed from git, generated from DVC) and
   real families (DVC), if any; real items without `consent: true` are dropped.
2. Validate everything.
3. Upsert families and family-supplied people.
4. Register every photo / voice note as a `pending` media item (idempotent: unique on family, sha256
   and uploader).
5. Compute the data version ID and record a pipeline_runs row. Exit 0.

Any validation problem stops the job with exit code 1 and the full list of problems,
which also stops `docker compose` from starting the processor.
"""

import json
import logging
import sys

from loaders import load_generated, load_real, load_synthetic
from register import register_family
from reminisce_common import db
from reminisce_common.config import get_settings
from reminisce_common.logging import log, log_step, setup_logging
from reminisce_common.validation import DataValidationError, validate_all
from versioning import data_version_id

SERVICE = "data-collector"


def run() -> int:
    """Run the whole collection job; returns the process exit code."""
    settings = get_settings()
    logger = setup_logging(SERVICE, settings.log_dir, settings.log_level)

    sets = settings.synthetic_set_names()
    with log_step(logger, "load"):
        families = []
        if "seed" in sets:
            families += load_synthetic(settings.synthetic_dir)
        if "generated" in sets:
            families += load_generated(settings.generated_dir, logger)
        families += load_real(settings.real_dir, logger)
    try:
        with log_step(logger, "validate"):
            validate_all(families)
    except DataValidationError as exc:
        # Problems name people and files, so the log line has the count only (details: stderr).
        problems = len(str(exc).splitlines())
        log(logger, f"validation failed: {problems} problem(s)", logging.ERROR, step="validate")
        print(f"\nData validation failed:\n{exc}\n", file=sys.stderr)
        return 1

    version = data_version_id(
        settings.synthetic_dir,
        settings.generated_dir,
        settings.real_dvc_file,
        generated_loaded=any(f.source == "generated" for f in families),
        real_loaded=any(f.source == "real" for f in families),
    )
    with db.connect(settings) as conn:
        run_row = db.execute_global(
            conn,
            """INSERT INTO pipeline_runs (data_version, git_commit, models)
               VALUES (%(version)s, %(commit)s, %(models)s::jsonb) RETURNING id""",
            version=version,
            commit=settings.git_commit,
            models=json.dumps(settings.model_versions()),
        )
        run_id = str(run_row["id"])
        totals = {
            "families": 0,
            "photos": 0,
            "audio": 0,
            "new_items": 0,
            "rejected_no_consent": 0,
            "generated_families": 0,
            "real_families": 0,
        }
        for family in families:
            with log_step(logger, "register_family", run_id=run_id, family_id=family.family_id):
                counts = register_family(conn, family, run_id)
            totals["families"] += 1
            totals["generated_families"] += int(family.source == "generated")
            totals["real_families"] += int(family.source == "real")
            totals["rejected_no_consent"] += family.rejected_no_consent
            for key, value in counts.items():
                totals[key] += value
        db.execute_global(
            conn,
            """UPDATE pipeline_runs SET counts = %(counts)s::jsonb, status = 'succeeded',
                      finished_at = clock_timestamp()
               WHERE id = %(id)s""",
            counts=json.dumps(totals),
            id=run_id,
        )
    log(
        logger,
        f"collected {totals} with data version {version}",
        run_id=run_id,
        step="done",
        data_version=version,
    )
    return 0


if __name__ == "__main__":
    sys.exit(run())
