// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import java.io.File
import javax.xml.parsers.DocumentBuilderFactory
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.w3c.dom.Element

/**
 * Parité des catalogues i18n : values/ (repli FR) et values-en/ doivent déclarer
 * exactement les mêmes ressources, avec les mêmes arguments positionnels (%1$s…)
 * et une structure de pluriels compatible. Test JVM pur (JDK XML), sans dépendance.
 */
class I18nResourcesTest {

    private data class Catalogue(
        val strings: Map<String, String>,
        val plurals: Map<String, Map<String, String>>,
    )

    private fun resFile(relative: String): File {
        val candidates = listOf(
            File(relative),
            File("app", relative),
            File("../app", relative),
        )
        return candidates.firstOrNull { it.isFile }
            ?: throw IllegalStateException("Ressource introuvable : $relative (cwd=${File(".").absolutePath})")
    }

    private fun parse(relative: String): Catalogue {
        val doc = DocumentBuilderFactory.newInstance()
            .newDocumentBuilder()
            .parse(resFile(relative))
        val root = doc.documentElement
        val strings = LinkedHashMap<String, String>()
        val plurals = LinkedHashMap<String, Map<String, String>>()
        val children = root.childNodes
        for (i in 0 until children.length) {
            val node = children.item(i) as? Element ?: continue
            when (node.tagName) {
                "string" -> strings[node.getAttribute("name")] = node.textContent
                "plurals" -> {
                    val items = LinkedHashMap<String, String>()
                    val itemNodes = node.childNodes
                    for (j in 0 until itemNodes.length) {
                        val item = itemNodes.item(j) as? Element ?: continue
                        if (item.tagName == "item") {
                            items[item.getAttribute("quantity")] = item.textContent
                        }
                    }
                    plurals[node.getAttribute("name")] = items
                }
            }
        }
        return Catalogue(strings, plurals)
    }

    private fun formatArgs(text: String): Set<String> =
        Regex("%\\d+\\$[a-zA-Z]").findAll(text).map { it.value }.toSet()

    @Test
    fun cataloguesDeclareExactlyTheSameResources() {
        val fr = parse("src/main/res/values/strings.xml")
        val en = parse("src/main/res/values-en/strings.xml")
        assertEquals("clés string FR/EN divergentes",
            fr.strings.keys.sorted(), en.strings.keys.sorted())
        assertEquals("clés plurals FR/EN divergentes",
            fr.plurals.keys.sorted(), en.plurals.keys.sorted())
        assertTrue("catalogue FR vide ?", fr.strings.isNotEmpty())
    }

    @Test
    fun positionalFormatArgsMatchAcrossCatalogues() {
        val fr = parse("src/main/res/values/strings.xml")
        val en = parse("src/main/res/values-en/strings.xml")
        for ((name, text) in fr.strings) {
            val other = en.strings[name] ?: continue
            assertEquals("arguments de format divergents pour $name",
                formatArgs(text), formatArgs(other))
        }
        for ((name, items) in fr.plurals) {
            val otherItems = en.plurals[name] ?: continue
            assertEquals("quantités de pluriel divergentes pour $name",
                items.keys.sorted(), otherItems.keys.sorted())
            for ((qty, text) in items) {
                val other = otherItems[qty] ?: continue
                assertEquals("arguments de pluriel divergents pour $name/$qty",
                    formatArgs(text), formatArgs(other))
            }
        }
    }

    @Test
    fun noDuplicateResourceNames() {
        for (relative in listOf("src/main/res/values/strings.xml", "src/main/res/values-en/strings.xml")) {
            val doc = DocumentBuilderFactory.newInstance()
                .newDocumentBuilder()
                .parse(resFile(relative))
            val seen = HashSet<String>()
            val children = doc.documentElement.childNodes
            for (i in 0 until children.length) {
                val node = children.item(i) as? Element ?: continue
                if (node.tagName == "string" || node.tagName == "plurals") {
                    val name = node.getAttribute("name")
                    assertTrue("ressource dupliquée $name dans $relative", seen.add(name))
                }
            }
        }
    }

    @Test
    fun defaultCampaignNamesAreLocaleIndependent() {
        assertTrue(I18n.isDefaultCampaignName("Campagne 1", "Campaign 1"))
        assertTrue(I18n.isDefaultCampaignName("Campaign 1", "Campagne 1"))
        assertTrue(I18n.isDefaultCampaignName(SyncCodes.CAMPAIGN_DEFAULT, "Campaign 1"))
        assertTrue(I18n.isDefaultCampaignName(null, "Campaign 1"))
        assertFalse(I18n.isDefaultCampaignName("Mission Alpha", "Campaign 1"))
    }
}
