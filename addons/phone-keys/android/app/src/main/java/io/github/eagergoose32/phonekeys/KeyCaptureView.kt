package io.github.eagergoose32.phonekeys

import android.content.Context
import android.os.Build
import android.text.InputType
import android.view.KeyEvent
import android.view.WindowInsets
import android.view.inputmethod.BaseInputConnection
import android.view.inputmethod.EditorInfo
import android.view.inputmethod.InputConnection
import android.view.inputmethod.InputMethodManager
import android.widget.TextView

/**
 * Invisible-ish view that owns the phone's on-screen keyboard and forwards
 * everything typed to the PC. Handles both "plain key" keyboards and ones
 * that insist on composing words (Gboard / Samsung with predictions).
 */
class KeyCaptureView(
    ctx: Context,
    private val sendText: (String) -> Unit,
    private val sendKey: (String) -> Unit,
) : TextView(ctx) {

    init {
        isFocusable = true
        isFocusableInTouchMode = true
    }

    /** Set by the activity from window insets (Android 11+), or tracked by hand below that. */
    var imeShown = false
        set(v) { field = v; onImeChange?.invoke(v) }
    var onImeChange: ((Boolean) -> Unit)? = null

    override fun onCheckIsTextEditor() = true

    fun toggleKeyboard() = if (imeShown) hideKeyboard() else showKeyboard()

    fun showKeyboard() {
        val imm = context.getSystemService(InputMethodManager::class.java) ?: return
        requestFocus()
        imm.restartInput(this)  // make the keyboard talk to us, not whatever had focus before
        if (Build.VERSION.SDK_INT >= 30) windowInsetsController?.show(WindowInsets.Type.ime())
        imm.showSoftInput(this, 0)  // explicit request: Samsung Keyboard ignores "implicit" ones
        if (Build.VERSION.SDK_INT < 30) imeShown = true
        // some keyboards need a second nudge once focus has settled
        postDelayed({
            if (!imeShown || Build.VERSION.SDK_INT < 30) {
                requestFocus(); imm.showSoftInput(this, 0)
            }
        }, 250)
    }

    fun hideKeyboard() {
        if (Build.VERSION.SDK_INT >= 30) windowInsetsController?.hide(WindowInsets.Type.ime())
        context.getSystemService(InputMethodManager::class.java)?.hideSoftInputFromWindow(windowToken, 0)
        if (Build.VERSION.SDK_INT < 30) imeShown = false
    }

    override fun onCreateInputConnection(out: EditorInfo): InputConnection {
        // "visible password" turns off autocorrect, predictions and auto-capitalize on
        // nearly every keyboard, so each key arrives as it's pressed.
        out.inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD or
            InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
        out.imeOptions = EditorInfo.IME_FLAG_NO_EXTRACT_UI or EditorInfo.IME_FLAG_NO_FULLSCREEN or
            EditorInfo.IME_ACTION_NONE or EditorInfo.IME_FLAG_NO_PERSONALIZED_LEARNING
        out.initialSelStart = 0
        out.initialSelEnd = 0
        return Conn()
    }

    override fun onKeyDown(keyCode: Int, event: KeyEvent): Boolean =
        if (forwardKey(event)) true else super.onKeyDown(keyCode, event)

    /** Hardware keys / IME key events -> PC keys. Returns true if handled. */
    private fun forwardKey(ev: KeyEvent): Boolean {
        if (ev.action != KeyEvent.ACTION_DOWN) return isOurs(ev.keyCode)
        val name = KEYS[ev.keyCode]
        if (name != null) { sendKey(name); return true }
        val ch = ev.unicodeChar
        if (ch != 0 && !Character.isISOControl(ch)) {
            sendText(String(Character.toChars(ch)))
            return true
        }
        return false
    }

    private fun isOurs(code: Int) = KEYS.containsKey(code)

    private inner class Conn : BaseInputConnection(this, false) {
        private var composing = ""

        /** Send only what changed between what the PC has and what the keyboard now wants. */
        private fun replaceComposing(new: String) {
            val common = composing.commonPrefixWith(new).length
            repeat(composing.length - common) { sendKey("BACKSPACE") }
            val added = new.substring(common)
            if (added.isNotEmpty()) sendText(added)
            composing = new
        }

        override fun commitText(text: CharSequence?, newCursorPosition: Int): Boolean {
            replaceComposing(text?.toString() ?: "")
            composing = ""
            return true
        }

        override fun setComposingText(text: CharSequence?, newCursorPosition: Int): Boolean {
            replaceComposing(text?.toString() ?: "")
            return true
        }

        override fun finishComposingText(): Boolean {
            composing = ""
            return true
        }

        override fun deleteSurroundingText(beforeLength: Int, afterLength: Int): Boolean {
            if (composing.isNotEmpty()) {
                replaceComposing(composing.dropLast(beforeLength.coerceAtMost(composing.length)))
                return true
            }
            repeat(beforeLength.coerceIn(0, 64)) { sendKey("BACKSPACE") }
            repeat(afterLength.coerceAtMost(64)) { sendKey("DELETE") }
            return true
        }

        override fun sendKeyEvent(event: KeyEvent): Boolean {
            if (forwardKey(event)) return true
            return super.sendKeyEvent(event)
        }

        override fun performEditorAction(actionCode: Int): Boolean {
            sendKey("ENTER")
            return true
        }

        // Pretend there's always a character before the cursor so keyboards keep
        // sending backspace even though we hold no text ourselves.
        override fun getTextBeforeCursor(n: Int, flags: Int): CharSequence =
            if (composing.isNotEmpty()) composing.takeLast(n) else " "

        override fun getTextAfterCursor(n: Int, flags: Int): CharSequence = ""
    }

    companion object {
        val KEYS = mapOf(
            KeyEvent.KEYCODE_DEL to "BACKSPACE",
            KeyEvent.KEYCODE_FORWARD_DEL to "DELETE",
            KeyEvent.KEYCODE_ENTER to "ENTER",
            KeyEvent.KEYCODE_NUMPAD_ENTER to "ENTER",
            KeyEvent.KEYCODE_TAB to "TAB",
            KeyEvent.KEYCODE_ESCAPE to "ESC",
            KeyEvent.KEYCODE_DPAD_UP to "UP",
            KeyEvent.KEYCODE_DPAD_DOWN to "DOWN",
            KeyEvent.KEYCODE_DPAD_LEFT to "LEFT",
            KeyEvent.KEYCODE_DPAD_RIGHT to "RIGHT",
            KeyEvent.KEYCODE_MOVE_HOME to "HOME",
            KeyEvent.KEYCODE_MOVE_END to "END",
            KeyEvent.KEYCODE_PAGE_UP to "PAGEUP",
            KeyEvent.KEYCODE_PAGE_DOWN to "PAGEDOWN",
            KeyEvent.KEYCODE_INSERT to "INSERT",
        )
    }
}
