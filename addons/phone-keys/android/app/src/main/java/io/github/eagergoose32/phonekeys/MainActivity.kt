package io.github.eagergoose32.phonekeys

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.bluetooth.BluetoothClass
import android.bluetooth.BluetoothManager
import android.content.ClipboardManager
import android.content.SharedPreferences
import android.content.pm.PackageManager
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.text.InputFilter
import android.text.InputType
import android.view.Gravity
import android.view.HapticFeedbackConstants
import android.view.KeyEvent
import android.view.MotionEvent
import android.view.View
import android.view.ViewGroup
import android.view.WindowInsets
import android.view.WindowManager
import android.widget.AdapterView
import android.widget.ArrayAdapter
import android.widget.Button
import android.widget.EditText
import android.widget.HorizontalScrollView
import android.widget.LinearLayout
import android.widget.SeekBar
import android.widget.Spinner
import android.widget.Switch
import android.widget.TextView
import android.widget.Toast

class MainActivity : Activity() {

    private val RED = 0xFFE0262F.toInt()
    private val DIM_RED = 0xFF3A0A0D.toInt()
    private val KEY_BG = 0xFF141414.toInt()
    private val KEY_EDGE = 0xFF262626.toInt()
    private val TXT = 0xFFEDEDED.toInt()
    private val MUTED = 0xFF8A8A8A.toInt()

    private lateinit var prefs: SharedPreferences
    private lateinit var link: Link
    private val ui = Handler(Looper.getMainLooper())

    private lateinit var status: TextView
    private lateinit var panel: LinearLayout
    private lateinit var modeButtons: Map<Mode, Button>
    private lateinit var btRow: LinearLayout
    private lateinit var btSpinner: Spinner
    private lateinit var wifiRow: LinearLayout
    private lateinit var hostField: EditText
    private lateinit var usbHint: TextView
    private lateinit var pinField: EditText
    private lateinit var connectBtn: Button
    private lateinit var touchpad: TouchpadView
    private lateinit var keyCapture: KeyCaptureView

    private var mode = Mode.BLUETOOTH
    private var btDevices: List<Pair<String, String>> = emptyList() // name, address
    private var wantConnected = false
    private var started = false
    private var lastTarget: Target? = null
    private var retryDelay = 1500L
    private var retries = 0
    private var pausedInBackground = false

    private var retryPending = false
    private val retry = Runnable { retryPending = false; lastTarget?.let { if (wantConnected) link.connect(it) } }
    private fun cancelRetry() { ui.removeCallbacks(retry); retryPending = false }

    /** Leaving the app for a minute (e.g. to answer a message) keeps the link up. */
    private val backgroundDisconnect = Runnable {
        if (!started && link.state != State.DISCONNECTED) {
            pausedInBackground = wantConnected
            wantConnected = false
            cancelRetry()
            link.disconnect()
        }
    }

    // modifiers: 0 off, 1 one-shot, 2 locked
    private val mods = linkedMapOf("CTRL" to 0, "ALT" to 0, "SUPER" to 0, "SHIFT" to 0)
    private val modButtons = mutableMapOf<String, Button>()

    private val dp get() = resources.displayMetrics.density
    private fun Int.dp() = (this * dp).toInt()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        prefs = getSharedPreferences("phonekeys", MODE_PRIVATE)
        mode = runCatching { Mode.valueOf(prefs.getString("mode", "BLUETOOTH")!!) }.getOrDefault(Mode.BLUETOOTH)
        link = Link(applicationContext) { s, msg -> ui.post { onLinkState(s, msg) } }
        setContentView(buildUi())
        selectMode(mode)
        onLinkState(State.DISCONNECTED, "")
    }

    override fun onStart() {
        super.onStart()
        started = true
        ui.removeCallbacks(backgroundDisconnect)
        val resume = pausedInBackground || prefs.getBoolean("auto", false)
        pausedInBackground = false
        if (link.state == State.DISCONNECTED && resume && pinField.text.length == 6) doConnect()
    }

    override fun onStop() {
        super.onStop()
        started = false
        prefs.edit().putBoolean("auto", wantConnected || link.state != State.DISCONNECTED).apply()
        // don't hold the PC's input open forever in the background, but allow a quick app switch
        ui.postDelayed(backgroundDisconnect, 60_000)
    }

    override fun onDestroy() {
        ui.removeCallbacksAndMessages(null)
        link.disconnect()
        super.onDestroy()
    }

    /** Phone volume buttons -> PC volume while connected (toggle in ⚙). */
    override fun dispatchKeyEvent(e: KeyEvent): Boolean {
        val vol = e.keyCode == KeyEvent.KEYCODE_VOLUME_UP || e.keyCode == KeyEvent.KEYCODE_VOLUME_DOWN
        if (vol && link.state == State.CONNECTED && prefs.getBoolean("volkeys", true)) {
            if (e.action == KeyEvent.ACTION_DOWN) {
                link.media(if (e.keyCode == KeyEvent.KEYCODE_VOLUME_UP) "VOLUMEUP" else "VOLUMEDOWN")
            }
            return true
        }
        return super.dispatchKeyEvent(e)
    }

    // ------------------------------------------------------------------ UI

    private fun bg(color: Int, edge: Int = KEY_EDGE, radius: Float = 12f) = GradientDrawable().apply {
        setColor(color); cornerRadius = radius * dp; setStroke(1.dp().coerceAtLeast(1), edge)
    }

    private fun keyButton(label: String, textSize: Float = 15f): Button = Button(this).apply {
        text = label
        isAllCaps = false
        setTextColor(TXT)
        this.textSize = textSize
        background = bg(KEY_BG)
        stateListAnimator = null
        minWidth = 0; minimumWidth = 0
        minHeight = 0; minimumHeight = 0
        setPadding(14.dp(), 0, 14.dp(), 0)
    }

    private fun lp(w: Int, h: Int, weight: Float = 0f, margin: Int = 3) =
        LinearLayout.LayoutParams(w, h, weight).apply { setMargins(margin.dp(), margin.dp(), margin.dp(), margin.dp()) }

    private fun row() = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL }

    private fun label(t: String) = TextView(this).apply { text = t; setTextColor(MUTED); textSize = 13f }

    private fun field(hint: String) = EditText(this).apply {
        this.hint = hint
        setHintTextColor(0xFF555555.toInt())
        setTextColor(TXT)
        textSize = 16f
        background = bg(0xFF0E0E0E.toInt())
        setPadding(12.dp(), 10.dp(), 12.dp(), 10.dp())
        isSingleLine = true
    }

    @SuppressLint("ClickableViewAccessibility")
    private fun buildUi(): View {
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(Color.BLACK)
            // park focus here so the PIN/host fields don't grab it
            isFocusable = true
            isFocusableInTouchMode = true
            descendantFocusability = ViewGroup.FOCUS_BEFORE_DESCENDANTS
        }
        // edge-to-edge (targetSdk 35): pad for status/nav bars and the keyboard ourselves
        root.setOnApplyWindowInsetsListener { v, insets ->
            if (Build.VERSION.SDK_INT >= 30) {
                val i = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.ime())
                v.setPadding(i.left + 8.dp(), i.top + 6.dp(), i.right + 8.dp(), i.bottom + 6.dp())
                val ime = insets.isVisible(WindowInsets.Type.ime())
                if (::keyCapture.isInitialized && keyCapture.imeShown != ime) keyCapture.imeShown = ime
                WindowInsets.CONSUMED
            } else {
                @Suppress("DEPRECATION")
                v.setPadding(insets.systemWindowInsetLeft + 8.dp(), insets.systemWindowInsetTop + 6.dp(),
                    insets.systemWindowInsetRight + 8.dp(), insets.systemWindowInsetBottom + 6.dp())
                @Suppress("DEPRECATION")
                insets.consumeSystemWindowInsets()
            }
        }

        // header
        val header = row()
        header.addView(TextView(this).apply {
            text = "PHONE KEYS"; setTextColor(RED); textSize = 17f
            typeface = Typeface.create("sans-serif-condensed", Typeface.BOLD); letterSpacing = 0.08f
        }, lp(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        status = TextView(this).apply { textSize = 13f; setTextColor(MUTED); gravity = Gravity.END }
        header.addView(status, lp(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT))
        header.addView(keyButton("⚙", 18f).apply {
            setOnClickListener { panel.visibility = if (panel.visibility == View.VISIBLE) View.GONE else View.VISIBLE }
        }, lp(44.dp(), 40.dp()))
        root.addView(header)

        // connection panel
        panel = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = bg(0xFF080808.toInt(), DIM_RED, 14f)
            setPadding(10.dp(), 10.dp(), 10.dp(), 10.dp())
        }
        val modes = row()
        modeButtons = mapOf(Mode.BLUETOOTH to "Bluetooth", Mode.USB to "USB", Mode.WIFI to "Private Wi-Fi")
            .mapValues { (m, t) ->
                keyButton(t, 14f).also { b ->
                    b.setOnClickListener { selectMode(m) }
                    modes.addView(b, lp(0, 42.dp(), 1f))
                }
            }
        panel.addView(modes)

        btRow = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        btRow.addView(label("PC (pair it in phone Bluetooth settings first)"))
        val btLine = row()
        btSpinner = Spinner(this, Spinner.MODE_DROPDOWN).apply { background = bg(0xFF0E0E0E.toInt()) }
        btSpinner.onItemSelectedListener = object : AdapterView.OnItemSelectedListener {
            override fun onItemSelected(p: AdapterView<*>?, v: View?, pos: Int, id: Long) {
                btDevices.getOrNull(pos)?.let { prefs.edit().putString("bt", it.second).apply() }
                (v as? TextView)?.setTextColor(TXT)
            }
            override fun onNothingSelected(p: AdapterView<*>?) {}
        }
        btLine.addView(btSpinner, lp(0, 44.dp(), 1f))
        btLine.addView(keyButton("↻").apply { setOnClickListener { loadBonded() } }, lp(48.dp(), 44.dp()))
        btRow.addView(btLine)
        panel.addView(btRow)

        wifiRow = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        wifiRow.addView(label("Join your PC's hotspot on the phone (Tech Station: Wi-Fi > Hotspot > QR code), then:"))
        hostField = field("PC address").apply {
            setText(prefs.getString("host", "10.42.0.1"))
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI
        }
        wifiRow.addView(hostField, lp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
        panel.addView(wifiRow)

        usbHint = label("Plug the phone into the PC with USB debugging on and allow the prompt. " +
            "The receiver sets up the tunnel by itself.")
        panel.addView(usbHint, lp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))

        val pinLine = row()
        pinField = field("PIN (shown in Tech Station, or: phonekeys pin)").apply {
            inputType = InputType.TYPE_CLASS_NUMBER or InputType.TYPE_NUMBER_VARIATION_PASSWORD
            filters = arrayOf(InputFilter.LengthFilter(6))
            setText(prefs.getString("pin", ""))
        }
        pinLine.addView(pinField, lp(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        connectBtn = keyButton("Connect", 15f).apply { setOnClickListener { toggleConnect() } }
        pinLine.addView(connectBtn, lp(120.dp(), 48.dp()))
        panel.addView(pinLine)

        val sensLine = row()
        sensLine.addView(label("Pointer speed"), lp(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT))
        val sens = SeekBar(this).apply {
            max = 30
            progress = prefs.getInt("sens", 10)
            setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
                override fun onProgressChanged(s: SeekBar?, p: Int, fromUser: Boolean) {
                    touchpad.sensitivity = 0.3f + p / 10f * 0.7f
                    prefs.edit().putInt("sens", p).apply()
                }
                override fun onStartTrackingTouch(s: SeekBar?) {}
                override fun onStopTrackingTouch(s: SeekBar?) {}
            })
        }
        sensLine.addView(sens, lp(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        panel.addView(sensLine)
        panel.addView(Switch(this).apply {
            text = "Phone volume buttons control the PC"
            setTextColor(MUTED); textSize = 13f
            isChecked = prefs.getBoolean("volkeys", true)
            setOnCheckedChangeListener { _, on -> prefs.edit().putBoolean("volkeys", on).apply() }
        }, lp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
        root.addView(panel, lp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))

        // touchpad
        touchpad = TouchpadView(this) { link.takeIf { it.state == State.CONNECTED } }
        touchpad.sensitivity = 0.3f + prefs.getInt("sens", 10) / 10f * 0.7f
        root.addView(touchpad, lp(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f))

        // mouse buttons
        val mouse = row()
        listOf("left" to "L", "middle" to "•", "right" to "R").forEach { (b, t) ->
            mouse.addView(keyButton(t).apply {
                setOnTouchListener { v, e ->
                    when (e.actionMasked) {
                        MotionEvent.ACTION_DOWN -> {
                            link.button(b, "down"); v.isPressed = true
                            v.performHapticFeedback(HapticFeedbackConstants.KEYBOARD_TAP)
                        }
                        MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> { link.button(b, "up"); v.isPressed = false }
                    }
                    true
                }
            }, lp(0, 50.dp(), if (b == "middle") 0.5f else 1f))
        }
        root.addView(mouse)

        // special keys + modifiers
        val keysScroll = HorizontalScrollView(this).apply { isHorizontalScrollBarEnabled = false }
        val keys = row()
        keys.addView(specialKey("Esc", "ESC"), lp(ViewGroup.LayoutParams.WRAP_CONTENT, 46.dp()))
        keys.addView(specialKey("Tab", "TAB"), lp(ViewGroup.LayoutParams.WRAP_CONTENT, 46.dp()))
        mods.keys.forEach { m ->
            val b = keyButton(when (m) { "SUPER" -> "❖ Super"; "CTRL" -> "Ctrl"; "ALT" -> "Alt"; else -> "⇧ Shift" })
            b.setOnClickListener {
                mods[m] = if (mods[m] == 0) 1 else 0
                paintMods()
            }
            b.setOnLongClickListener {
                mods[m] = 2; paintMods(); b.performHapticFeedback(HapticFeedbackConstants.LONG_PRESS); true
            }
            modButtons[m] = b
            keys.addView(b, lp(ViewGroup.LayoutParams.WRAP_CONTENT, 46.dp()))
        }
        listOf("←" to "LEFT", "↑" to "UP", "↓" to "DOWN", "→" to "RIGHT", "Home" to "HOME", "End" to "END",
            "PgUp" to "PAGEUP", "PgDn" to "PAGEDOWN", "Del" to "DELETE", "⌫" to "BACKSPACE", "↵" to "ENTER",
            "Ins" to "INSERT").forEach { (t, k) -> keys.addView(specialKey(t, k), lp(ViewGroup.LayoutParams.WRAP_CONTENT, 46.dp())) }
        (1..12).forEach { keys.addView(specialKey("F$it", "F$it"), lp(ViewGroup.LayoutParams.WRAP_CONTENT, 46.dp())) }
        keysScroll.addView(keys)
        root.addView(keysScroll)

        // media
        val media = row()
        listOf("⏮" to "PREVIOUSSONG", "⏯" to "PLAYPAUSE", "⏭" to "NEXTSONG",
            "🔉" to "VOLUMEDOWN", "🔇" to "MUTE", "🔊" to "VOLUMEUP").forEach { (t, k) ->
            media.addView(keyButton(t, 18f).apply {
                setOnClickListener { link.media(k); it.performHapticFeedback(HapticFeedbackConstants.KEYBOARD_TAP) }
            }, lp(0, 46.dp(), 1f))
        }
        root.addView(media)

        // keyboard toggle (this view also receives everything typed)
        keyCapture = KeyCaptureView(this, ::typeText, ::typeKey).apply {
            text = "⌨   Keyboard"
            gravity = Gravity.CENTER
            setTextColor(TXT)
            textSize = 16f
            background = bg(0xFF1A0507.toInt(), RED)
            // Handle the tap ourselves: a focusable view eats its first tap as "take focus"
            // and never fires onClick, which is why v1.0.0's button did nothing.
            setOnTouchListener { v, e ->
                if (e.actionMasked == MotionEvent.ACTION_UP) {
                    v.performClick()
                    v.performHapticFeedback(HapticFeedbackConstants.KEYBOARD_TAP)
                    toggleKeyboard()
                }
                true
            }
            onImeChange = { shown -> text = if (shown) "⌨   Hide keyboard" else "⌨   Keyboard" }
        }
        val bottom = row()
        bottom.addView(keyCapture, lp(0, 52.dp(), 1f))
        bottom.addView(keyButton("📋", 18f).apply {
            setOnClickListener { pasteToPc(); it.performHapticFeedback(HapticFeedbackConstants.KEYBOARD_TAP) }
            setOnLongClickListener { Toast.makeText(this@MainActivity, "Types your phone's clipboard on the PC", Toast.LENGTH_SHORT).show(); true }
        }, lp(60.dp(), 52.dp()))
        root.addView(bottom)
        return root
    }

    /** A key that auto-repeats while held, like a real keyboard. */
    @SuppressLint("ClickableViewAccessibility")
    private fun specialKey(label: String, key: String): Button = keyButton(label).apply {
        val repeat = key in setOf("LEFT", "RIGHT", "UP", "DOWN", "BACKSPACE", "DELETE", "PAGEUP", "PAGEDOWN")
        var r: Runnable? = null
        setOnTouchListener { v, e ->
            when (e.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    v.isPressed = true
                    typeKey(key)
                    v.performHapticFeedback(HapticFeedbackConstants.KEYBOARD_TAP)
                    if (repeat) {
                        r = object : Runnable {
                            override fun run() { link.key(key, activeMods()); ui.postDelayed(this, 55) }
                        }.also { ui.postDelayed(it, 420) }
                    }
                }
                MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {
                    v.isPressed = false
                    r?.let { ui.removeCallbacks(it) }; r = null
                }
            }
            true
        }
    }

    private fun paintMods() {
        modButtons.forEach { (m, b) ->
            b.background = when (mods[m]) {
                1 -> bg(0xFF2A070A.toInt(), RED)
                2 -> bg(RED, RED)
                else -> bg(KEY_BG)
            }
        }
    }

    private fun activeMods() = mods.filterValues { it > 0 }.keys.toList()

    private fun consumeMods() {
        var changed = false
        mods.keys.forEach { if (mods[it] == 1) { mods[it] = 0; changed = true } }
        if (changed) paintMods()
    }

    private fun typeText(s: String) {
        val m = activeMods()
        if (m.isNotEmpty() && s.length == 1) {
            link.key(s, m)  // Ctrl+C etc.
            consumeMods()
        } else {
            link.text(s)
        }
    }

    /** Copy something on the phone (a link, an address), tap 📋, it gets typed on the PC. */
    private fun pasteToPc() {
        if (link.state != State.CONNECTED) { Toast.makeText(this, "Not connected", Toast.LENGTH_SHORT).show(); return }
        val clip = getSystemService(ClipboardManager::class.java)?.primaryClip
        val t = clip?.takeIf { it.itemCount > 0 }?.getItemAt(0)?.coerceToText(this)?.toString().orEmpty()
        if (t.isEmpty()) { Toast.makeText(this, "Clipboard is empty", Toast.LENGTH_SHORT).show(); return }
        t.chunked(1000).forEach { link.text(it) }
        Toast.makeText(this, "Sent ${t.length} characters", Toast.LENGTH_SHORT).show()
    }

    private fun typeKey(k: String) {
        link.key(k, activeMods())
        consumeMods()
    }

    // ------------------------------------------------------------ connection

    private fun selectMode(m: Mode) {
        mode = m
        prefs.edit().putString("mode", m.name).apply()
        modeButtons.forEach { (k, b) -> b.background = if (k == m) bg(0xFF2A070A.toInt(), RED) else bg(KEY_BG) }
        btRow.visibility = if (m == Mode.BLUETOOTH) View.VISIBLE else View.GONE
        wifiRow.visibility = if (m == Mode.WIFI) View.VISIBLE else View.GONE
        usbHint.visibility = if (m == Mode.USB) View.VISIBLE else View.GONE
        if (m == Mode.BLUETOOTH) loadBonded()
    }

    private fun hasBtPermission() = Build.VERSION.SDK_INT < 31 ||
        checkSelfPermission(Manifest.permission.BLUETOOTH_CONNECT) == PackageManager.PERMISSION_GRANTED

    @SuppressLint("MissingPermission")
    private fun loadBonded() {
        if (!hasBtPermission()) {
            requestPermissions(arrayOf(Manifest.permission.BLUETOOTH_CONNECT), 7)
            return
        }
        val adapter = getSystemService(BluetoothManager::class.java)?.adapter
        val bonded = try { adapter?.bondedDevices?.toList().orEmpty() } catch (_: SecurityException) { emptyList() }
        // computers first
        btDevices = bonded.sortedBy { d ->
            if (d.bluetoothClass?.majorDeviceClass == BluetoothClass.Device.Major.COMPUTER) 0 else 1
        }.map { (it.name ?: it.address) to it.address }
        val names = if (btDevices.isEmpty()) listOf("No paired devices: pair the PC first") else btDevices.map { it.first }
        btSpinner.adapter = ArrayAdapter(this, android.R.layout.simple_spinner_dropdown_item, names)
        val saved = prefs.getString("bt", null)
        val idx = btDevices.indexOfFirst { it.second == saved }.takeIf { it >= 0 }
            ?: 0
        if (btDevices.isNotEmpty()) btSpinner.setSelection(idx)
    }

    override fun onRequestPermissionsResult(code: Int, perms: Array<out String>, results: IntArray) {
        super.onRequestPermissionsResult(code, perms, results)
        if (code == 7 && results.firstOrNull() == PackageManager.PERMISSION_GRANTED) loadBonded()
        else if (code == 7) status.text = "Bluetooth permission needed for Bluetooth mode"
    }

    private fun toggleConnect() {
        if (link.state == State.DISCONNECTED && !retryPending) doConnect()
        else { wantConnected = false; cancelRetry(); link.disconnect(); onLinkState(State.DISCONNECTED, "") }
    }

    private fun doConnect() {
        val pin = pinField.text.toString().trim()
        if (pin.length != 6) { status.text = "enter the 6-digit PIN"; status.setTextColor(RED); return }
        val bt = btDevices.getOrNull(btSpinner.selectedItemPosition)?.second ?: prefs.getString("bt", "") ?: ""
        val host = hostField.text.toString().trim().ifEmpty { "10.42.0.1" }
        prefs.edit().putString("pin", pin).putString("host", host).apply()
        if (mode == Mode.BLUETOOTH && !hasBtPermission()) { loadBonded(); return }
        wantConnected = true
        retries = 0; retryDelay = 1500L
        cancelRetry()
        lastTarget = Target(mode, bt, host, pin)
        link.connect(lastTarget!!)
    }

    private fun onLinkState(s: State, msg: String) {
        when (s) {
            State.CONNECTED -> {
                retries = 0; retryDelay = 1500L
                status.text = "● $msg"; status.setTextColor(RED)
                connectBtn.text = "Disconnect"
                panel.visibility = View.GONE
                window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
            }
            State.CONNECTING -> {
                status.text = "connecting via $msg…"; status.setTextColor(MUTED)
                connectBtn.text = "Cancel"
            }
            State.DISCONNECTED -> {
                // Auto-reconnect after a drop. Never after a PIN problem: retrying a wrong PIN
                // would just walk into the receiver's lockout.
                val authProblem = msg.contains("PIN", true) || msg.contains("locked", true)
                if (wantConnected && msg.isNotBlank() && !authProblem && retries < 8 && lastTarget != null) {
                    retries++
                    cancelRetry()
                    ui.postDelayed(retry, retryDelay); retryPending = true
                    status.text = "↻ reconnecting (${retryDelay / 1000}s)…"
                    status.setTextColor(MUTED)
                    retryDelay = (retryDelay * 2).coerceAtMost(15_000)
                    connectBtn.text = "Stop"
                    return
                }
                if (authProblem || retries >= 8) wantConnected = false
                status.text = if (msg.isBlank()) "○ not connected" else "○ $msg"
                status.setTextColor(if (msg.isBlank()) MUTED else 0xFFFF8A80.toInt())
                connectBtn.text = "Connect"
                panel.visibility = View.VISIBLE
                window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
            }
        }
    }
}
