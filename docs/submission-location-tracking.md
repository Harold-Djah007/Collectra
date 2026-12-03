# Organizational site snapshots on submissions

Collectra production builds capture the worker's **primary organizational site**
in form metadata automatically. This records an assigned operational site, not
GPS coordinates or evidence that the worker was physically present there.
Multiple assigned sites are not guessed or combined. Case-sharing groups remain
unchanged and are not treated as sites.

## How it works

During user restore/sync, the server resolves the primary SQL location **within
the current project** and adds reserved session data. The form compiler adds
metadata nodes and `xforms-ready` setvalues to all newly compiled basic and
advanced forms. Editable form questions and case actions are not modified.
The existing CommCare engine dispatches this event only for a new instance, not
when resuming a saved one. There is no continuous tracking or background GPS.

Submitted XML is the durable snapshot. Collectra's existing XML/BlobDB storage,
form JSON, APIs, domain backups, and exports retain it. There is no separate SQL
table or database schema migration. Current worker records are never joined to
overwrite historical submission sites on receipt or when reading a report.

Fields under `form.meta`:

- `collectra_location_id`: primary SQL location's stable UUID.
- `collectra_location_name`: its name when the session snapshot was generated.
- `collectra_location_site_code`: the configured site code (for example `kumasi`).
- `collectra_location_path`: the organizational hierarchy at sync time (for
  example `Safisana Ghana/Kumasi`). This preserves the country organization
  context without inventing a geographical country code from a location name.
- `collectra_location_status`: `assigned`, `unassigned`, `archived`, or
  `invalid_assignment` (missing or wrong-project location).
- `collectra_location_synced_at`: server timestamp when that user-session
  snapshot was generated. Restore caching can make it older than its delivery.
- `collectra_location_schema_version`: `1` when snapshot data was provided.

The form's existing `meta.timeStart` is its collection start time. These location
fields use the same initialization event as that timestamp.

An offline worker who synced at Ashaiman keeps that site on forms started before
the next user sync, even if an administrator has already transferred them to
Kumasi. After the phone receives the new assignment, new forms use Kumasi.
An incomplete Ashaiman form resumed after that sync retains Ashaiman. A renamed
site keeps its original recorded name on old forms. This describes the assignment
**known to the device**, not a reconstructed assignment at server receipt time.

## Release and acceptance

1. Deploy the server code. Production settings enable
   `COLLECTRA_CAPTURE_ORGANIZATIONAL_LOCATION=1` by default. Other settings
   modules must opt in explicitly. Set it to `0` to stop generating snapshots in
   subsequent builds; existing built apps and submission snapshots remain.
   Before releasing updated apps, run
   `uv run python manage.py configure_submission_location_index` to preview the
   additive search mappings, then run the same command with `--apply`. This adds
   exact-value fields to the existing form index without resetting it. New
   installations include these mappings from the start. If snapshot-bearing
   submissions arrived before this step, they need normal document reindexing to
   become searchable by site; the command does not rewrite existing documents.
2. Run the read-only readiness check:
   `uv run python manage.py audit_submission_locations safisana`.
   Review active staff's primary organizational site assignments in user
   management. Ignore unused accounts as appropriate. Do not change case-sharing
   groups to assign a reporting site.
3. Make and release a new version of **each application in use**. Existing
   released build files are immutable and are not rewritten by deployment.
4. Update the application on a test phone and sync user data before starting a
   test form. This implementation uses existing engine features and does not
   require an APK change. Device acceptance is still required.
5. Test: start/save an incomplete form at site A; transfer the test worker to B
   and sync; reopen and submit the saved form. Verify it retains A. Start a new
   form and verify B. Repeat a submission offline and confirm it arrives once.
6. Check the submitted form's XML/JSON and selected export columns before rolling
   out updated apps to staff. Keep unsent forms and existing phone data intact.

## Reports, exports, and Power BI

Submission History includes a **Recorded operational site** column and filter.
Choose Ashaiman or Kumasi there to filter by the immutable site ID recorded on
each submission. Unknown/unassigned includes old submissions lacking a snapshot.
The choices respect existing location permissions and the query retains its
existing project and worker-access restrictions. This does not introduce new
site-based access rights or broaden a manager's access to historical records.
Location choices use today's site names, while rows show the names stored on
the submissions, so renamed sites can have different historical display names.

The export designer offers all seven fields as optional system columns. Existing
saved exports keep their current column selection. Select these fields in the
relevant form exports or read `form.meta.collectra_location_*` from the existing
form API. Group reports by the **submission's recorded ID**, with its recorded
name for display, rather than joining to the worker's current site.

The Azure SQL ingestion job and Power BI semantic models still need their owner
to map these fields; this feature does not modify external pipelines, datasets,
or refresh schedules. Standard report filters that resolve current worker
locations retain their existing behavior and must not be used as historical
snapshot filters.

Old submissions, old published apps, and clients without the new user-session
fields have unknown/blank snapshot metadata. Never backfill these with today's
site and label it historical fact. Blank schema version indicates unavailable
client snapshot data; `unassigned` with version `1` means the server explicitly
found no primary assignment. Metadata is supplied by the client, like other form
answers: do not use it as an authorization boundary or independently verified
attendance record.
