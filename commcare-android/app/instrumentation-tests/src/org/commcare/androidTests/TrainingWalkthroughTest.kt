package org.commcare.androidTests

import androidx.test.espresso.Espresso.onView
import androidx.test.espresso.action.ViewActions.*
import androidx.test.espresso.matcher.ViewMatchers.*
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.By
import androidx.test.uiautomator.UiDevice
import androidx.test.uiautomator.Until
import org.commcare.dalvik.R
import org.commcare.utils.InstrumentationUtility
import org.commcare.utils.isDisplayed
import org.hamcrest.Matchers.endsWith
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class TrainingWalkthroughTest : BaseTest() {
    @Test
    fun recordOfflinePractice() {
        InstrumentationUtility.setNetworkEnabled(false)
        installApp("Collectra Training", "collectra_training.ccz", true)
        pauseForViewer()
        InstrumentationUtility.selectOptionItem(withText("Enter Practice Mode"))
        withText("Starting Practice Mode").isDisplayed()
        pauseForViewer()
        onView(withId(R.id.positive_button)).perform(click())

        openForm("Air Quality")
        val readings = listOf("0.5", "1.2", "15.4", "6.8")
        val locations = listOf("Car Parking Lot", "CHP Area", "Transformer Area", "Composting Area")
        val pollutants = listOf("SO2", "NO2", "PM10", "PM2.5")
        val labels = locations.flatMap { site -> pollutants.map { "$site - $it" } }
        labels.forEachIndexed { index, label ->
            withText(label).isDisplayed()
            enterText(readings[index % readings.size], index == labels.lastIndex)
        }

        openForm("Request to Reopen a Compost Batch Case")
        withText("Existing batch name").isDisplayed()
        enterText("TRAINING-BATCH-001", false)
        withText("Reason for reopening").isDisplayed()
        enterText("Correct a training bag count", true)
        pauseForViewer()
    }

    private fun openForm(form: String) {
        val device = UiDevice.getInstance(InstrumentationRegistry.getInstrumentation())
        val module = "Processing - Plant"
        if (!device.hasObject(By.text(module))) {
            onView(withId(R.id.collectra_nav_forms)).perform(click())
        }
        check(device.wait(Until.hasObject(By.text(module)), 10000))
        pauseForViewer()
        onView(withText(module)).perform(click())
        check(device.wait(Until.hasObject(By.text(form)), 10000))
        pauseForViewer()
        onView(withText(form)).perform(click())
    }

    private fun enterText(value: String, last: Boolean) {
        onView(withClassName(endsWith("EditText"))).perform(typeText(value), closeSoftKeyboard())
        pauseForViewer()
        onView(withId(if (last) R.id.nav_btn_finish else R.id.nav_btn_next)).perform(click())
    }

    private fun pauseForViewer() {
        // Give the viewer time to read the screen before the next automated tap.
        Thread.sleep(1600)
    }
}
