# Existing Compost batch registration: Kumasi and Ashaiman

This changes **Processing - Plant → Compost batch registration**, app ID `43599346df8b71c72052e07e42b241cd`, form ID `b48451a4c869421c9eeb9d0b7ca88be0`. It does not make a new form or release a build.

- Collectra's synced organizational location snapshot determines the plant. Only an assigned, unambiguous path segment named Kumasi, Kumasi Plant, Ashaiman, or Ashaiman Plant (case-insensitive) is recognized. Verify actual staging location paths before applying. Missing or unrecognized assignment must prevent registration; sync and correct the assignment.
- Kumasi: Market Waste (MW), Clean Team Waste (CTG). MW sources: Race Course, Abinkyi, Suame, Bantama, Aputuogya, Kwadaso, Atonsu, CTG, Other. CTG category directly maps source to CTG. Other requires a description. Each active source takes a positive weight in kg, including decimals. Existing quantity and source export paths are retained; new Kumasi source codes are namespaced (except CTG) to avoid confusing old IDs.
- Ashaiman: existing category and source fixtures, all dimensions, historical quantity formula and source output paths retained. The original category and source output fields mirror the new visible Ashaiman controls so downstream case mappings continue to read the same paths.
- Original numbering, other forms, summaries, and case mappings are preserved. No live data migration required. Existing reports that filter by a list of source IDs must be checked for the new Kumasi codes.

## Staging first

From collectra-hq on an isolated staging instance containing the current Safisana app (not production), run:

```sh
uv run python manage.py stage_safisana_compost_plant --output-dir /tmp/compost-plant-review
```

The preview command reads the current editable form, verifies the reviewed form schema, creates a SHA-256-tagged XML backup and writes the preview. It performs no writes to the application. Inspect the generated XML and compare the original SHA before applying. Verify the actual location snapshot paths, and check that the relevant location-capture setting is enabled. Confirm no active editing/build is ongoing.

Only after reviewing the output:

```sh
uv run python manage.py stage_safisana_compost_plant --output-dir /tmp/compost-plant-review --apply --expected-sha256 <reviewed-original-sha256>
```

The command refuses stale or missing hashes and refuses repeated upgrades. It saves only the existing editable draft; the form ID and app ID are unchanged. Never run it against production before staging validation.

## Acceptance checks

1. Compile the full app and review Form Builder for invalid questions, broken expressions, or case-mapping warnings.
2. Sync a staging Kumasi test worker and verify all MW options in order, CTG direct source and Other required text, positive decimal kg, no windrow dimensions. Register one, then eight sources; turn Add another source off after a later source was populated and verify that inactive source values are not reported. Switch MW/CTG before submission and verify the final chosen source.
3. Sync an Ashaiman test worker, verify existing dropdown fixtures and legacy dimensional quantity calculation with known measurements and density. Compare report paths and values with a baseline submission.
4. Verify an unassigned/archived/unrecognized worker cannot submit until assignment is resolved.
5. Confirm original form identity, unchanged case mapping and subsequent batch tracking, turning, screening, bagging and sales; confirm historical reports and new source codes.
6. Mobile offline capture and resync: ensure correct current assigned plant, one registration, no duplicated cases. Test on mobile, not only XML.
7. Only after approval, repeat the preview/hash checks on production and explicitly release the build through the normal release process. Rollback: retain the prior released app version and original XML backup; restore the saved XML to the same draft form if needed, following the existing release/rollback procedure. Do not delete historical submissions.

Local XML regression tests do not replace mobile compilation and a staging test submission.
