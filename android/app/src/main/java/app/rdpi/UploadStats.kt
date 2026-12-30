package app.rdpi

/** Snapshot since the VPN service started. A manual redial keeps the same TUN. */
internal data class UploadStats(
    val full: Long,
    val dequeued: Long,
    val waitUs: Long,
    val leftOnClose: Long,
    val ackedBytes: Long,
    val retransmitted: Long,
    val tcpSamples: Long,
    val fullUs: Long,
    val currentFullUs: Long,
    val sampledAtMs: Long,
) {
    val averageWaitMs: Double?
        get() = if (dequeued > 0) waitUs.toDouble() / dequeued / 1000.0 else null

    // Both samples belong to one service. A marker never resets the native
    // totals, and an ongoing full interval may predate the marker.
    fun after(start: UploadStats): UploadStats? {
        if (sampledAtMs < start.sampledAtMs) return null
        val elapsedFull = fullUs - start.fullUs
        if (elapsedFull < 0 || full < start.full || dequeued < start.dequeued ||
            waitUs < start.waitUs || leftOnClose < start.leftOnClose ||
            ackedBytes < start.ackedBytes || retransmitted < start.retransmitted ||
            tcpSamples < start.tcpSamples) return null
        return UploadStats(
            full - start.full,
            dequeued - start.dequeued,
            waitUs - start.waitUs,
            leftOnClose - start.leftOnClose,
            ackedBytes - start.ackedBytes,
            retransmitted - start.retransmitted,
            tcpSamples - start.tcpSamples,
            elapsedFull,
            minOf(currentFullUs, elapsedFull),
            sampledAtMs,
        )
    }

    companion object {
        // Same order as android_upload_totals() in src/upload.rs.
        fun since(start: LongArray?, current: LongArray?, sampledAtMs: Long): UploadStats? {
            if (start == null || current == null || start.size != 9 || current.size != 9) return null
            // Only the first eight fields are cumulative. The live interval
            // returns to zero as soon as the first slot becomes available.
            if ((0..7).any { current[it] < start[it] }) return null
            fun delta(i: Int) = current[i] - start[i]
            return UploadStats(
                delta(0), delta(1), delta(2), delta(3), delta(4), delta(5),
                delta(6), delta(7), current[8], sampledAtMs
            )
        }
    }
}
