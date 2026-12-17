"""Build a synthetic offline training pack from the repo's practice fixture."""
import copy
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile

forms = [
    ("Morning Checks Daily", [
        ("airblower", "Airblower valve check", "string"),
        ("airblower_note", "What issue did you find with airblower valve?", "string"),
        ("pressure", "Pressure device water level", "string"),
        ("chp1_kwh", "CHP1 total kWh reading", "int"),
        ("chp1_hours", "CHP1 total run hours", "int"),
    ]),
    ("Air Quality", [
        ("location", "Measurement point", "string"),
        ("pm2_5", "PM2.5 practice reading", "double"),
        ("pm10", "PM10 practice reading", "double"),
        ("notes", "Observation", "string"),
    ]),
    ("Incident Reporting", [
        ("incident_kind", "Kind of incident", "string"),
        ("location", "Where did it happen?", "string"),
        ("description", "Describe what happened", "string"),
        ("immediate_action", "Immediate action taken", "string"),
    ]),
    ("Request to reopen a drying-bed case", [
        ("bed_number", "Which drying bed was closed by mistake?", "string"),
        ("existing_batch_name", "Existing batch number", "string"),
        ("reason", "Why should this case be reopened?", "string"),
    ]),
    ("Compost batch reopen example", [
        ("existing_batch_name", "Existing batch name", "string"),
        ("reason", "Reason for supervisor review", "string"),
    ]),
]

choices = {
    "airblower": (
        "Airblower valve checked and working",
        "Airblower valve needs attention",
        "Airblower valve not checked",
    ),
    "pressure": (
        "Both water tubes at the right level",
        "Water tube level needs attention",
        "Water tube level not checked",
    ),
}

resources = Path(__file__).resolve().parents[1] / "app/instrumentation-tests/resources"
with ZipFile(resources / "demo_user_test_1.ccz") as source:
    files = {name: source.read(name).decode() for name in source.namelist() if not name.endswith("/")}

template = files["modules-0/forms-0.xml"]
suite = ET.fromstring(files["suite.xml"])
resource_template = copy.deepcopy(suite.find("xform"))
entry_template = copy.deepcopy(suite.find("entry"))
for tag in ("xform", "entry", "detail"):
    for node in suite.findall(tag):
        suite.remove(node)

menu = suite.find("menu")
for command in menu.findall("command"):
    menu.remove(command)

for index, (name, fields) in enumerate(forms):
    namespace = f"http://openrosa.org/formdesigner/394D329D-9983-4B55-9A59-312A1B4180{index:02d}"
    loc = f"modules-0/forms-{index}.xml"
    xform = copy.deepcopy(resource_template)
    resource = xform.find("resource")
    resource.set("id", f"training-form-{index}")
    resource.set("descriptor", name)
    for location in resource.findall("location"):
        location.text = f"./{loc}"
    suite.insert(index, xform)

    entry = copy.deepcopy(entry_template)
    entry.remove(entry.find("session"))
    entry.find("form").text = namespace
    entry.find("command").set("id", f"m0-f{index}")
    entry.find("command/text/locale").set("id", f"forms.m0f{index}")
    suite.insert(list(suite).index(menu), entry)
    ET.SubElement(menu, "command", id=f"m0-f{index}")

    data = "".join(f"<{key}/>" for key, _, _ in fields)
    binds = []
    translations = []
    controls = []
    for key, label, kind in fields:
        relevance = ' relevant="/data/airblower = &apos;needs_attention&apos;"' if key == "airblower_note" else ""
        binds.append(f'<bind nodeset="/data/{key}" type="xsd:{kind}" required="true()"{relevance}/>')
        translations.append(f'<text id="{key}"><value>{escape(label)}</value></text>')
        label_ref = f'<label ref="jr:itext(\'{key}\')"/>'
        if key in choices:
            options = "".join(
                f'<item><label>{escape(option)}</label><value>{value}</value></item>'
                for option, value in zip(choices[key], ("completed", "needs_attention", "not_completed"))
            )
            controls.append(f'<select1 ref="/data/{key}">{label_ref}{options}</select1>')
        else:
            controls.append(f'<input ref="/data/{key}">{label_ref}</input>')
    itext = '<itext><translation lang="en" default="">' + "".join(translations) + '</translation></itext>'
    form = template.replace("<h:title>Register</h:title>", f"<h:title>{escape(name)}</h:title>")
    form = re.sub(r'xmlns="http://openrosa.org/formdesigner/[^"]+"', f'xmlns="{namespace}"', form)
    form = form.replace('name="Register"', f'name="{escape(name)}"')
    form = re.sub(r"<name/>.*?(?=<orx:meta)", data, form, flags=re.S)
    form = re.sub(r'<bind nodeset="/data/name".*?(?=<setvalue event="xforms-ready" ref="/data/meta/deviceID")',
                  itext + "".join(binds), form, flags=re.S)
    form = re.sub(r"<h:body>.*?</h:body>", f"<h:body>{''.join(controls)}</h:body>", form, flags=re.S)
    ET.fromstring(form)
    files[loc] = form

files["suite.xml"] = ET.tostring(suite, encoding="unicode")
for filename in ("default/app_strings.txt", "en/app_strings.txt"):
    strings = files[filename].replace("Demo User Restore Test", "Collectra Training")
    strings = re.sub(r"(?m)^modules\.m0=.*$", "modules.m0=Processing - Plant", strings)
    strings = re.sub(r"(?m)^forms\.m0f\d+=.*\n?", "", strings)
    files[filename] = strings.rstrip() + "\n" + "".join(
        f"forms.m0f{index}={name}\n" for index, (name, _) in enumerate(forms)
    )

files["profile.ccpr"] = files["profile.ccpr"].replace(
    "Demo User Restore Test", "Collectra Training",
).replace("www.commcarehq.org", "collectra-training.invalid")

with ZipFile(resources / "collectra_training.ccz", "w", ZIP_DEFLATED) as archive:
    for name, contents in files.items():
        archive.writestr(name, contents)
