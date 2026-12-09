"""Run explicitly with pytest -s to compare the two release validation cache keys."""

from statistics import median
from time import perf_counter, sleep
from unittest.mock import patch
from uuid import uuid4

from corehq.apps.app_manager.models.forms import FormBase
from corehq.apps.app_manager.tests.app_factory import AppFactory
from corehq.apps.app_manager.tests.util import get_simple_form


def test_benchmark_release_validation():
    def original_key(form):
        return f'cache-{form.get_app().get_id}-{form.unique_id}-validation'

    def make_release(app_id, form_ids, sources, origin_id=None):
        factory = AppFactory('release-validation-benchmark')
        module = factory.new_basic_module('benchmark', 'case', with_form=False)
        factory.app._id = app_id
        factory.app.copy_of = origin_id
        forms = []
        for form_id, source in zip(form_ids, sources, strict=True):
            form = factory.new_form(module)
            form.unique_id = form_id
            factory.app.lazy_put_attachment(source, f'{form_id}.xml')
            forms.append(form)
        return forms

    def simulate_formplayer(source):
        sleep(0.025)

    def run(forms, validate):
        validate.reset_mock()
        start = perf_counter()
        for form in forms:
            form.validate_form()
        return perf_counter() - start, validate.call_count

    descriptor = FormBase.__dict__['validation_cache']
    with patch('corehq.apps.app_manager.models.forms.validate_xform', side_effect=simulate_formplayer) as validate:
        for label, key in [('original', original_key), ('optimized', descriptor.get_key)]:
            samples = {phase: [] for phase in ('cold', 'unchanged', 'one edit')}
            with patch.object(descriptor, 'get_key', key):
                for _ in range(5):
                    root = uuid4().hex
                    form_ids = [uuid4().hex for _ in range(40)]
                    sources = [get_simple_form(xmlns=f'benchmark-{index}') for index in range(40)]
                    edited = [get_simple_form(xmlns='benchmark-edited'), *sources[1:]]
                    for index, (phase, xml) in enumerate(zip(samples, [sources, sources, edited], strict=True)):
                        forms = make_release(f'{root}-{index}', form_ids, xml, root)
                        samples[phase].append(run(forms, validate))
            for phase, runs in samples.items():
                expected = {'cold': 40, 'unchanged': 0, 'one edit': 1}[phase] if label == 'optimized' else 40
                assert all(calls == expected for _, calls in runs)
                seconds = median(elapsed for elapsed, _ in runs)
                print(f'{label:9} {phase:10} median {seconds:.3f}s, {expected} Formplayer calls')
