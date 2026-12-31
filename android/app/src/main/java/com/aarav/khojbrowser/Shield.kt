package com.aarav.khojbrowser

import android.content.Context
import android.util.Base64
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayInputStream
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import java.util.zip.ZipInputStream

/** uBlock's page functions and harmless stand-ins, cut out of its source archive. None of that code ships with Khoj. */
class Library(json: JSONObject = JSONObject()) {
    private val fns = json.optJSONObject("fns") ?: JSONObject(); private val names = json.optJSONObject("names") ?: JSONObject()
    private val stubs = json.optJSONObject("stubs") ?: JSONObject(); private val aliases = json.optJSONObject("aliases") ?: JSONObject()

    fun knows(name: String, trusted: Boolean): String? {
        val fn = names.optString(name).ifEmpty { names.optString("$name.js") }.ifEmpty { return null }
        return if (fns.getJSONObject(fn).optBoolean("trusted") && !trusted) null else fn
    }
    fun stub(name: String): Pair<String, ByteArray>? {
        val s = stubs.optJSONArray(name) ?: stubs.optJSONArray(aliases.optString(name)) ?: stubs.optJSONArray("$name.js") ?: return null
        return s.getString(0) to Base64.decode(s.getString(1), Base64.DEFAULT)
    }
    fun script(host: String, rules: List<List<String>>): String {
        if (rules.isEmpty()) return ""
        val need = LinkedHashSet<String>(); val queue = ArrayDeque(rules.map { it[0] })
        while (queue.isNotEmpty()) {
            val raw = queue.removeLast(); val n = names.optString(raw).ifEmpty { raw }; val f = fns.optJSONObject(n) ?: continue
            if (need.add(n)) f.getJSONArray("deps").let { d -> for (i in 0 until d.length()) queue.add(d.getString(i)) }
        }
        val calls = rules.joinToString("\n") { r -> "try{${r[0]}(${r.drop(1).joinToString(",") { JSONObject.quote(it) }})}catch(e){}" }
        return "(function(){if(location.hostname!==${JSONObject.quote(host)}||window.__khojRan)return;try{Object.defineProperty(window,'__khojRan',{value:1})}catch(e){}const scriptletGlobals={};\n" +
            need.joinToString("\n") { fns.getJSONObject(it).getString("src") } + "\n$calls\n})();"
    }

    companion object {
        private val HELPERS = setOf("arglist-parser", "jsonpath", "urlskip").map { "src/js/$it.js" }.toSet()
        private val MIMES = mapOf("js" to "application/javascript", "html" to "text/html", "css" to "text/css", "txt" to "text/plain", "gif" to "image/gif", "png" to "image/png", "mp3" to "audio/mpeg", "mp4" to "video/mp4", "json" to "application/json", "xml" to "text/xml")
        private val FN = Regex("""^(?:export )?((?:async )?(?:function|class) (\w+)\b[\s\S]*?^\})""", RegexOption.MULTILINE)
        private val REGISTER = Regex("""^registerScriptlet\((\w+)\s*, \{([\s\S]*?)^\}\);""", RegexOption.MULTILINE)
        private val PUSH = Regex("""^builtinScriptlets\.push\(\{([\s\S]*?)^\}\);""", RegexOption.MULTILINE)
        private val QUOTED = Regex("'([^']+)'")

        fun pack(zip: ZipInputStream): JSONObject {
            val fns = JSONObject(); val names = JSONObject(); val stubs = JSONObject(); val aliases = JSONObject()
            while (true) {
                val e = zip.nextEntry ?: break; val path = e.name.substringAfter('/'); val name = path.substringAfterLast('/')
                val code = path.startsWith("src/js/resources/") && path.endsWith(".js") || path in HELPERS
                if (e.isDirectory || !code && !path.startsWith("src/web_accessible_resources/") && path != "src/js/redirect-resources.js") continue
                val data = zip.readBytes()
                if (data.size > 400_000) continue
                if (code) module(String(data), fns, names)
                else if (path == "src/js/redirect-resources.js") {
                    for (m in Regex("""\[ '([^']+)', \{([\s\S]*?)\n    \} \]""").findAll(String(data)))
                        Regex("""alias: (\[[\s\S]*?\]|'[^']+')""").find(m.groupValues[2])?.let { a -> QUOTED.findAll(a.groupValues[1]).forEach { aliases.put(it.groupValues[1], m.groupValues[1]) } }
                } else if (name == "empty" || name.substringAfterLast('.') in MIMES) stubs.put(name, JSONArray(listOf(MIMES[name.substringAfterLast('.')] ?: "text/plain", Base64.encodeToString(data, Base64.NO_WRAP))))
            }
            check(fns.has("safeSelf") && names.has("json-prune.js")) { "uBlock's source has changed shape" }
            return JSONObject().put("fns", fns).put("names", names).put("stubs", stubs).put("aliases", aliases)
        }
        private fun module(text: String, fns: JSONObject, names: JSONObject) {
            for (m in FN.findAll(text)) fns.put(m.groupValues[2], JSONObject().put("src", m.groupValues[1]).put("deps", JSONArray()))
            val details = REGISTER.findAll(text).map { it.groupValues[1] to it.groupValues[2] } + PUSH.findAll(text).mapNotNull { m -> Regex("""\bfn: (\w+)""").find(m.groupValues[1])?.let { it.groupValues[1] to m.groupValues[1] } }
            for ((fn, body) in details) {
                val f = fns.optJSONObject(fn) ?: continue; val name = Regex("name: '([^']+)'").find(body)?.groupValues?.get(1) ?: continue
                Regex("""dependencies: \[([\s\S]*?)\]""").find(body)?.let { d -> f.put("deps", JSONArray(Regex("""[\w.\-]+""").findAll(d.groupValues[1]).map { it.value }.toList())) }
                f.put("trusted", "requiresTrust: true" in body); names.put(name, fn)
                Regex("""aliases: \[([\s\S]*?)\]""").find(body)?.let { a -> QUOTED.findAll(a.groupValues[1]).forEach { names.put(it.groupValues[1], fn) } }
            }
        }
    }
}

/** Ad, tracker and malware blocking. Lists are downloaded from their makers, kept on the phone and refreshed every four days. */
class Shield(app: Context, private val prefs: Prefs) {
    companion object {
        private const val RAW = "https://raw.githubusercontent.com"; private const val UASSETS = "https://ublockorigin.github.io/uAssets/filters"
        class Item(val name: String, val about: String, val trusted: Boolean, vararg val urls: String)
        val LISTS = linkedMapOf(
            "easylist" to Item("Ads", "EasyList", false, "https://easylist.to/easylist/easylist.txt"),
            "easyprivacy" to Item("Trackers and analytics", "EasyPrivacy", false, "https://easylist.to/easylist/easyprivacy.txt"),
            "ublock" to Item("YouTube and other stubborn ads", "uBlock filters", true, "$UASSETS/filters.min.txt", "$UASSETS/quick-fixes.min.txt", "$UASSETS/unbreak.min.txt"),
            "privacy" to Item("More trackers", "uBlock privacy", true, "$UASSETS/privacy.min.txt"),
            "cookies" to Item("Cookie notices", "Hides or declines cookie banners", true, "https://secure.fanboy.co.nz/fanboy-cookiemonster_ubo.txt", "$RAW/uBlockOrigin/uAssets/master/filters/annoyances-cookies.txt"),
            "annoyances" to Item("Pop-ups and app promotions", "Also \"turn off your ad blocker\" walls", true, "https://secure.fanboy.co.nz/fanboy-annoyance_ubo.txt", "$RAW/uBlockOrigin/uAssets/master/filters/annoyances-others.txt"),
            "social" to Item("Share buttons", "Embedded like and share boxes", false, "https://easylist-downloads.adblockplus.org/fanboy-social.txt"),
            "shorts" to Item("YouTube Shorts", "Removes Shorts from YouTube", false, "$RAW/brave/adblock-lists/master/brave-lists/yt-shorts.txt"),
            "india" to Item("Ads on Indian sites", "IndianList", false, "https://easylist-downloads.adblockplus.org/indianlist.txt"))
        private const val MALWARE = "$RAW/hagezi/dns-blocklists/main/adblock/tif.mini.txt"
        private const val UBLOCK = "https://codeload.github.com/gorhill/uBlock/zip/refs/heads/master"
        private const val AGE = 4 * 86_400_000L
        val EMPTY get() = WebResourceResponse("text/plain", "utf-8", 403, "Blocked", mapOf("Access-Control-Allow-Origin" to "*", "Cache-Control" to "no-store"), ByteArrayInputStream(ByteArray(0)))
        fun hash(s: String): Long { var h = -3750763034362895579L; for (c in s) h = (h xor c.code.toLong()) * 1099511628211L; return h }
    }

    @Volatile private var filters = Filters(); @Volatile private var library = Library(); @Volatile private var bad = LongArray(0)
    private val dir = File(app.filesDir, "lists").apply { mkdirs() }; private val work = Executors.newSingleThreadExecutor(); private val first = CountDownLatch(1)
    var status by mutableStateOf("Starting"); private set
    var rules by mutableIntStateOf(0); private set
    /** Raised when new rules are in place, so that open pages can take them up. */
    var version by mutableIntStateOf(0); private set
    val allowedBad = java.util.Collections.synchronizedSet(HashSet<String>())!!; private val fresh = AtomicInteger()

    fun start(update: Boolean = false) = work.execute {
        try {
            if (!update) build()
            val stale = wanted().filter { (f, _) -> update || !f.exists() || System.currentTimeMillis() - f.lastModified() > AGE }
            if (stale.isNotEmpty()) {
                status = "Updating"
                val got = stale.count { (f, u) -> runCatching { fetch(u, f) }.isSuccess }
                if (got > 0) build()
                status = if (got == stale.size) "Up to date" else if (rules > 0) "Up to date, except ${stale.size - got} ${if (stale.size - got == 1) "list" else "lists"} that could not be reached" else "Could not download the lists. Khoj tries again next time"
            } else status = "Up to date"
        } catch (e: Throwable) { status = "Problem: ${e.message}" } finally { first.countDown() }
    }

    private fun wanted(): List<Pair<File, String>> = LISTS.filterKeys { it in prefs.lists }.flatMap { (id, l) -> l.urls.mapIndexed { i, u -> File(dir, "$id-$i.txt") to u } } +
        (File(dir, "malware.txt") to MALWARE) + (File(dir, "library.json") to UBLOCK)

    private fun fetch(url: String, to: File) {
        val c = (URL(url).openConnection() as HttpURLConnection).apply { connectTimeout = 15_000; readTimeout = 30_000 }
        val tmp = File(dir, to.name + ".new")
        try {
            check(c.responseCode == 200) { "answer ${c.responseCode}" }
            if (url == UBLOCK) tmp.writeText(ZipInputStream(c.inputStream.buffered()).use { Library.pack(it) }.toString())
            else {
                tmp.outputStream().use { c.inputStream.copyTo(it) }
                // a login page of a hotel network must not replace a list
                check(tmp.length() > 200 && !tmp.bufferedReader().use { it.readLine() }.orEmpty().trimStart().startsWith("<")) { "not a list" }
            }
            check(tmp.renameTo(to)) { "could not save" }
        } finally { tmp.delete(); c.disconnect() }
    }

    private fun build() {
        val lib = File(dir, "library.json").takeIf { it.exists() }?.let { runCatching { Library(JSONObject(it.readText())) }.getOrNull() } ?: Library()
        val f = Filters()
        for ((id, l) in LISTS) if (id in prefs.lists) for (i in l.urls.indices) File(dir, "$id-$i.txt").takeIf { it.exists() }?.useLines { f.read(it, l.trusted, lib::knows) }
        bad = File(dir, "malware.txt").takeIf { it.exists() }?.useLines { s -> s.filter { it.startsWith("||") }.map { hash(it.substring(2).substringBefore('^')) }.toList().toLongArray() }?.apply { sort() } ?: LongArray(0)
        filters = f; library = lib; rules = f.count; version++; first.countDown()
        Runtime.getRuntime().gc()      // reading the lists leaves about 100 MB of scraps, which Android would otherwise carry along for minutes
    }

    fun on(page: String) = prefs.shield && page !in prefs.shieldOff
    fun isBad(host: String): Boolean {
        if (!prefs.malware || host in allowedBad) return false
        var h = host
        while ('.' in h) { if (bad.binarySearch(hash(h)) >= 0) return true; h = h.substringAfter('.') }
        return false
    }

    /** Called on WebView's own threads. The very first page waits a moment for the rules, rather than loading unprotected. */
    fun waitReady() { if (first.count > 0) first.await(6, TimeUnit.SECONDS) }

    /** A reply that replaces the request, or null to let it through. */
    fun answer(request: WebResourceRequest, page: String): WebResourceResponse? {
        val url = request.url.toString()
        if (!Urls.isWeb(url)) return null
        waitReady()
        val host = Urls.host(url)
        if (prefs.home && Urls.reachesHome(page, host) || isBad(host)) return EMPTY
        if (!on(page)) return null
        val name = filters.check(url, host, page, kind(url, request.requestHeaders)) ?: return null
        fresh.incrementAndGet()
        val (mime, data) = (if (name.isEmpty()) null else library.stub(name)) ?: return EMPTY
        return WebResourceResponse(mime, "utf-8", 200, "OK", mapOf("Access-Control-Allow-Origin" to (request.requestHeaders["Origin"] ?: "*"), "Access-Control-Allow-Credentials" to "true"), ByteArrayInputStream(data))
    }
    fun isPopupAd(url: String, opener: String) = on(opener) && Urls.isWeb(url) && filters.check(url, Urls.host(url), opener, Filters.POPUP or Filters.DOCUMENT) != null

    /** WebView does not say what a request is for, so its headers and the ending of the address have to tell. */
    private fun kind(url: String, headers: Map<String, String>): Int {
        val accept = headers["Accept"].orEmpty(); val end = url.substringBefore('?').substringBefore('#').substringAfterLast('/').substringAfterLast('.', "").lowercase()
        return when {
            accept.startsWith("text/html") -> Filters.FRAME
            accept.startsWith("text/css") -> Filters.STYLE
            accept.startsWith("image/") -> Filters.IMAGE
            headers.keys.any { it.equals("X-Requested-With", true) || it.equals("Content-Type", true) } || accept.startsWith("application/json") || end == "json" -> Filters.XHR
            end == "js" || end == "mjs" -> Filters.SCRIPT
            end in setOf("woff", "woff2", "ttf", "otf") -> Filters.FONT
            headers.keys.any { it.equals("Range", true) } || end in setOf("mp4", "webm", "m3u8", "mp3", "m4a", "ts") -> Filters.MEDIA or Filters.XHR
            else -> Filters.SCRIPT or Filters.XHR or Filters.OTHER or Filters.PING
        }
    }

    fun scriptFor(host: String) = if (on(host)) library.script(host, filters.scriptsFor(host)) else ""
    fun hide(host: String, names: List<String>?) = if (names == null) filters.hideOn(host) else filters.hideNamed(host, names)
    fun flush() { val n = fresh.getAndSet(0); if (n > 0) prefs.blocked += n }
}
