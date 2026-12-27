// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Tactical codec errors carry a canonical code ([TacticalCodec.TacticalError.key])
 * that the UI translates via [I18n.tacticalErrorLabel] — never language words in the codec.
 * This test locks the codes on the public error paths of the v2 codec.
 */
class TacticalErrorKeyTest {

    private val uuid = "0000000000000001"

    private fun expectKey(key: String, block: () -> ByteArray) {
        try {
            block()
            throw AssertionError("TacticalError expected (key=$key) but none raised")
        } catch (error: TacticalCodec.TacticalError) {
            assertEquals(key, error.key)
            assertTrue("log message not blank for $key", error.message?.isNotBlank() == true)
        }
    }

    private fun record(
        kind: String = "waypoint",
        id: Int = 1,
        points: List<LatLon> = listOf(LatLon(48.0, 2.0)),
        uuid: String = this.uuid,
    ) = TacticalCodec.encodeRecord(kind, id, 1, points, "", "", uuid, 0L, 0L, false)

    @Test
    fun recordErrorsCarryCanonicalKeys() {
        expectKey("id_range") { record(id = 0x1000000) }
        expectKey("coord_range") { record(points = listOf(LatLon(91.0, 2.0))) }
        expectKey("geometry_incomplete") { record(points = emptyList()) }
        expectKey("geometry_incomplete") { record(kind = "polygon", points = listOf(LatLon(48.0, 2.0))) }
        expectKey("unknown_type") { record(kind = "bogus") }
        expectKey("uuid_unreadable") { record(uuid = "") }
        val tooMany = (0 until TacticalCodec.MAX_RECORD_POINTS + 1).map { LatLon(48.0 + it * 1e-5, 2.0) }
        expectKey("too_many_points") { record(kind = "polygon", points = tooMany) }
    }

    @Test
    fun campaignAndTelemetryErrorsCarryCanonicalKeys() {
        expectKey("campaign_id") { TacticalCodec.encodeCampaign("pas-un-uuid", "Campagne") }
        expectKey("telemetry_empty") { TacticalCodec.encodeNodeStatus() }
    }

    @Test
    fun defaultKeyStaysEmptyForLegacyCallSites() {
        val legacy = TacticalCodec.TacticalError("message libre")
        assertEquals("", legacy.key)
    }
}
