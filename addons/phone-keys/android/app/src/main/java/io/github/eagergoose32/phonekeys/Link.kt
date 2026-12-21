package io.github.eagergoose32.phonekeys

import android.annotation.SuppressLint
import android.bluetooth.BluetoothManager
import android.bluetooth.BluetoothSocket
import android.content.Context
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.os.Build
import org.json.JSONArray
import org.json.JSONObject
import java.io.BufferedReader
import java.io.Closeable
import java.io.InputStream
import java.io.InputStreamReader
import java.io.OutputStream
import java.net.InetSocketAddress
import java.net.Socket
import java.util.UUID
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread

enum class Mode { BLUETOOTH, USB, WIFI }

data class Target(
    val mode: Mode,
    val btAddress: String = "",
    val host: String = "10.42.0.1",
    val pin: String = "",
)

enum class State { DISCONNECTED, CONNECTING, CONNECTED }

/**
 * One connection to the Phone Keys receiver.
 * Protocol: newline-delimited JSON, first line is {"t":"hello","pin":...}.
 */
class Link(
    private val ctx: Context,
    private val onState: (State, String) -> Unit,
) {
    companion object {
        const val PORT = 47010
        const val BT_CHANNEL = 22
        val BT_UUID: UUID = UUID.fromString("8f3c2a6e-4b1d-4e8a-9c2f-6d0b5a7e1c44")
        private val POISON = "\u0000"
    }

    @Volatile var state = State.DISCONNECTED
        private set

    private val queue = LinkedBlockingQueue<String>(2048)
    @Volatile private var closeable: Closeable? = null
    @Volatile private var generation = 0

    fun connect(t: Target) {
        disconnect()
        val gen = ++generation
        set(State.CONNECTING, label(t))
        thread(name = "phonekeys-connect", isDaemon = true) {
            try {
                val (input, output, c) = open(t)
                if (gen != generation) { c.close(); return@thread }
                closeable = c
                val reader = BufferedReader(InputStreamReader(input, Charsets.UTF_8))
                val hello = JSONObject().put("t", "hello").put("pin", t.pin)
                    .put("name", Build.MODEL ?: "phone")
                output.write((hello.toString() + "\n").toByteArray())
                output.flush()
                val reply = JSONObject(reader.readLine() ?: throw Exception("PC closed the connection"))
                if (reply.optString("t") != "ok") throw Exception(reply.optString("msg", "refused"))
                queue.clear()
                set(State.CONNECTED, reply.optString("host", "PC"))
                startWriter(gen, output)
                startPinger(gen)
                // reader: pongs / errors. Ends when the link dies.
                while (gen == generation) {
                    reader.readLine() ?: break
                }
                if (gen == generation) drop("PC disconnected")
            } catch (e: Exception) {
                if (gen == generation) drop(e.message ?: e.javaClass.simpleName)
            }
        }
    }

    fun disconnect() {
        generation++
        queue.offer(POISON)
        try { closeable?.close() } catch (_: Exception) {}
        closeable = null
        if (state != State.DISCONNECTED) set(State.DISCONNECTED, "")
    }

    private fun drop(why: String) {
        generation++
        queue.offer(POISON)
        try { closeable?.close() } catch (_: Exception) {}
        closeable = null
        set(State.DISCONNECTED, why)
    }

    private fun set(s: State, msg: String) {
        state = s
        onState(s, msg)
    }

    private fun label(t: Target) = when (t.mode) {
        Mode.BLUETOOTH -> "Bluetooth"
        Mode.USB -> "USB"
        Mode.WIFI -> t.host
    }

    // ---- sending -------------------------------------------------------

    private fun send(o: JSONObject) {
        if (state == State.CONNECTED) queue.offer(o.toString())
    }

    fun text(s: String) { if (s.isNotEmpty()) send(JSONObject().put("t", "text").put("s", s)) }
    fun key(k: String, mods: Collection<String> = emptyList()) =
        send(JSONObject().put("t", "key").put("k", k).put("mods", JSONArray(mods)))
    fun move(dx: Int, dy: Int) { if (dx != 0 || dy != 0) send(JSONObject().put("t", "move").put("x", dx).put("y", dy)) }
    fun scroll(v: Int, h: Int) { if (v != 0 || h != 0) send(JSONObject().put("t", "scroll").put("v", v).put("h", h)) }
    fun button(b: String, action: String = "click") = send(JSONObject().put("t", "btn").put("b", b).put("a", action))
    fun media(k: String) = send(JSONObject().put("t", "media").put("k", k))

    private fun startWriter(gen: Int, out: OutputStream) = thread(name = "phonekeys-writer", isDaemon = true) {
        try {
            while (gen == generation) {
                val first = queue.poll(1, TimeUnit.SECONDS) ?: continue
                if (first == POISON) break
                val sb = StringBuilder(first).append('\n')
                // batch whatever else is waiting (touchpad bursts) into one write
                while (true) {
                    val next = queue.poll() ?: break
                    if (next == POISON) { queue.offer(POISON); break }
                    sb.append(next).append('\n')
                    if (sb.length > 8192) break
                }
                out.write(sb.toString().toByteArray(Charsets.UTF_8))
                out.flush()
            }
        } catch (e: Exception) {
            if (gen == generation) drop(e.message ?: "send failed")
        }
    }

    private fun startPinger(gen: Int) = thread(name = "phonekeys-ping", isDaemon = true) {
        while (gen == generation) {
            try { Thread.sleep(5000) } catch (_: InterruptedException) { return@thread }
            if (gen == generation) queue.offer("""{"t":"ping"}""")
        }
    }

    // ---- transports ----------------------------------------------------

    private fun open(t: Target): Triple<InputStream, OutputStream, Closeable> = when (t.mode) {
        Mode.USB -> tcp(Socket(), "127.0.0.1")
        Mode.WIFI -> tcp(wifiSocket(), t.host.trim())
        Mode.BLUETOOTH -> bt(t.btAddress)
    }

    private fun tcp(s: Socket, host: String): Triple<InputStream, OutputStream, Closeable> {
        s.tcpNoDelay = true
        s.connect(InetSocketAddress(host, PORT), 4000)
        return Triple(s.getInputStream(), s.getOutputStream(), s)
    }

    /** Bind to the Wi-Fi network even if Android prefers mobile data (hotspot with no internet). */
    private fun wifiSocket(): Socket {
        val cm = ctx.getSystemService(ConnectivityManager::class.java)
        @Suppress("DEPRECATION")
        val wifi = cm?.allNetworks?.firstOrNull {
            cm.getNetworkCapabilities(it)?.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) == true
        } ?: throw Exception("phone isn't on Wi-Fi: join your PC's hotspot first")
        return wifi.socketFactory.createSocket()
    }

    @SuppressLint("MissingPermission")
    private fun bt(address: String): Triple<InputStream, OutputStream, Closeable> {
        if (address.isBlank()) throw Exception("pick your PC in the Bluetooth list")
        val adapter = ctx.getSystemService(BluetoothManager::class.java)?.adapter
            ?: throw Exception("no Bluetooth on this phone")
        if (!adapter.isEnabled) throw Exception("Bluetooth is off")
        val dev = adapter.getRemoteDevice(address)
        try { adapter.cancelDiscovery() } catch (_: Exception) {}
        var sock: BluetoothSocket = dev.createRfcommSocketToServiceRecord(BT_UUID)
        try {
            sock.connect()
        } catch (first: Exception) {
            try { sock.close() } catch (_: Exception) {}
            // Fallback: straight to the RFCOMM channel (works when the SDP lookup fails)
            try {
                val m = dev.javaClass.getMethod("createRfcommSocket", Int::class.javaPrimitiveType)
                sock = m.invoke(dev, BT_CHANNEL) as BluetoothSocket
                sock.connect()
            } catch (second: Exception) {
                throw Exception("Bluetooth: ${first.message ?: "couldn't reach the PC"}. Is the receiver running and the phone paired?")
            }
        }
        return Triple(sock.inputStream, sock.outputStream, sock)
    }
}
