"""Build a synthetic offline training pack from the repo's practice fixture."""
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

resources = Path(__file__).resolve().parents[1] / "app/instrumentation-tests/resources"
fixture = resources / "demo_user_test_1.ccz"
destination = resources / "collectra_training.ccz"
names = ("Air Quality", "Request to Reopen a Compost Batch Case")
sites = ("Car Parking Lot", "CHP Area", "Transformer Area", "Composting Area")
pollutants = ("SO2", "NO2", "PM10", "PM2.5")

with ZipFile(fixture) as source:
    files = {name: source.read(name).decode() for name in source.namelist() if not name.endswith("/")}

template = files["modules-0/forms-0.xml"]
suite = ET.fromstring(files["suite.xml"])
for index, (entry, name) in enumerate(zip(suite.findall("entry"), names)):
    namespace = entry.findtext("form")
    assert namespace
    suite.findall("xform")[index].find("resource").set("descriptor", name)
    for child in list(entry):
        if child.tag in {"instance", "session"}:
            entry.remove(child)

    fields = (
        [(f"site_{site}_{pollutant.replace('.', '_')}", f"{location} - {pollutant}", "double")
         for site, location in enumerate(sites, 1) for pollutant in pollutants]
        if index == 0 else [
            ("existing_batch_name", "Existing batch name", "string"),
            ("reason", "Reason for reopening", "string"),
        ]
    )
    data = "".join(f"<{key}/>" for key, _, _ in fields)
    binds = "".join(
        f'<bind nodeset="/data/{key}" type="xsd:{kind}" required="true()"'
        + (' constraint=". &gt;= 0"' if kind == "double" else "") + "/>"
        for key, _, kind in fields
    )
    body = "".join(f'<input ref="/data/{key}"><label>{label}</label></input>'
                   for key, label, _ in fields)
    form = template.replace("<h:title>Register</h:title>", f"<h:title>{name}</h:title>")
    form = re.sub(r'xmlns="http://openrosa.org/formdesigner/[^"]+"', f'xmlns="{namespace}"', form)
    form = form.replace('version="11" name="Register"', f'version="{11 + index}" name="{name}"')
    form = re.sub(r"<name/>.*?(?=<orx:meta)", data, form, flags=re.S)
    form = re.sub(r'<bind nodeset="/data/name".*?(?=<setvalue event="xforms-ready" ref="/data/meta/deviceID")',
                  binds, form, flags=re.S)
    form = re.sub(r"<h:body>.*?</h:body>", f"<h:body>{body}</h:body>", form, flags=re.S)
    ET.fromstring(form)
    files[f"modules-0/forms-{index}.xml"] = form

files["suite.xml"] = ET.tostring(suite, encoding="unicode")
for filename in ("default/app_strings.txt", "en/app_strings.txt"):
    strings = files[filename].replace("Demo User Restore Test", "Collectra Training")
    for key, value in {"modules.m0": "Processing - Plant", "forms.m0f0": names[0],
                       "forms.m0f1": names[1]}.items():
        strings = re.sub(rf"(?m)^{re.escape(key)}=.*$", f"{key}={value}", strings)
    files[filename] = strings

files["profile.ccpr"] = re.sub(
    r'https://www\.commcarehq\.org[^"]*', "https://collectra-training.invalid/",
    files["profile.ccpr"].replace("Demo User Restore Test", "Collectra Training"),
)
with ZipFile(destination, "w", ZIP_DEFLATED) as archive:
    for name, contents in files.items():
        archive.writestr(name, contents)
