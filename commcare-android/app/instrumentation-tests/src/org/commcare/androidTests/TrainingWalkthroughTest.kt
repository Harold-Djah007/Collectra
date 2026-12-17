package org.commcare.androidTests

import androidx.test.espresso.Espresso.onView
import androidx.test.espresso.action.ViewActions.click
import androidx.test.espresso.action.ViewActions.closeSoftKeyboard
import androidx.test.espresso.action.ViewActions.typeText
import androidx.test.espresso.matcher.ViewMatchers.withClassName
import androidx.test.espresso.matcher.ViewMatchers.withId
import androidx.test.espresso.matcher.ViewMatchers.withText
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.By
import androidx.test.uiautomator.UiDevice
import androidx.test.uiautomator.Until
import org.commcare.CommCareApplication
import org.commcare.dalvik.R
import org.commcare.utils.InstrumentationUtility
import org.commcare.utils.isDisplayed
import org.hamcrest.Matchers.endsWith
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class TrainingWalkthroughTest : BaseTest() {
    private val device = UiDevice.getInstance(InstrumentationRegistry.getInstrumentation())

    @Test
    fun recordOfflinePractice() {
        InstrumentationUtility.setNetworkEnabled(false)
        installApp("Collectra Training", "collectra_training.ccz", true)
        check(CommCareApplication.instance().currentApp != null) { "Training pack did not install" }
        pauseForViewer()
        InstrumentationUtility.selectOptionItem(withText("Enter Practice Mode"))
        withText("Starting Practice Mode").isDisplayed()
        pauseForViewer()
        onView(withId(R.id.positive_button)).perform(click())

        fillForm(
            "Morning Checks Daily",
            listOf("Airblower valve needs attention", "Valve sticking", "Both water tubes at the right level", "12500", "4300"),
            choiceQuestions = setOf(0, 2),
        )
        fillForm("Air Quality", listOf("Demo composting area", "6.8", "15.4", "Practice reading"))
        fillForm("Incident Reporting", listOf("Near miss", "Demo walkway", "Loose hose crossed walkway", "Moved hose"))
        fillForm("Request to reopen a drying-bed case", listOf("Drying bed 2", "DEMO-DB-01", "Final reading pending"))
        fillForm("Compost batch reopen example", listOf("DEMO-CB-01", "Monitoring entry needs supervisor review"))
    }

    private fun fillForm(form: String, answers: List<String>, choiceQuestions: Set<Int> = emptySet()) {
        val module = "Processing - Plant"
        InstrumentationUtility.gotoHome()
        android.util.Log.i("TrainingWalkthrough", "Opening: $form")
        onView(withId(R.id.collectra_nav_forms)).perform(click())
        check(device.wait(Until.hasObject(By.text(module)), 10000)) { "Module did not open" }
        pauseForViewer()
        onView(withText(module)).perform(click())
        check(device.wait(Until.hasObject(By.text(form)), 10000)) { "Form not visible: $form" }
        pauseForViewer()
        onView(withText(form)).perform(click())
        answers.forEachIndexed { index, value ->
            if (index in choiceQuestions) {
                onView(withText(value)).perform(click())
            } else {
                onView(withClassName(endsWith("EditText"))).perform(typeText(value), closeSoftKeyboard())
            }
            pauseForViewer()
            onView(withId(if (index == answers.lastIndex) R.id.nav_btn_finish else R.id.nav_btn_next)).perform(click())
        }
        pauseForViewer()
        check(device.wait(Until.gone(By.res("org.commcare.dalvik.debug", "nav_btn_finish")), 10000)) {
            "Form did not finish: $form"
        }
        check(!device.hasObject(By.textContains("Error Saving"))) { "Collectra could not save: $form" }
        android.util.Log.i("TrainingWalkthrough", "Finished: $form")
    }

    private fun pauseForViewer() {
        Thread.sleep(1400)
    }
}
