// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Les erreurs du codec tactique portent un code canonique ([TacticalCodec.TacticalError.key])
 * que l'UI traduit via [I18n.tacticalErrorLabel] — jamais de mots de langue dans le codec.
 * Ce test verrouille les codes sur les chemins d'erreur publiques du codec.
 */
class TacticalErrorKeyTest {

    private fun expectKey(key: String, block: () -> ByteArray) {
        try {
            block()
            throw AssertionError("TacticalError attendue (key=$key) mais aucune levée")
        } catch (error: TacticalCodec.TacticalError) {
            assertEquals(key, error.key)
            assertTrue("message de log non vide pour $key", error.message?.isNotBlank() == true)
        }
    }

    @Test
    fun waypointErrorsCarryCanonicalKeys() {
        expectKey("icon_range") { TacticalCodec.encodeWaypoint(1, 48.0, 2.0, 300) }
        expectKey("id_range") { TacticalCodec.encodeWaypoint(70_000, 48.0, 2.0, 1) }
        expectKey("coord_range") { TacticalCodec.encodeWaypoint(1, 91.0, 2.0, 1) }
    }

    @Test
    fun polygonErrorsCarryCanonicalKeys() {
        expectKey("zone_min_vertices") {
            TacticalCodec.encodePolygon(1, listOf(LatLon(48.0, 2.0)))
        }
        val tooMany = (0 until TacticalCodec.MAX_VERTICES + 1).map { LatLon(48.0 + it * 1e-5, 2.0) }
        expectKey("zone_too_large") { TacticalCodec.encodePolygon(1, tooMany) }
    }

    @Test
    fun routeErrorsCarryCanonicalKeys() {
        expectKey("route_min_steps") {
            TacticalCodec.encodeRoute(1, listOf(LatLon(48.0, 2.0)))
        }
        val tooMany = (0 until TacticalCodec.MAX_VERTICES + 1).map { LatLon(48.0 + it * 1e-5, 2.0) }
        expectKey("route_too_long") { TacticalCodec.encodeRoute(1, tooMany) }
    }

    @Test
    fun campaignAndTelemetryErrorsCarryCanonicalKeys() {
        expectKey("campaign_id") { TacticalCodec.encodeCampaign("pas-un-uuid", "Campagne") }
        expectKey("telemetry_empty") { TacticalCodec.encodeNodeStatus() }
    }

    @Test
    fun objectErrorsCarryCanonicalKeys() {
        expectKey("point_no_coord") {
            TacticalCodec.encodeObject("waypoint", 1, 1, emptyList())
        }
        expectKey("unknown_type") {
            TacticalCodec.encodeRecord("bogus", 1, 1, listOf(LatLon(48.0, 2.0)), "", "", "", 0L, 0L, false)
        }
    }

    @Test
    fun defaultKeyStaysEmptyForLegacyCallSites() {
        val legacy = TacticalCodec.TacticalError("message libre")
        assertEquals("", legacy.key)
    }
}
