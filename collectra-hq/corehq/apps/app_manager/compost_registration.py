"""Upgrade the existing Processing - Plant compost registration XML in place.

Keep submitted paths and case mappings intact. Location is taken only from the
synced Collectra organizational-location snapshot, never a user-selected plant.
"""
from copy import deepcopy

from lxml import etree


APP_ID = '43599346df8b71c72052e07e42b241cd'
FORM_ID = 'b48451a4c869421c9eeb9d0b7ca88be0'
XMLNS = 'http://openrosa.org/formdesigner/73C8833B-5795-4333-A03F-AB1C3493AF6C'
X = 'http://www.w3.org/2002/xforms'
H = 'http://www.w3.org/1999/xhtml'
V = 'http://commcarehq.org/xforms/vellum'
NS = {'x': X, 'h': H}
PLANT = '/data/collectra_compost_plant'
KUMASI = f"{PLANT} = 'kumasi'"
ASH = f"{PLANT} = 'ashaiman'"
SESSION = "instance('commcaresession')/session/user/data/"
LOCATION_PATH = (
    f"concat('/', translate({SESSION}collectra_location_path, "
    "'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), '/')"
)
KUMASI_PATH = f"(contains({LOCATION_PATH}, '/kumasi/') or contains({LOCATION_PATH}, '/kumasi plant/'))"
ASH_PATH = f"(contains({LOCATION_PATH}, '/ashaiman/') or contains({LOCATION_PATH}, '/ashaiman plant/'))"
PLANT_CALC = (
    f"if({SESSION}collectra_location_status = 'assigned', "
    f"if({KUMASI_PATH} and not({ASH_PATH}), 'kumasi', "
    f"if({ASH_PATH} and not({KUMASI_PATH}), 'ashaiman', '')), '')"
)
MARKET_SOURCES = (
    ('kumasi_race_course', 'Race Course'),
    ('kumasi_abinkyi', 'Abinkyi'),
    ('kumasi_suame', 'Suame'),
    ('kumasi_bantama', 'Bantama'),
    ('kumasi_aputuogya', 'Aputuogya'),
    ('kumasi_kwadaso', 'Kwadaso'),
    ('kumasi_atonsu', 'Atonsu'),
    ('kumasi_market_ctg', 'CTG'),
    ('kumasi_other', 'Other'),
)


def one(root, expression, **variables):
    matches = root.xpath(expression, namespaces=NS, **variables)
    if len(matches) != 1:
        raise ValueError(f'Expected one match for {expression}; found {len(matches)}')
    return matches[0]


def x(tag):
    return f'{{{X}}}{tag}'


def vellum(tag):
    return f'{{{V}}}{tag}'


def expression(node, key, value):
    node.set(key, value)
    node.set(vellum(key), value.replace('/data/', '#form/'))


def upgrade_source(source):
    """Return preview bytes; fail on an unexpected or already-upgraded schema."""
    if isinstance(source, str):
        source = source.encode('utf-8')
    root = etree.fromstring(source, parser=etree.XMLParser(resolve_entities=False, no_network=True))
    model = one(root, '//x:model')
    data = one(model, './x:instance[not(@id)]/*')
    if etree.QName(data).namespace != XMLNS:
        raise ValueError('Not the reviewed Compost batch registration form')
    if data.xpath('./*[local-name()="collectra_compost_plant"]'):
        raise ValueError('Plant upgrade already present; review existing XML instead of reapplying')
    body = one(root, '//h:body')
    itext = one(model, './x:itext')
    translations = itext.findall(x('translation'))
    if not translations:
        raise ValueError('Form has no translation')
    existing_paths = set(model.xpath('./x:bind/@nodeset', namespaces=NS))

    def add_model(node):
        model.insert(model.index(itext), node)
        return node

    def add_data(parent, name):
        if parent.xpath('./*[local-name()=$name]', name=name):
            raise ValueError(f'Field already exists: {name}')
        etree.SubElement(parent, f'{{{XMLNS}}}{name}')

    def bind(path, **attrs):
        if model.xpath('./x:bind[@nodeset=$path]', namespaces=NS, path=path):
            raise ValueError(f'Binding already exists: {path}')
        node = add_model(etree.Element(x('bind'), nodeset=path))
        node.set(vellum('nodeset'), path.replace('/data/', '#form/'))
        for key, value in attrs.items():
            if key in ('calculate', 'relevant', 'constraint'):
                expression(node, key, value)
            else:
                node.set(key, value)
        return node

    def existing_bind(path):
        return one(model, './x:bind[@nodeset=$path]', path=path)

    def label(identifier, wording):
        for translation in translations:
            if translation.xpath('./x:text[@id=$id]', namespaces=NS, id=identifier):
                raise ValueError(f'Label already exists: {identifier}')
            node = etree.SubElement(translation, x('text'), id=identifier)
            etree.SubElement(node, x('value')).text = wording
        return f"jr:itext('{identifier}')"

    def question(tag, path, wording, choices=()):
        node = etree.Element(x(tag), ref=path)
        node.set(vellum('ref'), path.replace('/data/', '#form/'))
        identifier = 'collectra-' + path.strip('/').replace('/', '-')
        etree.SubElement(node, x('label'), ref=label(identifier, wording))
        for value, title in choices:
            item = etree.SubElement(node, x('item'))
            etree.SubElement(item, x('label'), ref=label(f'{identifier}-{value}', title))
            etree.SubElement(item, x('value')).text = value
        return node

    if not model.xpath('./x:instance[@id="commcaresession"]', namespaces=NS):
        model.insert(model.index(one(model, './x:instance[not(@id)]')) + 1,
                     etree.Element(x('instance'), id='commcaresession', src='jr://instance/session'))
    add_data(data, 'collectra_compost_plant')
    bind(PLANT, type='xsd:string', readonly='true()', required='true()',
         constraint=f'({KUMASI}) or ({ASH})')
    add_model(etree.Element(x('setvalue'), event='xforms-ready', ref=PLANT, value=PLANT_CALC))
    body.insert(0, question('input', PLANT, 'Assigned plant (sync and contact your supervisor if blank)'))
    # The existing required batch number provides an additional editable-field
    # validation gate in case a client skips validation on read-only inputs.
    number = existing_bind('/data/naming/batch_number')
    old_constraint = number.get('constraint')
    known_plant = f'({KUMASI}) or ({ASH})'
    expression(number, 'constraint', f'({old_constraint}) and ({known_plant})'
               if old_constraint else known_plant)
    number.set('{http://openrosa.org/javarosa}constraintMsg',
               label('collectra-plant-required', 'Sync with a valid Ashaiman or Kumasi assignment first.'))


    for i in range(1, 9):
        group_name = f'src_{i}'
        base = f'/data/{group_name}'
        group_data = one(data, './*[local-name()=$name]', name=group_name)
        group = one(body, './/x:group[@ref=$path]', path=base)
        group_bind = existing_bind(base)
        old_group_relevance = group_bind.get('relevant')
        # For Kumasi, every earlier add-more decision must still be active.
        # A hidden intermediate group's stale answer must not revive later rows.
        active = ' and '.join(
            f"selected(/data/src_{j}/add_more, 'yes')" for j in range(1, i)
        ) or 'true()'
        kumasi_active = f'({KUMASI}) and ({active})'
        ash_active = f'({ASH}) and ({old_group_relevance})' if old_group_relevance else ASH
        expression(group_bind, 'relevant', f'({kumasi_active}) or ({ash_active})')

        def branch(kumasi_value, ashaiman_value):
            return f"if({KUMASI}, if({active}, {kumasi_value}, ''), {ashaiman_value})"
        cat, source_id = f'{base}/{group_name}_cat', f'{base}/{group_name}_name'
        ash_cat, ash_source = f'{base}/ashaiman_category', f'{base}/ashaiman_source'
        km_cat, km_market = f'{base}/kumasi_category', f'{base}/kumasi_market_source'
        kg = f'{base}/quantity_kg'
        other = f'{base}/other'
        name = f'{base}/name'
        qty = f'{base}/{group_name}_quantity'
        for field in ('ashaiman_category', 'ashaiman_source', 'kumasi_category',
                      'kumasi_market_source', 'quantity_kg'):
            add_data(group_data, field)
        # Preserve original dropdown labels and fixture predicates for Ashaiman.
        for old, new in ((cat, ash_cat), (source_id, ash_source)):
            control = one(group, './x:select1[@ref=$path]', path=old)
            original = existing_bind(old)
            if original.get('calculate') or original.get('relevant') or original.get('constraint'):
                raise ValueError(f'Unexpected existing selection logic: {old}')
            new_bind = deepcopy(original)
            new_bind.set('nodeset', new)
            new_bind.set(vellum('nodeset'), new.replace('/data/', '#form/'))
            expression(new_bind, 'relevant', ASH)
            add_model(new_bind)
            control.set('ref', new)
            control.set(vellum('ref'), new.replace('/data/', '#form/'))
        # Keep source filtering tied to the visible Ashaiman category.
        itemset = one(group, './x:select1[@ref=$path]/x:itemset', path=ash_source)
        predicate = itemset.get('nodeset')
        if cat not in predicate:
            raise ValueError('Unexpected original source filter')
        expression(itemset, 'nodeset', predicate.replace(cat, ash_cat))
        bind(km_cat, relevant=KUMASI, required='true()',
             constraint=". = 'MW' or . = 'CTG'")
        bind(km_market, relevant=f"{KUMASI} and {km_cat} = 'MW'", required='true()',
             constraint=' or '.join(f". = '{value}'" for value, _ in MARKET_SOURCES))
        bind(kg, type='xsd:double', relevant=KUMASI, required='true()', constraint='. > 0')
        # Original reporting keys stay present for both plants.
        expression(existing_bind(cat), 'calculate', branch(km_cat, ash_cat))
        expression(existing_bind(source_id), 'calculate',
                   branch(f"if({km_cat} = 'CTG', 'CTG', "
                          f"if({km_cat} = 'MW', {km_market}, ''))", ash_source))
        # Existing free-text Other field works in both branches.
        other_bind = existing_bind(other)
        old = other_bind.get('relevant')
        if not old:
            raise ValueError(f'Missing original other-source relevance: {other}')
        expression(other_bind, 'relevant',
                   f"(({ASH}) and ({old})) or ({KUMASI} and {km_cat} = 'MW' "
                   f"and {km_market} = 'kumasi_other')")
        for field in ('width_of_windrow', 'height_of_windrow', 'length_of_windrow'):
            dim = existing_bind(f'{base}/{field}')
            if dim.get('relevant'):
                raise ValueError(f'Unexpected dimension relevance: {field}')
            expression(dim, 'relevant', ASH)
        # Existing density and legacy mass formula remain unchanged for Ashaiman.
        density = existing_bind(f'{base}/density')
        legacy_density = density.get('calculate')
        if not legacy_density:
            raise ValueError('Missing density calculation')
        expression(density, 'calculate', f"if({ASH}, {legacy_density}, '')")
        names = existing_bind(name)
        old_name = names.get('calculate')
        if not old_name:
            raise ValueError('Missing original source-name calculation')
        market_name = "''"
        for code, wording in reversed(MARKET_SOURCES):
            value = other if code == 'kumasi_other' else f"'{wording}'"
            market_name = f"if({km_market} = '{code}', {value}, {market_name})"
        expression(names, 'calculate',
                   branch(f"if({km_cat} = 'CTG', 'CTG', "
                          f"if({km_cat} = 'MW', {market_name}, ''))", old_name))
        quantity = existing_bind(qty)
        old_qty = quantity.get('calculate')
        if not old_qty:
            raise ValueError('Missing original quantity calculation')
        expression(quantity, 'calculate', branch(kg, f"if({ASH}, {old_qty}, '')"))
        # Insert the new controls where the old source and width questions live.
        group.insert(group.index(one(group, './x:select1[@ref=$path]', path=ash_cat)),
                     question('select1', km_cat, 'Source category',
                              (('MW', 'Market Waste (MW)'), ('CTG', 'Clean Team Waste (CTG)'))))
        group.insert(group.index(one(group, './x:select1[@ref=$path]', path=ash_source)),
                     question('select1', km_market, 'Source', MARKET_SOURCES))
        group.insert(group.index(one(group, './x:input[@ref=$path]', path=f'{base}/width_of_windrow')),
                     question('input', kg, 'Quantity (kg)'))
    if not existing_paths <= set(model.xpath('./x:bind/@nodeset', namespaces=NS)):
        raise ValueError('Upgrade removed historical data paths')
    return etree.tostring(root, encoding='UTF-8', xml_declaration=True, pretty_print=True)
