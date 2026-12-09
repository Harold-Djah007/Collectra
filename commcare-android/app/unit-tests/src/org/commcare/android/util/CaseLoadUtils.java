package org.commcare.android.util;

import android.widget.ListView;

import org.commcare.activities.EntitySelectActivity;
import org.commcare.adapters.EntityListAdapter;
import org.commcare.dalvik.R;
import org.robolectric.Shadows;
import org.robolectric.shadows.ShadowListView;
import org.robolectric.shadows.ShadowLooper;

import java.util.function.Predicate;

/**
 * @author Phillip Mates (pmates@dimagi.com)
 */
public class CaseLoadUtils {

    public static EntityListAdapter loadList(EntitySelectActivity entitySelectActivity) {
        return loadList(entitySelectActivity, adapter -> true);
    }

    public static EntityListAdapter loadList(EntitySelectActivity activity,
                                             Predicate<EntityListAdapter> isReady) {
        ListView entityList = activity.findViewById(R.id.screen_entity_select_list);
        for (int attempt = 0; attempt < 1000; attempt++) {
            ShadowLooper.idleMainLooper();
            EntityListAdapter adapter = (EntityListAdapter)entityList.getAdapter();
            if (adapter != null && isReady.test(adapter)) {
                ShadowListView shadowListView = Shadows.shadowOf(entityList);
                shadowListView.populateItems();
                return adapter;
            }
            try {
                Thread.sleep(10);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                throw new AssertionError("Interrupted while waiting for the case list", e);
            }
        }
        throw new AssertionError("The case list did not reach the expected state");
    }
}
