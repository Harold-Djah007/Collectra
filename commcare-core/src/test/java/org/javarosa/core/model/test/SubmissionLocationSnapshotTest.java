package org.javarosa.core.model.test;

import org.javarosa.core.model.FormDef;
import org.javarosa.core.model.data.StringData;
import org.javarosa.core.model.instance.TreeElement;
import org.javarosa.core.model.instance.test.DummyInstanceInitializationFactory;
import org.javarosa.core.model.utils.test.PersistableSandbox;
import org.javarosa.xform.util.XFormUtils;
import org.junit.Test;

import java.io.ByteArrayInputStream;
import java.nio.charset.StandardCharsets;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertTrue;

/** Tests the existing engine events used by Collectra's generated site metadata. */
public class SubmissionLocationSnapshotTest {
    private static final String[] FIELDS = {
            "collectra_location_id", "collectra_location_name", "collectra_location_site_code",
            "collectra_location_path", "collectra_location_status", "collectra_location_synced_at",
            "collectra_location_schema_version"
    };

    private FormDef form(String site) {
        StringBuilder meta = new StringBuilder();
        StringBuilder session = new StringBuilder();
        StringBuilder setters = new StringBuilder();
        for (String field : FIELDS) {
            meta.append("<cc:").append(field).append("/>");
            if (site != null) {
                session.append("<").append(field).append(">").append(site)
                        .append("</").append(field).append(">");
            }
            String path = "instance('commcaresession')/session/user/data/" + field;
            setters.append("<setvalue event='xforms-ready' ref='/data/meta/").append(field)
                    .append("' value=\"if(count(").append(path).append(") = 1, ")
                    .append(path).append(", '')\"/>");
        }
        String xml = "<h:html xmlns:h='http://www.w3.org/1999/xhtml' "
                + "xmlns='http://www.w3.org/2002/xforms' xmlns:orx='http://openrosa.org/jr/xforms' "
                + "xmlns:cc='http://commcarehq.org/xforms'><h:head><h:title>Site snapshot</h:title>"
                + "<model><instance><data xmlns='urn:collectra:site-test'><answer/><orx:meta>"
                + meta + "</orx:meta></data></instance><instance id='commcaresession'>"
                + "<session xmlns=''><user><data>" + session + "</data></user></session>"
                + "</instance>" + setters + "</model></h:head><h:body>"
                + "<input ref='/data/answer'><label>Answer</label></input></h:body></h:html>";
        FormDef result = XFormUtils.getFormFromInputStream(
                new ByteArrayInputStream(xml.getBytes(StandardCharsets.UTF_8)));
        assertNotNull(result);
        return result;
    }

    @Test
    public void savedOfflineFormKeepsOriginalSiteAfterSyncAndReopen() {
        DummyInstanceInitializationFactory factory = new DummyInstanceInitializationFactory();
        FormDef original = form("Ashaiman");
        original.initialize(true, factory);

        // Persist and reopen the form as Android does for a saved incomplete form.
        PersistableSandbox sandbox = new PersistableSandbox();
        FormDef reopened = sandbox.deserialize(sandbox.serialize(original), FormDef.class);
        TreeElement session = (TreeElement)reopened.getNonMainInstance("commcaresession").getRoot();
        TreeElement data = session.getChild("user", 0).getChild("data", 0);
        for (String field : FIELDS) {
            data.getChild(field, 0).setValue(new StringData("Kumasi"));
        }
        reopened.initialize(false, factory);
        for (String field : FIELDS) {
            assertEquals("Ashaiman", reopened.getMainInstance().getRoot().getChild("meta", 0)
                    .getChild(field, 0).getValue().getDisplayText());
        }

        // New forms started after the sync receive the new site.
        FormDef next = form("Kumasi");
        next.initialize(true, factory);
        for (String field : FIELDS) {
            assertEquals("Kumasi", next.getMainInstance().getRoot().getChild("meta", 0)
                    .getChild(field, 0).getValue().getDisplayText());
        }
    }

    @Test
    public void olderClientWithoutSnapshotDataCanStillOpenTheForm() {
        FormDef oldClient = form(null);
        oldClient.initialize(true, new DummyInstanceInitializationFactory());
        for (String field : FIELDS) {
            TreeElement value = oldClient.getMainInstance().getRoot().getChild("meta", 0).getChild(field, 0);
            assertTrue(value.getValue() == null || "".equals(value.getValue().getDisplayText()));
        }
    }
}
