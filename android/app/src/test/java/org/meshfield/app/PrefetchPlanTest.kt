// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class PrefetchPlanTest {
    @Test
    fun sharedCapAndLiveHostLimit() {
        assertEquals(2000, MapLayers.MAX_PREFETCH_TILES)
        assertEquals(2, MapLayers.LIVE_HOST_CONCURRENCY)
        assertFalse(MapLayers.limitsLiveHost("data.geopf.fr"))
        assertTrue(MapLayers.limitsLiveHost("tiles.maps.eox.at"))
        assertTrue(MapLayers.limitsLiveHost("tiles.openfreemap.org"))
        assertTrue(MapLayers.limitsLiveHost("s3.amazonaws.com"))
    }

    @Test
    fun targetsVisibleBasemapAndCheckedOverlays() {
        val overlays = listOf(
            MapOverlaySpec("contours", visible = true, opacity = 100),
            MapOverlaySpec("hidden", visible = false, opacity = 100),
        )
        val plan = MapLayers.prefetchTargets("ign-plan", overlays, hillshadeVisible = true, externalBasemap = false)
        assertEquals(listOf("ign-plan", "terrarium"), plan.network)
        assertEquals(listOf("contours"), plan.local)
        assertFalse(plan.network.contains("eox-cloudless"))
        assertFalse(plan.network.contains("openfreemap"))
        val ortho = MapLayers.prefetchTargets("ign-ortho", emptyList(), false, false)
        assertEquals(listOf("ign-ortho"), ortho.network)
        val eox = MapLayers.prefetchTargets("eox-cloudless", overlays, false, false)
        assertTrue(eox.network.isEmpty())
        assertEquals(listOf("contours"), eox.local)
        val street = MapLayers.prefetchTargets("openfreemap", overlays, true, false)
        assertEquals(listOf("terrarium"), street.network)
        assertFalse(street.network.contains("openfreemap"))
        val kept = MapLayers.prefetchTargets("ign-plan", overlays, false, true)
        assertTrue(kept.network.isEmpty())
    }

    @Test
    fun cacheStateForActiveLayers() {
        assertEquals("map_cache_live", MapLayers.activeCacheKey(listOf(CacheLayer("live", 0))))
        assertEquals("map_cache_ready", MapLayers.activeCacheKey(listOf(CacheLayer("local", 40))))
        assertEquals(
            "map_cache_ready",
            MapLayers.activeCacheKey(listOf(CacheLayer("prefetch", 10, liveFills = true))),
        )
        assertEquals(
            "map_cache_partial",
            MapLayers.activeCacheKey(listOf(CacheLayer("prefetch", 10, liveFills = false))),
        )
        assertEquals(
            "map_cache_live",
            MapLayers.activeCacheKey(listOf(CacheLayer("prefetch", 0, liveFills = false))),
        )
        assertEquals(
            "map_cache_partial",
            MapLayers.activeCacheKey(
                listOf(CacheLayer("live", 0), CacheLayer("local", 8)),
            ),
        )
        assertEquals("live", MapLayers.basemapCacheKind("eox-cloudless"))
        assertEquals("live", MapLayers.basemapCacheKind("openfreemap"))
        assertEquals("prefetch", MapLayers.basemapCacheKind("ign-ortho"))
        assertFalse(MapLayers.bulkOk("eox-cloudless"))
        assertFalse(MapLayers.bulkOk("openfreemap"))
        assertTrue(MapLayers.bulkOk("ign-plan"))
        assertTrue(MapLayers.terrariumBulkOk())
    }
}
