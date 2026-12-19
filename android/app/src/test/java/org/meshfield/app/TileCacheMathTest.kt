// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

class TileCacheMathTest {
    @Test
    fun clampZoomRange_keepsCurrentAndDelta() {
        assertEquals(12..14, TileCacheMath.clampZoomRange(12, 2))
        assertEquals(18..19, TileCacheMath.clampZoomRange(18, 3))
        assertEquals(0..2, TileCacheMath.clampZoomRange(-1, 2))
    }

    @Test
    fun formatBytes_humanReadable() {
        assertEquals("512 o", TileCacheMath.formatBytes(512))
        assertTrue(TileCacheMath.formatBytes(50L * 1024 * 1024).contains("Mo"))
    }

    @Test
    fun xyzToTmsY_invertsY() {
        assertEquals(3, TileCacheMath.xyzToTmsY(2, 0))
        assertEquals(0, TileCacheMath.xyzToTmsY(2, 3))
        assertEquals(255, TileCacheMath.xyzToTmsY(8, 0))
    }

    @Test
    fun directorySize_sumsFiles() {
        val dir = File.createTempFile("tiles", "").also {
            it.delete()
            it.mkdirs()
        }
        try {
            File(dir, "a.bin").writeBytes(ByteArray(100))
            File(dir, "sub").mkdirs()
            File(dir, "sub/b.bin").writeBytes(ByteArray(50))
            assertEquals(150L, TileCacheMath.directorySize(dir))
        } finally {
            dir.deleteRecursively()
        }
    }

    @Test
    fun mbtilesRasterUri_threeSlashes() {
        val uri = mbtilesRasterUri("/data/user/0/app/files/mbtiles/plan.mbtiles")
        assertEquals("mbtiles:///data/user/0/app/files/mbtiles/plan.mbtiles", uri)
        assertFalse(uri.startsWith("mbtiles:////"))
        // Ancien bug : "mbtiles:///" + "/data/..." → quatre slashes.
        assertFalse(mbtilesRasterUri("/tmp/x.mbtiles").contains("mbtiles:////"))
    }

    @Test
    fun ignLiveUrls_areGeopfXyzTemplates() {
        val plan = MapLayers.ignLiveUrl(MapLayers.PROVIDER_IGN_PLAN)
        val ortho = MapLayers.ignLiveUrl(MapLayers.PROVIDER_IGN_ORTHO)
        assertTrue(plan.contains("GEOGRAPHICALGRIDSYSTEMS.PLANIGNV2"))
        assertTrue(plan.contains("FORMAT=image/png"))
        assertTrue(plan.contains("TILEROW={y}"))
        assertTrue(plan.contains("TILECOL={x}"))
        assertTrue(ortho.contains("ORTHOIMAGERY.ORTHOPHOTOS"))
        assertTrue(ortho.contains("FORMAT=image/jpeg"))
        assertEquals("map_attr_ign", MapLayers.basemap(MapLayers.PROVIDER_IGN_PLAN).attributionKey)
        assertEquals("map_attr_ign", MapLayers.basemap(MapLayers.PROVIDER_IGN_ORTHO).attributionKey)
        assertEquals("map_source_ign_plan", MapLayers.basemap("ign-plan").labelKey)
        assertEquals("map_source_ign_ortho", MapLayers.basemap("ign-ortho").labelKey)
        assertEquals(MapLayers.PROVIDER_IGN_ORTHO, MapLayers.toggleBasemap(MapLayers.PROVIDER_IGN_PLAN))
        assertEquals(MapLayers.PROVIDER_IGN_PLAN, MapLayers.toggleBasemap(MapLayers.PROVIDER_IGN_ORTHO))
        assertEquals("openfreemap", MapLayers.basemap(MapLayers.PROVIDER_OPENFREEMAP).id)
        assertEquals("vector", MapLayers.basemap(MapLayers.PROVIDER_OPENFREEMAP).type)
        assertEquals("map_attr_openfreemap", MapLayers.basemap("openfreemap").attributionKey)
        assertEquals("map_source_openfreemap", MapLayers.basemap("openfreemap").labelKey)
        assertEquals(R.string.map_attr_openfreemap, MapLayers.attributionRes("openfreemap"))
        assertEquals(R.string.map_source_openfreemap, MapLayers.labelRes("map_source_openfreemap"))
        assertFalse(MapLayers.bulkOk(MapLayers.PROVIDER_OPENFREEMAP))
        assertTrue(MapLayers.OPENFREEMAP_STYLE.contains("/styles/liberty"))
        assertFalse(MapLayers.OPENFREEMAP_STYLE.contains("natural-earth"))
        assertEquals(MapLayers.OPENFREEMAP_STYLE, MapLayers.basemap("openfreemap").url)
        assertEquals("ign-plan", MapLayers.basemap("inconnu").id)
        assertEquals("eox-cloudless", MapLayers.basemap(MapLayers.PROVIDER_EOX).id)
        assertEquals("map_attr_eox", MapLayers.basemap(MapLayers.PROVIDER_EOX).attributionKey)
        assertEquals("map_source_eox", MapLayers.basemap(MapLayers.PROVIDER_EOX).labelKey)
        assertEquals(R.string.map_attr_eox, MapLayers.attributionRes(MapLayers.PROVIDER_EOX))
        assertEquals(R.string.map_attr_ign, MapLayers.attributionRes(MapLayers.PROVIDER_IGN_PLAN))
        assertTrue(MapLayers.bulkOk(MapLayers.PROVIDER_IGN_PLAN))
        assertTrue(MapLayers.bulkOk(MapLayers.PROVIDER_IGN_ORTHO))
        assertFalse(MapLayers.bulkOk(MapLayers.PROVIDER_EOX))
        val eox = MapLayers.ignLiveUrl(MapLayers.PROVIDER_EOX)
        assertTrue(eox.contains("tiles.maps.eox.at"))
        assertTrue(eox.contains("s2cloudless-2020_3857"))
        assertTrue(eox.contains("GoogleMapsCompatible/{z}/{y}/{x}.jpg"))
        assertFalse(eox.contains("openfreemap"))
        assertEquals(
            listOf("ign-plan", "ign-ortho", "eox-cloudless", "openfreemap"),
            MapLayers.catalogIds(),
        )
        assertTrue(MapLayers.httpUserAgent("1.23.0").startsWith("MeshField/1.23.0"))
    }

    @Test
    fun ignFallback_keepsDomAndManualChoice() {
        assertTrue(IgnCoverage.covers(16.24, -61.53))
        assertTrue(IgnCoverage.covers(14.60, -61.07))
        assertTrue(IgnCoverage.covers(4.92, -52.33))
        assertTrue(IgnCoverage.covers(-20.88, 55.45))
        assertTrue(IgnCoverage.covers(-12.78, 45.23))
        assertTrue(IgnCoverage.covers(48.86, 2.35))
        assertEquals("ign-plan", MapLayers.displayedBasemap("ign-plan", 16.24, -61.53))
        assertEquals("ign-ortho", MapLayers.displayedBasemap("ign-ortho", 4.92, -52.33))
        assertEquals("map_attr_ign", MapLayers.basemap(MapLayers.displayedBasemap("ign-plan", -12.78, 45.23)).attributionKey)
        assertFalse(IgnCoverage.covers(52.52, 13.40))
        assertFalse(IgnCoverage.covers(35.68, 139.76))
        assertEquals("eox-cloudless", MapLayers.displayedBasemap("ign-plan", 52.52, 13.40))
        assertEquals("eox-cloudless", MapLayers.displayedBasemap("ign-ortho", 35.68, 139.76))
        assertEquals("map_attr_eox", MapLayers.basemap(MapLayers.displayedBasemap("ign-plan", 52.52, 13.40)).attributionKey)
        assertEquals("openfreemap", MapLayers.displayedBasemap("openfreemap", 52.52, 13.40))
        assertEquals("openfreemap", MapLayers.displayedBasemap("openfreemap", 48.86, 2.35))
        assertEquals("eox-cloudless", MapLayers.displayedBasemap("eox-cloudless", 35.68, 139.76))
    }

    @Test
    fun sharedLru_twoFiles_dropsOldestUntilSumFits() {
        val planBytes = 1004L
        val orthoBytes = 1004L
        val cap = 1500L
        assertTrue(planBytes + orthoBytes > cap)
        assertEquals(0, SharedTileLru.victimIndex(listOf(1.0, 2.0), listOf(planBytes, orthoBytes), cap))
        assertEquals(
            -1,
            SharedTileLru.victimIndex(listOf(null, 2.0), listOf(0L, orthoBytes), cap),
        )
        assertEquals(0, SharedTileLru.victimIndex(listOf(5.0, 5.0), listOf(planBytes, orthoBytes), cap))
    }

    @Test
    fun overlay_underWaypoints_opacityFollowsSlider_twoCoexist() {
        val stack = MapLayers.overlayStack(
            listOf(
                MapOverlaySpec("a", visible = true, opacity = 40),
                MapOverlaySpec("b", visible = true, opacity = 75),
                MapOverlaySpec("c", visible = false, opacity = 10),
            ),
        )
        assertTrue(stack.order.indexOf("overlay-a") < stack.order.indexOf(MapLayers.LAYER_WAYPOINTS))
        assertTrue(stack.order.indexOf("overlay-b") < stack.order.indexOf(MapLayers.LAYER_WAYPOINTS))
        assertFalse(stack.order.contains("overlay-c"))
        assertEquals(2, stack.layers.size)
        assertEquals(0.4f, stack.layers.first { it.id == "overlay-a" }.rasterOpacity, 0.001f)
        assertEquals(0.75f, stack.layers.first { it.id == "overlay-b" }.rasterOpacity, 0.001f)
    }

    @Test
    fun hillshade_underWaypoints_exaggerationFollowsSlider_bulkAllowed() {
        val stack = MapLayers.overlayStack(
            listOf(
                MapOverlaySpec("hillshade", visible = true, opacity = 40, kind = "hillshade"),
                MapOverlaySpec("local", visible = true, opacity = 80),
            ),
        )
        assertTrue(stack.order.indexOf("overlay-hillshade") < stack.order.indexOf(MapLayers.LAYER_WAYPOINTS))
        assertTrue(stack.order.indexOf("overlay-local") < stack.order.indexOf(MapLayers.LAYER_WAYPOINTS))
        val shade = stack.layers.first { it.id == "overlay-hillshade" }
        assertEquals("hillshade", shade.type)
        assertEquals(0.4f, shade.rasterOpacity, 0.001f)
        assertEquals("raster", stack.layers.first { it.id == "overlay-local" }.type)
        assertTrue(MapLayers.terrariumBulkOk())
        assertFalse(MapLayers.bulkOk("eox-cloudless"))
        assertFalse(MapLayers.bulkOk("openfreemap"))
    }
}
