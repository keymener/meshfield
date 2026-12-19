// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

/**
 * Dispatch RX tactique (règle 8 / O).
 * Nouveau type de trame = entrée dans [TacticalFrame] **et** une méthode ici —
 * pas d’`if` supplémentaire dispersé dans l’UI ou le transport.
 */
interface InboundFrameListener {
    fun onObject(frame: TacticalFrame.Object)
    fun onAck(frame: TacticalFrame.Ack)
    fun onInventory(frame: TacticalFrame.Inventory)
    fun onOffer(frame: TacticalFrame.Offer)
    fun onSync(frame: TacticalFrame.Sync)
    fun onCampaign(frame: TacticalFrame.Campaign)
    fun onNodeStatus(frame: TacticalFrame.NodeStatus)
    fun onTruth(frame: TacticalFrame.Truth)
}

object InboundFrames {
    fun dispatch(frame: TacticalFrame, listener: InboundFrameListener) {
        when (frame) {
            is TacticalFrame.Object -> listener.onObject(frame)
            is TacticalFrame.Ack -> listener.onAck(frame)
            is TacticalFrame.Inventory -> listener.onInventory(frame)
            is TacticalFrame.Offer -> listener.onOffer(frame)
            is TacticalFrame.Sync -> listener.onSync(frame)
            is TacticalFrame.Campaign -> listener.onCampaign(frame)
            is TacticalFrame.NodeStatus -> listener.onNodeStatus(frame)
            is TacticalFrame.Truth -> listener.onTruth(frame)
        }
    }
}
