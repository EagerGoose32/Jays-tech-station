package io.github.eagergoose32.phonekeys

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.RectF
import android.view.HapticFeedbackConstants
import android.view.MotionEvent
import android.view.View
import kotlin.math.abs
import kotlin.math.hypot
import kotlin.math.min
import kotlin.math.roundToInt

/**
 * Laptop-style touchpad.
 *  1 finger move   -> pointer (with acceleration)
 *  1 finger tap    -> left click      (double tap = double click)
 *  tap, then hold + drag -> drag with left button held
 *  2 finger move   -> smooth scroll (natural direction)
 *  2 finger tap    -> right click
 *  3 finger tap    -> middle click
 */
class TouchpadView(ctx: Context, private val link: () -> Link?) : View(ctx) {

    var sensitivity = 1.0f
    private val dp = resources.displayMetrics.density
    private val slop = 8f * dp

    private var downTime = 0L
    private var maxPointers = 0
    private var moved = false
    private var lastX = 0f
    private var lastY = 0f
    private var lastT = 0L
    private var remX = 0f
    private var remY = 0f
    private var travel = 0f

    private var scrollLastX = 0f
    private var scrollLastY = 0f
    private var scrollRemV = 0f
    private var scrollRemH = 0f
    private var scrollTravel = 0f

    private var lastTapUp = 0L
    private var dragging = false

    private val border = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE; strokeWidth = 1.5f * dp; color = 0xFF3A0A0D.toInt()
    }
    private val fill = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = 0xFF0B0B0B.toInt() }
    private val hint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = 0xFF5A5A5A.toInt(); textSize = 13f * dp; textAlign = Paint.Align.CENTER
    }
    private val rect = RectF()

    override fun onDraw(c: Canvas) {
        rect.set(dp, dp, width - dp, height - dp)
        c.drawRoundRect(rect, 18 * dp, 18 * dp, fill)
        c.drawRoundRect(rect, 18 * dp, 18 * dp, if (dragging) border.apply { color = 0xFFE0262F.toInt() }
            else border.apply { color = 0xFF3A0A0D.toInt() })
        val cy = height / 2f
        c.drawText("tap = click · 2 fingers = scroll / right-click", width / 2f, cy, hint)
        c.drawText("tap then hold to drag · 3 finger tap = middle", width / 2f, cy + 20 * dp, hint)
    }

    private fun avgX(e: MotionEvent): Float { var s = 0f; for (i in 0 until e.pointerCount) s += e.getX(i); return s / e.pointerCount }
    private fun avgY(e: MotionEvent): Float { var s = 0f; for (i in 0 until e.pointerCount) s += e.getY(i); return s / e.pointerCount }

    @SuppressLint("ClickableViewAccessibility")
    override fun onTouchEvent(e: MotionEvent): Boolean {
        val l = link()
        when (e.actionMasked) {
            MotionEvent.ACTION_DOWN -> {
                downTime = e.eventTime
                maxPointers = 1
                moved = false
                travel = 0f
                lastX = e.x; lastY = e.y; lastT = e.eventTime
                remX = 0f; remY = 0f
                if (e.eventTime - lastTapUp < 260) {
                    dragging = true
                    l?.button("left", "down")
                    performHapticFeedback(HapticFeedbackConstants.LONG_PRESS)
                    invalidate()
                }
            }
            MotionEvent.ACTION_POINTER_DOWN -> {
                maxPointers = maxOf(maxPointers, e.pointerCount)
                scrollLastX = avgX(e); scrollLastY = avgY(e)
                scrollRemV = 0f; scrollRemH = 0f; scrollTravel = 0f
            }
            MotionEvent.ACTION_MOVE -> {
                if (e.pointerCount == 1 && maxPointers == 1) {
                    val dx = e.x - lastX
                    val dy = e.y - lastY
                    val dt = (e.eventTime - lastT).coerceAtLeast(1)
                    travel += hypot(dx, dy)
                    if (travel > slop) moved = true
                    if (moved) {
                        // dp/ms speed -> gentle acceleration curve
                        val speed = hypot(dx, dy) / dp / dt
                        val accel = 1f + min(speed * 1.6f, 2.6f)
                        val k = 1.25f * sensitivity * accel / dp * 1.6f
                        remX += dx * k; remY += dy * k
                        val ix = remX.toInt(); val iy = remY.toInt()
                        remX -= ix; remY -= iy
                        l?.move(ix, iy)
                    }
                    lastX = e.x; lastY = e.y; lastT = e.eventTime
                } else if (e.pointerCount >= 2) {
                    val ax = avgX(e); val ay = avgY(e)
                    val dx = ax - scrollLastX; val dy = ay - scrollLastY
                    scrollLastX = ax; scrollLastY = ay
                    scrollTravel += hypot(dx, dy)
                    if (scrollTravel > slop) moved = true
                    if (moved) {
                        // 120 hi-res units = one wheel notch every ~18dp of finger travel.
                        // Natural scrolling: content follows the fingers.
                        val unitsPerDp = 120f / 18f * sensitivity
                        scrollRemV += dy / dp * unitsPerDp
                        scrollRemH += -dx / dp * unitsPerDp
                        val v = scrollRemV.roundToInt(); val h = scrollRemH.roundToInt()
                        val vv = if (abs(v) >= 2) v else 0
                        val hh = if (abs(h) >= 2) h else 0
                        scrollRemV -= vv; scrollRemH -= hh
                        l?.scroll(vv, hh)
                    }
                }
            }
            MotionEvent.ACTION_POINTER_UP -> {
                // keep scroll anchored on the remaining fingers
                val remaining = (0 until e.pointerCount).filter { it != e.actionIndex }
                if (remaining.isNotEmpty()) {
                    scrollLastX = remaining.map { e.getX(it) }.average().toFloat()
                    scrollLastY = remaining.map { e.getY(it) }.average().toFloat()
                    lastX = e.getX(remaining[0]); lastY = e.getY(remaining[0])
                }
            }
            MotionEvent.ACTION_UP -> {
                val dur = e.eventTime - downTime
                if (dragging) {
                    dragging = false
                    l?.button("left", "up")
                    lastTapUp = 0
                    invalidate()
                } else if (!moved && dur < 300) {
                    when (maxPointers) {
                        1 -> { l?.button("left"); lastTapUp = e.eventTime }
                        2 -> { l?.button("right"); lastTapUp = 0 }
                        else -> { l?.button("middle"); lastTapUp = 0 }
                    }
                    performHapticFeedback(HapticFeedbackConstants.KEYBOARD_TAP)
                } else {
                    lastTapUp = 0
                }
            }
            MotionEvent.ACTION_CANCEL -> {
                if (dragging) { dragging = false; l?.button("left", "up"); invalidate() }
            }
        }
        return true
    }
}
