package app.rdpi

import android.animation.ValueAnimator
import android.graphics.Paint
import android.os.SystemClock
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.layout.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.*
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.withTransform
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import java.nio.ByteBuffer
import kotlin.math.*

private val ocean = Color(0xff112e28)
private val rim = Color(0xff71b798)

/** Draw all visible land in two batches. No per-point allocations in the frame loop. */
private class Land(bytes: ByteArray) {
    private val source = ByteBuffer.wrap(bytes)
    private val points = Array(bytes.size / 4) {
        Place("", source.short / 100.0, source.short / 100.0).vector()
    }
    private val front = FloatArray(points.size * 2)
    private val edge = FloatArray(points.size * 2)
    private val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        strokeCap = Paint.Cap.ROUND
        color = 0xff81d7ad.toInt()
    }
    fun draw(canvas: android.graphics.Canvas, camera: Projection, centre: Offset, r: Float) {
        var n = 0
        var k = 0
        for (point in points) {
            camera.visible(point) { x, y, depth ->
                val out = if (depth > 0.53) front else edge
                val i = if (out === front) n else k
                out[i] = centre.x + x.toFloat() * r
                out[i + 1] = centre.y + y.toFloat() * r
                if (out === front) n += 2 else k += 2
            }
        }
        paint.alpha = 141
        paint.strokeWidth = r * .014f
        canvas.drawPoints(front, 0, n, paint)
        paint.alpha = 82
        paint.strokeWidth = r * .010f
        canvas.drawPoints(edge, 0, k, paint)
    }
}

@Composable
internal fun OrbitGlobe(route: Route, online: Boolean) {
    val context = LocalContext.current
    val owner = LocalLifecycleOwner.current
    val land by produceState<Land?>(null) {
        value = withContext(Dispatchers.IO) {
            runCatching { context.assets.open("orbit/land.bin").use { Land(it.readBytes()) } }.getOrNull()
        }
    }
    val centre = remember(route) { route.centre }
    var turn by remember(route) { mutableFloatStateOf(0f) }
    var dragging by remember { mutableStateOf(false) }
    var phase by remember(route) { mutableFloatStateOf(0f) }
    LaunchedEffect(owner, route, dragging) {
        if (dragging) return@LaunchedEffect
        owner.lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) {
            if (!ValueAnimator.areAnimatorsEnabled()) return@repeatOnLifecycle
            val start = SystemClock.elapsedRealtime()
            val initialPhase = phase
            while (true) {
                val seconds = (SystemClock.elapsedRealtime() - start) / 1000f
                phase = initialPhase + seconds
                if (seconds > 2f && turn != 0f) turn = if (abs(turn) < .1f) 0f else turn * .94f
                delay(42)
            }
        }
    }
    val pins = remember(route) { route.stops.filterNotNull().distinct().associateWith { it.vector() } }
    val legs = remember(route) { route.legs }
    Canvas(Modifier.fillMaxWidth().aspectRatio(1.42f)
        .semantics { contentDescription = "Карта маршрута. Проведите по горизонтали для вращения" }
        .pointerInput(route) {
            detectHorizontalDragGestures(
                onDragStart = { dragging = true },
                onDragEnd = { dragging = false },
                onDragCancel = { dragging = false }
            ) { _, dx -> turn = (turn - dx * 160f / size.width) % 360f }
        }) {
        val c = center
        val r = size.height * .451f
        // A slow sweep keeps nearby endpoints in view. Dragging allows a full turn.
        val sweep = if (pins.isEmpty()) phase * 4f else sin(phase * .18f) * 28f
        val camera = Projection(centre.lat, centre.lon + sweep + turn)
        drawCircle(Brush.radialGradient(listOf(Color(0xff2a5445), ocean, Color(0xff0a1e1a)),
            c - Offset(.35f * r, .55f * r), 1.65f * r), r)
        land?.draw(drawContext.canvas.nativeCanvas, camera, c, r)
        drawCircle(rim.copy(alpha = .46f), r, style = Stroke(.8.dp.toPx()))
        for (sign in listOf(-1f, 1f)) {
            withTransform({
                rotate(sign * 20f, c)
            }) {
                drawOval(rim.copy(alpha = .26f), c - Offset(1.37f*r,.46f*r),
                    androidx.compose.ui.geometry.Size(2.74f*r,.92f*r), style = Stroke(.7.dp.toPx()))
            }
        }
        val visible = pins.mapValues { (_, v) ->
            val p = camera.project(v)
            if (p.z <= 0) null else c + Offset(p.x.toFloat(), p.y.toFloat()) * r
        }
        val tint = if (online) Lime else Color(0xff9fbbb1)
        val step = (phase / 2.8f) % legs.size.coerceAtLeast(1)
        for ((i, leg) in legs.withIndex()) {
            val a = visible[leg.first] ?: continue
            val b = visible[leg.second] ?: continue
            val delta = b - a
            val span = delta.getDistance()
            if (span < 1f) continue
            val normal = Offset(delta.y, -delta.x) * (1f / span)
            // Project "up" onto the normal. No sudden flip when the endpoints cross in longitude.
            val bend = (a + b) * .5f - normal * (normal.y * controlLift(span, r))
            val arc = Path().apply {
                moveTo(a.x, a.y)
                quadraticTo(bend.x, bend.y, b.x, b.y)
            }
            val width = min(1.5.dp.toPx(), span * .07f)
            drawPath(arc, tint.copy(alpha = .12f), style = Stroke(width * 2.8f))
            drawPath(arc, tint, style = Stroke(width))
            if (online && step.toInt() == i) {
                val t = step - i
                val u = 1f - t
                drawCircle(Color.White, min(2.3.dp.toPx(), span * .075f), a*(u*u) + bend*(2*u*t) + b*(t*t))
            }
        }
        // The client is never projected through the back of the globe. When hidden,
        // point toward it at the rim and keep the hidden route segment suppressed.
        route.client?.let { client ->
            if (visible[client] == null) {
                val p = camera.project(pins.getValue(client))
                val direction = Offset(p.x.toFloat(), p.y.toFloat())
                val length = direction.getDistance()
                val unit = if (length < .001f) Offset(0f, -1f) else direction * (1f / length)
                val point = c + unit * r
                val side = Offset(-unit.y, unit.x) * 5.dp.toPx()
                val base = point - unit * 7.dp.toPx()
                val tip = point + unit * 5.dp.toPx()
                drawPath(Path().apply {
                    moveTo(tip.x, tip.y)
                    lineTo(base.x + side.x, base.y + side.y)
                    lineTo(base.x - side.x, base.y - side.y)
                    close()
                }, Color.White)
            }
        }
        for ((place, pin) in visible) {
            val p = pin ?: continue
            var nearest = Float.POSITIVE_INFINITY
            for ((other, value) in visible) {
                if (other != place && value != null)
                    nearest = min(nearest, (p - value).getDistance())
            }
            val radius = pinRadius(nearest, 6.dp.toPx())
            drawCircle(tint.copy(alpha = .14f), radius*2f, p)
            drawCircle(ocean, radius*1.35f, p)
            drawCircle(tint, radius*1.35f, p, style = Stroke(min(1.dp.toPx(), radius * .26f)))
            drawCircle(if (place == route.client) Color.White else tint, radius*.73f, p)
        }
    }
}
