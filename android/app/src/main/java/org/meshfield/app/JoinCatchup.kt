// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

/**
 * Rejoindre une campagne : une annonce, puis la récupération, un paquet à la fois.
 * [onAccept] ne lance pas le sync dans le même geste que l'annonce.
 * Si le quota bloque, le résultat est `deferred` : rien n'est prétendu lancé.
 */
class JoinCatchup {
    var announcePending: Boolean = false
        private set
    var recoverPending: Boolean = false
        private set

    fun clear() {
        announcePending = false
        recoverPending = false
    }

    fun onAccept(linked: Boolean, canEmit: Boolean): String {
        announcePending = true
        recoverPending = true
        if (!linked) return "offline"
        if (!canEmit) return "deferred"
        announcePending = false
        return "announced"
    }

    /** Un seul pas : `announce`, `recover`, ou null si le quota bloque. */
    fun takeNext(canEmit: Boolean): String? {
        if (!canEmit) return null
        if (announcePending) {
            announcePending = false
            return "announce"
        }
        if (recoverPending) {
            recoverPending = false
            return "recover"
        }
        return null
    }

    fun reopenAnnounce() {
        announcePending = true
    }

    fun deferRecover() {
        recoverPending = true
    }

    fun noteRecoverSent() {
        recoverPending = false
    }

    companion object {
        /** Clé logique : lancé seulement si le sync_req est parti. */
        fun recoveryNotice(sent: Boolean, blocked: String): String {
            if (sent) return "notice_recover_started"
            return blocked.ifBlank { "notice_quota_deferred" }
        }
    }
}
