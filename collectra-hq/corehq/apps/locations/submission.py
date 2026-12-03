"""Organizational location snapshots distributed with the user's sync data."""

from django.utils import timezone


LOCATION_SNAPSHOT_FIELDS = (
    'collectra_location_id',
    'collectra_location_name',
    'collectra_location_site_code',
    'collectra_location_path',
    'collectra_location_status',
    'collectra_location_synced_at',
    'collectra_location_schema_version',
)


def get_location_session_snapshot(user, domain):
    from corehq.apps.locations.models import SQLLocation

    snapshot = dict.fromkeys(LOCATION_SNAPSHOT_FIELDS, '')
    snapshot.update(
        collectra_location_status='unassigned',
        collectra_location_synced_at=timezone.now().isoformat(),
        collectra_location_schema_version='1',
    )
    location_id = user.get_location_id(domain)
    if location_id:
        # Never infer a site from case-sharing groups or another project's user data.
        location = SQLLocation.objects.filter(domain=domain, location_id=location_id).first()
        if location is None:
            snapshot['collectra_location_status'] = 'invalid_assignment'
        else:
            snapshot.update(
                collectra_location_id=location.location_id,
                collectra_location_name=location.name,
                collectra_location_site_code=location.site_code,
                collectra_location_path='/'.join(
                    location.get_ancestors(include_self=True).filter(domain=domain)
                    .values_list('name', flat=True)
                ),
                collectra_location_status='archived' if location.is_archived else 'assigned',
            )
    return snapshot
