// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import org.junit.Assert.assertEquals
import org.junit.Test

class ChatLineTest {
    @Test
    fun labelShowsAuthorAndText() {
        val received = ChatLine(mine = false, who = "6tm2", text = "nord")
        val sent = ChatLine(mine = true, who = "canal 0", text = "reçu")
        assertEquals("← 6tm2  nord", chatLabel(received))
        assertEquals("→ canal 0  reçu", chatLabel(sent))
    }
}
