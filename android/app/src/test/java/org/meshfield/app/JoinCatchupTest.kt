// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class JoinCatchupTest {
    @Test
    fun acceptArmsRecoverWithoutABurst() {
        val step = JoinCatchup()
        assertEquals("announced", step.onAccept(linked = true, canEmit = true))
        assertFalse(step.announcePending)
        assertTrue(step.recoverPending)
        assertEquals("recover", step.takeNext(canEmit = true))
        assertNull(step.takeNext(canEmit = true))
        assertEquals(
            "notice_recover_started",
            JoinCatchup.recoveryNotice(sent = true, blocked = "notice_quota_deferred"),
        )
    }

    @Test
    fun acceptSaysDeferredWhenQuotaBlocks() {
        val step = JoinCatchup()
        assertEquals("deferred", step.onAccept(linked = true, canEmit = false))
        assertEquals(
            "notice_quota_deferred",
            JoinCatchup.recoveryNotice(sent = false, blocked = "notice_quota_deferred"),
        )
        assertNull(step.takeNext(canEmit = false))
        assertTrue(step.announcePending)
        assertEquals("announce", step.takeNext(canEmit = true))
        assertEquals("recover", step.takeNext(canEmit = true))
        assertNull(step.takeNext(canEmit = true))
    }

    @Test
    fun acceptOfflineDoesNotClaimStarted() {
        val step = JoinCatchup()
        assertEquals("offline", step.onAccept(linked = false, canEmit = true))
        assertFalse(
            JoinCatchup.recoveryNotice(sent = false, blocked = "notice_duty_cycle_hold")
                == "notice_recover_started",
        )
        step.clear()
        assertNull(step.takeNext(canEmit = true))
    }
}
