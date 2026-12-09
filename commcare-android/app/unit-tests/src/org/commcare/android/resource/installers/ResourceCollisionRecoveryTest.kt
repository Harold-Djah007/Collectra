package org.commcare.android.resource.installers

import org.commcare.engine.references.JavaFileRoot
import org.commcare.resources.model.Resource
import org.commcare.resources.model.ResourceTable
import org.commcare.utils.AndroidCommCarePlatform
import org.javarosa.core.reference.Reference
import org.javarosa.core.reference.ReferenceManager
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import org.mockito.kotlin.mock
import org.mockito.kotlin.whenever
import java.io.File
import java.util.Vector

class ResourceCollisionRecoveryTest {
    @get:Rule
    val temporaryFolder = TemporaryFolder()

    @Test
    fun promotesSuiteWhenItsExactPredecessorIsStaged() {
        assertSuiteUpgradeWithPredecessor("suite.xml", true)
    }

    @Test
    fun refusesCollisionWhenStagedPredecessorHasADifferentName() {
        assertSuiteUpgradeWithPredecessor("other.xml", false)
    }

    private fun assertSuiteUpgradeWithPredecessor(previousName: String, shouldPromote: Boolean) {
        val install = temporaryFolder.newFolder("install")
        val upgrade = temporaryFolder.newFolder("upgrade")
        val displaced = File(install, "suite.xml").apply { writeText("conflict") }
        val preservedPrevious = File(install, "${previousName}cc_app-staging").apply { writeText("v24") }
        val incoming = File(upgrade, "suite.xml").apply { writeText("v31") }

        val installer = StagedInstaller("jr://file/upgrade/suite.xml")
        val previous = Resource(24, "suite", Vector(), "Suite").apply {
            status = Resource.RESOURCE_STATUS_UNSTAGED
            setInstaller(StagedInstaller("jr://file/install/${preservedPrevious.name}"))
        }
        val table = mock<ResourceTable>()
        val platform = mock<AndroidCommCarePlatform>()
        whenever(platform.globalResourceTable).thenReturn(table)
        whenever(table.getResourceWithId("suite")).thenReturn(previous)

        val referenceManager = ReferenceManager.instance()
        val referenceFactory = JavaFileRoot(temporaryFolder.root.absolutePath)
        referenceManager.addReferenceFactory(referenceFactory)
        try {
            val next = Resource(31, "suite", Vector(), "Suite")
            assertEquals(shouldPromote, installer.upgrade(next, platform))
            assertEquals(if (shouldPromote) "v31" else "conflict", displaced.readText())
            assertEquals(!shouldPromote, incoming.exists())
            assertEquals("v24", preservedPrevious.readText())
            val conflicts = install.listFiles()!!.filter { it.name.startsWith("suite.xml.cc_app-conflict-") }
            if (shouldPromote) {
                assertEquals("conflict", conflicts.single().readText())
            } else {
                assertTrue(conflicts.isEmpty())
            }
        } finally {
            referenceManager.removeReferenceFactory(referenceFactory)
        }
    }

    @Test
    fun preservesInstalledResourceWhenPromotingDownloadedUpdate() {
        val installed = temporaryFolder.newFile("suite.xml").apply { writeText("version-24") }
        val incoming = temporaryFolder.newFile("staged-suite.xml").apply { writeText("version-31") }

        assertTrue(FileSystemUtils.moveAsideConflictAndPromote(incoming, installed))
        assertEquals("version-31", installed.readText())
        assertFalse(incoming.exists())

        val preserved = temporaryFolder.root.listFiles()!!.filter {
            it.name.startsWith("suite.xml.cc_app-conflict-")
        }
        assertEquals(1, preserved.size)
        assertEquals("version-24", preserved.single().readText())
    }

    @Test
    fun refusesMissingIncomingResourceWithoutChangingInstalledFile() {
        val installed = temporaryFolder.newFile("suite.xml").apply { writeText("version-24") }
        val incoming = File(temporaryFolder.root, "missing-suite.xml")

        assertFalse(FileSystemUtils.moveAsideConflictAndPromote(incoming, installed))
        assertEquals("version-24", installed.readText())
    }

    @Test
    fun refusesMissingDestinationWithoutChangingStagedFile() {
        val incoming = temporaryFolder.newFile("staged-suite.xml").apply { writeText("version-31") }
        val installed = File(temporaryFolder.root, "suite.xml")

        assertFalse(FileSystemUtils.moveAsideConflictAndPromote(incoming, installed))
        assertEquals("version-31", incoming.readText())
        assertFalse(installed.exists())
    }

    @Test
    fun restoresOriginalWhenIncomingPromotionFails() {
        val installed = temporaryFolder.newFile("suite.xml").apply { writeText("version-24") }
        val staged = temporaryFolder.newFile("staged-suite.xml").apply { writeText("version-31") }
        val failingSource = object : File(staged.absolutePath) {
            override fun renameTo(dest: File): Boolean = false
        }

        assertFalse(FileSystemUtils.moveAsideConflictAndPromote(failingSource, installed))
        assertEquals("version-24", installed.readText())
        assertEquals("version-31", staged.readText())
    }

    @Test
    fun distinctUpdatesRetainDistinctOriginalCopies() {
        val installed = temporaryFolder.newFile("suite.xml").apply { writeText("version-24") }
        val first = temporaryFolder.newFile("staged-v31.xml").apply { writeText("version-31") }
        val second = temporaryFolder.newFile("staged-v32.xml").apply { writeText("version-32") }

        assertTrue(FileSystemUtils.moveAsideConflictAndPromote(first, installed))
        assertTrue(FileSystemUtils.moveAsideConflictAndPromote(second, installed))
        assertEquals("version-32", installed.readText())
        val backups = temporaryFolder.root.listFiles()!!.filter {
            it.name.startsWith("suite.xml.cc_app-conflict-")
        }
        assertEquals(2, backups.size)
        assertEquals(setOf("version-24", "version-31"), backups.map { it.readText() }.toSet())
    }

    private class StagedInstaller(path: String) :
        FileSystemInstaller(path, "jr://file/install", "jr://file/upgrade") {
        override fun customInstall(
            r: Resource,
            local: Reference,
            upgrade: Boolean,
            platform: AndroidCommCarePlatform,
        ): Int = throw UnsupportedOperationException()

        override fun requiresRuntimeInitialization() = false
    }
}
