from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from types import SimpleNamespace
from uuid import uuid4

import pytest

from corehq.apps.app_manager.decorators import avoid_parallel_build_request
from corehq.apps.app_manager.exceptions import BuildConflictException


def test_simultaneous_builds_only_allow_one_request_per_application():
    entered = Event()
    rejected = Event()
    start = Barrier(2)
    app = SimpleNamespace(domain='release-build-lock', get_id=uuid4().hex)
    other_project = SimpleNamespace(domain='another-project', get_id=app.get_id)

    @avoid_parallel_build_request
    def build(target, comment, user_id):
        if target is app:
            entered.set()
            assert rejected.wait(5)
        return 'built'

    def contender():
        start.wait(timeout=5)
        try:
            return build(app, '', None)
        except BuildConflictException:
            assert entered.wait(5)
            assert build(other_project, '', None) == 'built'
            rejected.set()
            return 'busy'

    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(contender) for _ in range(2)]
        assert sorted(job.result(timeout=10) for job in jobs) == ['built', 'busy']
    assert build(app, '', None) == 'built'


def test_failed_build_releases_lock_for_retry():
    app = SimpleNamespace(domain='release-build-lock', get_id=uuid4().hex)

    @avoid_parallel_build_request
    def build(app, comment, user_id):
        if comment == 'fail':
            raise ValueError('build failed')
        return 'built'

    with pytest.raises(ValueError, match='build failed'):
        build(app, 'fail', None)
    assert build(app, 'retry', None) == 'built'
