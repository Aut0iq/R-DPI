package app.rdpi

import android.app.PendingIntent
import android.content.Intent
import android.net.VpnService
import android.os.Build
import android.service.quicksettings.Tile
import android.service.quicksettings.TileService
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch

// Quick settings toggle: tap connects with the stored profile (which already
// carries the last chosen transport) or disconnects; long-press is handled by
// the system and opens MainActivity through its QS_TILE_PREFERENCES filter.
class RdpiTileService : TileService() {
    private var listening: Job? = null

    override fun onStartListening() {
        refresh(TunnelService.state.value)
        listening = CoroutineScope(Dispatchers.Main).launch {
            TunnelService.state.collect { refresh(it) }
        }
    }

    override fun onStopListening() {
        listening?.cancel()
        listening = null
    }

    private fun refresh(status: TunnelState) {
        val tile = qsTile ?: return
        tile.state = if (status.active) Tile.STATE_ACTIVE else Tile.STATE_INACTIVE
        if (Build.VERSION.SDK_INT >= 29) tile.subtitle = status.label
        tile.updateTile()
    }

    override fun onClick() {
        if (TunnelService.state.value.active) {
            startService(Intent(this, TunnelService::class.java).setAction(TunnelService.STOP))
            return
        }
        // The system VPN consent dialog cannot be shown over the shade, so the
        // first ever connection and the no-profile case go through the app.
        if (Vault(this).profile() == null || VpnService.prepare(this) != null) {
            openApp()
            return
        }
        val service = Intent(this, TunnelService::class.java)
        if (Build.VERSION.SDK_INT >= 26) startForegroundService(service) else startService(service)
    }

    private fun openApp() {
        val intent = Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        if (Build.VERSION.SDK_INT >= 34) {
            startActivityAndCollapse(
                PendingIntent.getActivity(this, 0, intent, PendingIntent.FLAG_IMMUTABLE)
            )
        } else {
            @Suppress("DEPRECATION") startActivityAndCollapse(intent)
        }
    }
}
