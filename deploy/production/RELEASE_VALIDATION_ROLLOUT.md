# Azure rollout for release validation

Apply this procedure first to a staging stack with synthetic applications and a
separate Redis, database, and Formplayer. Record the approved HQ commit and
image IDs, Compose revision, Formplayer image digest, and Redis configuration.
Use a 40-form application to time Make New Version for a cold build, an
unchanged build, and a build with one changed form. Use distinct app versions
and the same input and image configuration on both sides of the comparison.
Record elapsed request time, validation calls, failures, and saved release IDs.
Confirm that two requests for the same app admit one build, another app can
build independently, and an uncached Formplayer failure saves no release.
Restore Formplayer and verify that a retry produces one release. Build and
sync a pilot app and check a submitted location snapshot.

## Production gates

1. Obtain the staging evidence, authorized maintenance window, and approval to
   promote the exact staging image. Keep the current HQ image available by
   immutable ID or a locally retained rollback tag. Save a protected copy of
   the effective Compose files and environment from the host. Record the
   existing service images privately, including any per-service overrides.
2. Confirm a fresh, verified application backup covering the databases and
   file storage. Review the Azure recovery point and practice recovery on an
   isolated stack. See [Azure managed disk backup options](https://learn.microsoft.com/en-us/azure/virtual-machines/backup-and-disaster-recovery-for-azure-iaas-disks).
3. Pause new release builds and drain active release requests and HQ jobs.
   The previous client-side cache lock and the new Redis lock are different
   implementations, so keep old and new builders from handling requests
   concurrently during either switch.
4. Load the candidate by immutable image ID or a unique pinned tag and verify
   it matches staging. Use the existing production Compose project and retain
   its volumes and service configuration. Preview the resolved service images
   privately with `docker compose config --images`. Apply the candidate image
   to `web`, `celery`, `celery-beat`, and `pillowtop` together, using
   `docker compose up -d --no-build --no-deps web celery celery-beat pillowtop`
   after setting the approved image tag or explicit service overrides.
5. Run `python3 runtime-check.py --domains safisana` from the existing
   Compose deployment directory. Compare login, worker and queue health to
   the pre-change baseline. Verify the actual running service image IDs.
   Use an authorized pilot version and synced phone for release timing and
   a site snapshot with known expected values, including offline upload where
   available. Keep existing app releases available throughout the pilot.

Set `FORMPLAYER_VALIDATION_CACHE_GENERATION` to a fresh value when changing the
Formplayer image or validation behavior at the same endpoint. Apply it to all
HQ builders together. A new generation cold-starts only validation keys, so
there is no reason to flush shared Redis. A failed Redis lock acquisition
must prevent builds from running concurrently. An hour-long lease covers the
normal web request window and allows recovery from a terminated builder.

## Rollback

Rollback if login or workers become unhealthy, an unchanged staging workload
regresses unexpectedly, an uncached build saves during a validator outage,
the same app admits overlapping builds, or the pilot loses site metadata.

Pause new builds and drain requests again. Restore the saved Compose overrides
and per-service HQ images by their recorded immutable IDs or rollback tags.
Recreate the four HQ services using the same Compose command and volumes.
Run the same health and pilot checks. If a pilot mobile release was promoted,
use the existing application release controls to keep or reselect the previous
approved release. Preserve submissions made during the maintenance window.
Image rollback requires no schema migration, database restore, or cache flush.
Escalate to the existing recovery procedure only if separately verified data
damage requires it.

## Local benchmark evidence

Run `pytest -s corehq/apps/app_manager/tests/benchmark_release_validation.py`
from the HQ checkout with its isolated test Redis. The harness uses real
form objects and source preparation, swaps in the exact previous key
function, and simulates each remote validation with a fixed 25 ms delay.
These medians are from five runs with 40 forms per run.

| Scenario | Previous key | New key | Formplayer calls |
| --- | ---: | ---: | --- |
| Cold | 1.208 s | 1.233 s | 40 → 40 |
| Unchanged next release | 1.191 s | 0.012 s | 40 → 0 |
| One edited form | 1.285 s | 0.116 s | 40 → 1 |

This measures form validation. Total Make New Version elapsed time also
includes compilation, attachment writes and the deployed service response.
