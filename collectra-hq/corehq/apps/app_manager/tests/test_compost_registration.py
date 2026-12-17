"""Regression tests against the checked-in original form export."""
import json
from pathlib import Path
from unittest import TestCase

from lxml import etree

from corehq.apps.app_manager.compost_registration import (
    APP_ID, ASH, FORM_ID, KUMASI, MARKET_SOURCES, NS, PLANT, PLANT_CALC, upgrade_source,
)


def original_xml():
    here = Path(__file__).resolve()
    for parent in here.parents:
        export = parent / 'deploy/local-testing/recovery/processing-plant/processing-plant-form-recovery.json'
        if export.is_file():
            record = json.loads(export.read_text(encoding='utf-8'))
            assert record['app_id'] == APP_ID
            return next(f['xml'] for f in record['forms'] if f['form_id'] == FORM_ID)
    raise AssertionError('Missing Processing - Plant form recovery export')


class TestCompostRegistration(TestCase):
    def setUp(self):
        self.original = original_xml()
        self.before = etree.fromstring(self.original.encode())
        self.after = etree.fromstring(upgrade_source(self.original))

    def bind(self, root, path):
        result = root.xpath('//x:bind[@nodeset=$path]', namespaces=NS, path=path)
        self.assertEqual(1, len(result), path)
        return result[0]

    def control(self, path):
        result = self.after.xpath('//h:body//*[@ref=$path]', namespaces=NS, path=path)
        self.assertEqual(1, len(result), path)
        return result[0]

    def evaluate(self, expression, data, session=None):
        def value(arg):
            if isinstance(arg, list):
                return arg[0].text or '' if arg else ''
            return arg
        def condition(context, test, a, b):
            return value(a if test else b)
        def selected(context, answers, choice):
            return choice in str(value(answers)).split()
        def instance(context, name):
            if name == 'commcaresession':
                return [session]
            return [etree.XML('<fixture/>')]
        return data.xpath(expression, extensions={
            (None, 'if'): condition, (None, 'instance'): instance, (None, 'selected'): selected,
        })

    def test_plant_assignment_requires_unambiguous_assigned_snapshot(self):
        for status, path, expected in [
            ('assigned', 'Ghana/Kumasi', 'kumasi'),
            ('assigned', 'Ghana/KUMASI Plant/Compost', 'kumasi'),
            ('assigned', 'Ghana/Ashaiman', 'ashaiman'),
            ('assigned', 'Ghana/Kumasi/Ashaiman', ''),
            ('assigned', 'Ghana/Other', ''),
            ('archived', 'Ghana/Kumasi', ''),
            ('unassigned', '', ''),
        ]:
            with self.subTest(status=status, path=path):
                session = etree.XML(
                    f'<root><session><user><data><collectra_location_status>{status}'
                    f'</collectra_location_status><collectra_location_path>{path}'
                    '</collectra_location_path></data></user></session></root>')
                self.assertEqual(expected, self.evaluate(PLANT_CALC, etree.XML('<data/>'), session))
        self.assertEqual('true()', self.bind(self.after, PLANT).get('readonly'))
        self.assertEqual('true()', self.bind(self.after, PLANT).get('required'))
        self.assertIn(KUMASI, self.bind(self.after, '/data/naming/batch_number').get('constraint'))

    def test_every_source_has_plant_specific_questions_and_old_keys(self):
        old = set(self.before.xpath('//x:bind/@nodeset', namespaces=NS))
        new = set(self.after.xpath('//x:bind/@nodeset', namespaces=NS))
        self.assertTrue(old <= new)
        for i in range(1, 9):
            base = f'/data/src_{i}'
            with self.subTest(source=i):
                category = self.control(f'{base}/kumasi_category')
                self.assertEqual(['MW', 'CTG'], category.xpath('./x:item/x:value/text()', namespaces=NS))
                sources = self.control(f'{base}/kumasi_market_source')
                self.assertEqual([v for v, _ in MARKET_SOURCES],
                                 sources.xpath('./x:item/x:value/text()', namespaces=NS))
                for field in ('width_of_windrow', 'height_of_windrow', 'length_of_windrow'):
                    self.assertEqual(ASH, self.bind(self.after, f'{base}/{field}').get('relevant'))
                self.assertEqual(KUMASI, self.bind(self.after, f'{base}/quantity_kg').get('relevant'))
                self.assertEqual('. > 0', self.bind(self.after, f'{base}/quantity_kg').get('constraint'))
                self.assertEqual('true()', self.bind(self.after, f'{base}/quantity_kg').get('required'))
                self.assertEqual('xsd:double', self.bind(self.after, f'{base}/quantity_kg').get('type'))
                self.control(f'{base}/ashaiman_category')
                self.control(f'{base}/ashaiman_source')
                qty = f'{base}/src_{i}_quantity'
                original_formula = self.bind(self.before, qty).get('calculate')
                self.assertIn(original_formula, self.bind(self.after, qty).get('calculate'))
                self.assertEqual(self.bind(self.before, f'{base}/add_more').attrib,
                                 self.bind(self.after, f'{base}/add_more').attrib)
                self.assertIn(f'{base}/quantity_kg', self.bind(self.after, qty).get('calculate'))

    def test_quantity_calculation_and_ctg_mapping(self):
        for i in range(1, 9):
            base = f'/data/src_{i}'
            data = etree.XML(
                f'<data><collectra_compost_plant>kumasi</collectra_compost_plant>'
                f'<src_{i}><quantity_kg>42.75</quantity_kg><kumasi_category>CTG</kumasi_category>'
                '<kumasi_market_source>kumasi_suame</kumasi_market_source>'
                '<width_of_windrow>2</width_of_windrow><height_of_windrow>3</height_of_windrow>'
                f'<length_of_windrow>4</length_of_windrow><density>0.5</density></src_{i}></data>')
            for previous in range(1, i):
                etree.SubElement(etree.SubElement(data, f'src_{previous}'), 'add_more').text = 'yes'
            quantity = self.bind(self.after, f'{base}/src_{i}_quantity').get('calculate')
            name = self.bind(self.after, f'{base}/name').get('calculate')
            code = self.bind(self.after, f'{base}/src_{i}_name').get('calculate')
            self.assertEqual('42.75', self.evaluate(quantity, data))
            self.assertEqual('CTG', self.evaluate(name, data))
            self.assertEqual('CTG', self.evaluate(code, data))
            group = data.find(f'src_{i}')
            group.find('kumasi_category').text = 'MW'
            self.assertEqual('Suame', self.evaluate(name, data))
            self.assertEqual('kumasi_suame', self.evaluate(code, data))
            group.find('kumasi_market_source').text = 'kumasi_other'
            etree.SubElement(group, 'other').text = 'New market'
            self.assertEqual('New market', self.evaluate(name, data))
            data.find('collectra_compost_plant').text = 'ashaiman'
            self.assertEqual(12000, self.evaluate(quantity, data))

    def test_kumasi_inactive_rows_clear_legacy_output_and_stay_hidden(self):
        data = etree.XML('<data><collectra_compost_plant>kumasi</collectra_compost_plant></data>')
        for i in range(1, 9):
            group = etree.SubElement(data, f'src_{i}')
            etree.SubElement(group, 'add_more').text = 'yes'
            etree.SubElement(group, 'kumasi_category').text = 'CTG'
            etree.SubElement(group, 'quantity_kg').text = '15.5'
        # Worker previously entered all eight sources, then turns source 2's
        # add-more answer off. Later saved yes answers must not reactivate rows.
        data.find('src_2/add_more').text = 'no'
        for i in range(1, 9):
            base = f'/data/src_{i}'
            with self.subTest(source=i):
                active = i <= 2
                relevance = self.bind(self.after, base).get('relevant')
                self.assertEqual(active, self.evaluate(relevance, data))
                for field, expected in (
                    (f'src_{i}_cat', 'CTG'), (f'src_{i}_name', 'CTG'),
                    ('name', 'CTG'), (f'src_{i}_quantity', '15.5'),
                ):
                    expression = self.bind(self.after, f'{base}/{field}').get('calculate')
                    self.assertEqual(expected if active else '', self.evaluate(expression, data))

    def test_already_upgraded_and_wrong_namespace_rejected(self):
        with self.assertRaisesRegex(ValueError, 'already present'):
            upgrade_source(etree.tostring(self.after))
        with self.assertRaisesRegex(ValueError, 'Not the reviewed'):
            upgrade_source(self.original.replace(
                '73C8833B-5795-4333-A03F-AB1C3493AF6C', 'unrelated'))
