package com.aarav.khojbrowser

import android.Manifest
import android.app.Activity
import android.app.Application
import android.app.DownloadManager
import android.content.ClipData
import android.content.ClipDescription
import android.content.ClipboardManager
import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Rect
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.os.Handler
import android.os.Looper
import android.os.PersistableBundle
import android.print.PrintAttributes
import android.print.PrintManager
import android.provider.MediaStore
import android.util.LruCache
import android.view.PixelCopy
import android.view.View
import android.webkit.CookieManager
import android.webkit.GeolocationPermissions
import android.webkit.ServiceWorkerClient
import android.webkit.ServiceWorkerController
import android.webkit.URLUtil
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebStorage
import android.webkit.WebView
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.core.content.pm.ShortcutInfoCompat
import androidx.core.content.pm.ShortcutManagerCompat
import androidx.core.graphics.drawable.IconCompat
import androidx.webkit.Profile
import androidx.webkit.ProfileStore
import java.io.File
import java.util.UUID
import java.util.concurrent.atomic.AtomicInteger

data class PageError(val kind: String, val host: String, val url: String, val detail: String = "", val cert: String = "")

class Tab(val id: Long, val private: Boolean) {
    /** Empty means the start page. */
    var url by mutableStateOf(""); var title by mutableStateOf(""); var icon by mutableStateOf<Bitmap?>(null); var progress by mutableIntStateOf(100); var loading by mutableStateOf(false)
    var canBack by mutableStateOf(false); var canForward by mutableStateOf(false); var group by mutableStateOf(0L); var error by mutableStateOf<PageError?>(null)
    var blocked by mutableIntStateOf(0); val blockedNow = AtomicInteger(); var thumb by mutableStateOf<ImageBitmap?>(null); var reader by mutableStateOf(false)
    var web by mutableStateOf<Web?>(null); var state: ByteArray? = null; var used = System.currentTimeMillis(); var opener: Tab? = null; var crashes = 0
    val name get() = title.ifBlank { if (url.isEmpty()) "New tab" else Urls.shown(url) }

    fun wake(b: Browser): Web = web ?: Web(b.activity ?: b.app, b, this).also { w ->
        web = w; val s = state; state = null
        if (s != null && w.unpack(s)) w.page = Urls.host(url).also { w.look() } else if (Urls.isWeb(url)) w.open(url)
    }
    /** Lets go of the page's memory. It comes back, with its history, when the tab is opened. */
    fun sleep() { web?.let { w -> if (url.isNotEmpty()) state = w.pack(); drop() } }
    fun drop() { web?.let { w -> web = null; (w.parent as? android.view.ViewGroup)?.removeView(w); w.stopLoading(); w.destroy() }; loading = false; progress = 100 }
}

sealed interface Sheet {
    data object Menu : Sheet
    data object Site : Sheet
    data class Link(val url: String?, val image: String?) : Sheet
    data class Ask(val title: String, val text: String, val yes: String, val no: String = "Cancel", val done: (Boolean) -> Unit) : Sheet
    data class Login(val host: String, val realm: String, val done: (String?, String?) -> Unit) : Sheet
    data class TabMenu(val tab: Tab) : Sheet
    data class GroupMenu(val group: Group) : Sheet
    data class EditMark(val mark: Mark, val fresh: Boolean) : Sheet
    data class EditGroup(val group: Group?, val tabs: List<Tab>) : Sheet
    data object Clear : Sheet
}
enum class Screen { Address, Tabs, Bookmarks, History, Downloads, Settings, Assistant }

/** Small site pictures, kept so the start page and lists need no network. */
class Icons(app: Context) {
    private val dir = File(app.cacheDir, "icons").apply { mkdirs() }; private val mem = LruCache<String, Bitmap>(120)
    var version by mutableIntStateOf(0)
    private fun file(host: String) = File(dir, host.filter { it.isLetterOrDigit() || it == '.' || it == '-' } + ".png")
    fun put(host: String, i: Bitmap) { if (host.isEmpty()) return; val old = mem[host]; if (old != null && old.width >= i.width) return; mem.put(host, i); version++; Browser.pool.execute { runCatching { file(host).outputStream().use { i.compress(Bitmap.CompressFormat.PNG, 100, it) } } } }
    fun get(host: String): Bitmap? = mem[host] ?: file(host).takeIf { it.exists() }?.let { BitmapFactory.decodeFile(it.path) }?.also { mem.put(host, it) }
    fun clear() { mem.evictAll(); dir.listFiles()?.forEach { it.delete() }; version++ }
}

/** Everything the app remembers while it runs. The activity only draws it. */
class Browser(val app: Application) {
    companion object { val pool = java.util.concurrent.Executors.newFixedThreadPool(2)!!; val COLORS = listOf(0xFF7C6AF7, 0xFF2F9EC4, 0xFF4F9D5D, 0xFFE8892B, 0xFFE0524D, 0xFFC25BB0, 0xFF7D8BA1).map { it.toInt() } }
    val prefs = Prefs(app); val store = Store(app); val vault = Vault(app); val shield = Shield(app, prefs); val icons = Icons(app); val assistant = Assistant(this)
    val phoneScript by lazy { asset("phone.js") }
    val main = Handler(Looper.getMainLooper())
    var activity: MainActivity? = null

    val tabs = mutableStateListOf<Tab>(); val groups = mutableStateListOf<Group>()
    var current by mutableStateOf<Tab?>(null); var screen by mutableStateOf<Screen?>(null); var sheet by mutableStateOf<Sheet?>(null)
    var toast by mutableStateOf<Pair<String, (() -> Unit)?>?>(null); var video by mutableStateOf<Pair<View, WebChromeClient.CustomViewCallback>?>(null)
    var pull by mutableFloatStateOf(0f); var barShown by mutableStateOf(true); var finding by mutableStateOf(false); var found by mutableStateOf(0 to 0); var privateGrid by mutableStateOf(false)
    val plainOk = HashSet<String>(); val certOk = HashMap<String, String>()
    private var lastId = System.currentTimeMillis(); private var privateName: String? = null

    init {
        if (BuildConfig.DEBUG) WebView.setWebContentsDebuggingEnabled(true)
        shield.start()
        runCatching { if (Web.canBePrivate) ProfileStore.getInstance().run { allProfileNames.filter { it.startsWith("private") }.forEach { runCatching { deleteProfile(it) } } } }     // left behind if the app was killed
        ServiceWorkerController.getInstance().setServiceWorkerClient(worker(shield))
        if (prefs.restore && !prefs.clearOnExit) {
            groups.addAll(store.savedGroups())
            store.savedTabs().forEach { s -> tabs.add(Tab(s.id, false).apply { url = s.url; title = s.title; group = s.group; state = s.state; thumb = null }) }
            pool.execute { tabs.toList().forEach { t -> thumbFile(t).takeIf { it.exists() }?.let { f -> BitmapFactory.decodeFile(f.path)?.asImageBitmap()?.let { i -> main.post { if (t.thumb == null) t.thumb = i } } } } }
        }
        val last = app.getSharedPreferences("khoj", 0).getLong("last", 0)
        current = tabs.find { it.id == last } ?: tabs.lastOrNull() ?: newTab()
    }
    private fun worker(s: Shield) = object : ServiceWorkerClient() { override fun shouldInterceptRequest(r: WebResourceRequest) = s.answer(r, Urls.host(r.requestHeaders["Referer"] ?: r.requestHeaders["Origin"] ?: "")) }
    fun asset(name: String) = app.assets.open(name).bufferedReader().use { it.readText() }
    fun id(): Long { lastId = maxOf(lastId + 1, System.currentTimeMillis()); return lastId }
    fun say(text: String, undo: (() -> Unit)? = null) { main.post { toast = text to undo } }
    fun online() = app.getSystemService(ConnectivityManager::class.java).run { getNetworkCapabilities(activeNetwork)?.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET) == true }

    // tabs ------------------------------------------------------------------------------------------
    fun newTab(url: String = "", private: Boolean = false, opener: Tab? = null): Tab {
        val t = Tab(id(), private).apply { this.url = url; this.opener = opener; group = opener?.takeIf { it.private == private }?.group ?: 0 }
        tabs.add(if (opener != null) (tabs.indexOf(opener) + 1).coerceIn(0, tabs.size) else tabs.size, t); return t
    }
    fun openNew(url: String = "", private: Boolean = false, opener: Tab? = null, behind: Boolean = false) {
        if (private && !Web.canBePrivate) { say("Private tabs need a newer Android System WebView. Update it in the Play Store"); return }
        val t = newTab(url, private, opener); if (behind) { t.title = Urls.shown(url); say("Opened in a new tab") { select(t) } } else { select(t); screen = null }; saveSoon()
    }
    fun select(t: Tab) {
        val old = current
        if (old !== t) { if (screen == null) snap(old); old?.web?.onPause(); finding = false }
        t.used = System.currentTimeMillis(); current = t; t.group.let { g -> groups.indexOfFirst { it.id == g && it.closed }.let { if (it >= 0) groups[it] = groups[it].copy(closed = false) } }
        if (t.url.isNotEmpty()) t.wake(this).onResume()
        showBar(); trim(); activity?.guard(); saveSoon()
    }
    /** Keeps only the pages used last in memory. */
    fun trim(keep: Int = listOf(8, 3, 1)[prefs.saver.coerceIn(0, 2)]) = tabs.filter { it.web != null && it !== current }.sortedByDescending { it.used }.drop(keep - 1).filter { !it.loading || keep <= 1 }.forEach { it.sleep() }

    fun close(t: Tab, undo: Boolean = true) = close(listOf(t), undo)
    fun close(list: List<Tab>, undo: Boolean = true) {
        if (list.isEmpty()) return
        val places = list.map { tabs.indexOf(it) to it }.filter { it.first >= 0 }.sortedBy { it.first }; val was = current; val oldGroups = groups.toList()
        places.forEach { (_, t) -> t.sleep(); tabs.remove(t) }
        if (was in list) {
            val same = tabs.filter { it.private == was!!.private }; val at = places.first { it.second === was }.first
            select(was!!.opener?.takeIf { it in tabs } ?: same.minByOrNull { kotlin.math.abs(tabs.indexOf(it) - at) } ?: tabs.lastOrNull { !it.private } ?: newTab())
        }
        groups.removeAll { g -> tabs.none { it.group == g.id } }
        val open = list.filter { !it.private }
        if (tabs.none { it.private }) endPrivate()
        if (undo && open.isNotEmpty() && open.any { it.url.isNotEmpty() }) say(if (open.size == 1) "Closed ${open[0].name.take(40)}" else "Closed ${open.size} tabs") {
            places.filter { !it.second.private }.forEach { (i, t) -> tabs.add(i.coerceAtMost(tabs.size), t) }; oldGroups.filter { g -> groups.none { it.id == g.id } && tabs.any { it.group == g.id } }.forEach(groups::add); if (was in list) select(was!!); saveSoon()
        }
        saveSoon()
    }
    fun privateProfile(): String = privateName ?: "private-${UUID.randomUUID()}".also { privateName = it; val p = ProfileStore.getInstance().getOrCreateProfile(it); p.serviceWorkerController.setServiceWorkerClient(worker(shield)) }
    private fun endPrivate() { val n = privateName ?: return; privateName = null; privateGrid = false; wipe(ProfileStore.getInstance().getProfile(n) ?: return); assistant.forgetPrivate() }
    private fun wipe(p: Profile) { p.cookieManager.removeAllCookies(null); p.webStorage.deleteAllData(); p.geolocationPermissions.clearAll() }

    fun group(list: List<Tab>, name: String, color: Int): Group { val g = Group(id(), name, color); groups.add(g); list.forEach { it.group = g.id }; tidy(); return g }
    fun regroup(g: Group) { val i = groups.indexOfFirst { it.id == g.id }; if (i >= 0) groups[i] = g; saveSoon() }
    /** Tabs of one group stand together. */
    private fun tidy() {
        val sorted = tabs.groupBy { if (it.group == 0L) "t${it.id}" else "g${it.group}" }.values.flatten()
        if (sorted != tabs.toList()) { tabs.clear(); tabs.addAll(sorted) }
        groups.removeAll { g -> tabs.none { it.group == g.id } }; saveSoon()
    }
    fun move(t: Tab, group: Long) { t.group = group; tidy() }
    fun groupBySite() {
        val sites = tabs.filter { !it.private && it.group == 0L && it.url.isNotEmpty() }.groupBy { Filters.siteOf(Urls.host(it.url)) }.filter { it.value.size > 1 }
        if (sites.isEmpty()) say("No two loose tabs are from the same site")
        sites.entries.forEachIndexed { i, (site, l) -> group(l, site.substringBefore('.').replaceFirstChar { it.uppercase() }, COLORS[(groups.size + i) % COLORS.size]) }
    }

    private val saver = Runnable { save() }
    fun saveSoon() { main.removeCallbacks(saver); main.postDelayed(saver, 1500) }
    fun save() {
        main.removeCallbacks(saver); if (prefs.clearOnExit) return
        store.saveTabs(tabs.filter { !it.private }.map { t -> SavedTab(t.id, t.url, t.title, t.group, if (t.url.isEmpty()) null else t.web?.pack() ?: t.state) }, groups.filter { g -> tabs.any { !it.private && it.group == g.id } })
        app.getSharedPreferences("khoj", 0).edit().putLong("last", current?.takeIf { !it.private }?.id ?: 0).apply()
    }
    private fun thumbFile(t: Tab) = File(File(app.cacheDir, "thumbs").apply { mkdirs() }, "${t.id}.webp")
    fun showTabs() { snap(current) { privateGrid = current?.private == true; screen = Screen.Tabs } }
    /** Copies what is on the screen, since many pages are painted by the graphics chip and leave nothing to copy in memory. */
    fun snap(t: Tab?, then: () -> Unit = {}) {
        val w = t?.web; val win = activity?.window
        if (w == null || win == null || w.width == 0 || t.error != null || t.url.isEmpty() || !w.isShown) { then(); return }
        runCatching {
            val s = 300f / w.width; val b = Bitmap.createBitmap(300, minOf(420, (w.height * s).toInt()).coerceAtLeast(1), Bitmap.Config.RGB_565)
            val at = IntArray(2); w.getLocationInWindow(at); val h = minOf(w.height, (b.height / s).toInt())
            PixelCopy.request(win, Rect(at[0], at[1], at[0] + w.width, at[1] + h), b, { r -> if (r == PixelCopy.SUCCESS) keep(t, b); then() }, main)
        }.onFailure { then() }
    }
    private fun keep(t: Tab, b: Bitmap) {
        runCatching {
            t.thumb = b.asImageBitmap()
            if (!t.private) pool.execute { thumbFile(t).outputStream().use { @Suppress("DEPRECATION") b.compress(Bitmap.CompressFormat.WEBP, 60, it) }
                val keep = tabs.toList().map { "${it.id}.webp" }.toSet(); thumbFile(t).parentFile?.listFiles()?.filter { it.name !in keep }?.forEach { it.delete() } }
        }
    }
    fun crashed(w: Web, crash: Boolean) {      // the page process died: usually because the phone ran out of memory
        val now = w.tab; val again = now === current && now.crashes++ < 2
        tabs.filter { it.web != null }.forEach { it.drop() }
        if (again) now.wake(this) else if (now === current) now.error = PageError("crash", Urls.host(now.url), now.url)
        if (crash) say("The page stopped and was opened again")
    }

    // the page in front -----------------------------------------------------------------------------
    fun go(typed: String, t: Tab = current!!) {
        val url = Urls.from(typed, prefs.engine); screen = null; if (url.isEmpty()) return
        t.error = null
        if (t.web == null) { t.state = null; t.url = url; t.wake(this).onResume(); trim() } else { t.url = url; t.web!!.open(url) }
        showBar(); saveSoon()
    }
    fun reload(t: Tab = current!!) { val e = t.error; t.error = null; if (e != null) t.web?.open(e.url) ?: t.wake(this) else t.web?.reload() }
    fun home(t: Tab = current!!) { snap(t); t.drop(); t.url = ""; t.title = ""; t.icon = null; t.error = null; t.state = null; t.canBack = false; t.canForward = false; saveSoon() }
    /** False when there is nowhere left to go back to. */
    fun back(): Boolean {
        val t = current ?: return false; val w = t.web
        when {
            video != null -> { video!!.second.onCustomViewHidden(); video = null }
            finding -> stopFind()
            t.reader -> { w?.evaluateJavascript("(()=>{const e=document.getElementById('khoj-reader');if(e)e.remove();document.documentElement.style.overflow=''})()", null); t.reader = false }
            w?.canGoBack() == true -> { t.error = null; w.goBack() }
            t.opener != null && t.opener in tabs -> close(t, undo = false)
            t.url.isNotEmpty() -> home(t)
            else -> return false
        }
        return true
    }
    fun find(q: String) { current?.web?.run { setFindListener { at, n, _ -> found = (if (n == 0) 0 else at + 1) to n }; findAllAsync(q) } }
    fun stopFind() { finding = false; found = 0 to 0; current?.web?.clearMatches() }
    fun read() {
        val t = current ?: return
        t.web?.evaluateJavascript(asset("Readability.js") + "\n;" + asset("reader.js").trim().trimEnd(';') + "({dark:${activity?.dark() == true}})") { r -> if (r == "\"none\"" || r == "null") say("There is no article on this page") else t.reader = r == "\"open\"" }
    }
    fun flip(set: Set<String>, host: String) = if (host in set) set - host else set + host
    fun toggleDesktop() { val w = current?.web ?: return; prefs.desktop = flip(prefs.desktop, w.page); w.look(); w.reload() }
    fun toggleShield(host: String) { prefs.shieldOff = flip(prefs.shieldOff, host); tabs.forEach { it.web?.resetScripts() }; reload() }
    fun relook() = tabs.forEach { it.web?.look() }
    fun freshRules() = tabs.forEach { it.web?.resetScripts() }
    fun print() { val t = current ?: return; val w = t.web ?: return; activity?.getSystemService(PrintManager::class.java)?.print(t.name, w.createPrintDocumentAdapter(t.name), PrintAttributes.Builder().build()) }

    fun showBar() { barShown = true }
    private var run = 0
    fun scrolled(at: Int, by: Int) {
        if (!prefs.barHides || finding || at <= 0) { if (at <= 0) showBar(); return }
        run = if (by > 0 == run > 0) run + by else by
        if (run > 120) barShown = false else if (run < -60) barShown = true
    }

    // sharing and saving ------------------------------------------------------------------------------
    fun copy(text: String, secret: Boolean = false) {
        val c = ClipData.newPlainText("Khoj", text); if (secret && Build.VERSION.SDK_INT >= 33) c.description.extras = PersistableBundle().apply { putBoolean(ClipDescription.EXTRA_IS_SENSITIVE, true) }
        app.getSystemService(ClipboardManager::class.java).setPrimaryClip(c); if (Build.VERSION.SDK_INT < 33) say("Copied")
    }
    fun share(url: String, title: String = "") { activity?.startActivity(Intent.createChooser(Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, Urls.clean(url)).putExtra(Intent.EXTRA_SUBJECT, title), null)) }
    fun pin() {
        val t = current ?: return; if (!ShortcutManagerCompat.isRequestPinShortcutSupported(app)) { say("Your home screen does not accept shortcuts"); return }
        val i = icons.get(Urls.host(t.url))
        ShortcutManagerCompat.requestPinShortcut(app, ShortcutInfoCompat.Builder(app, t.url).setShortLabel(t.name.take(24)).setIcon(if (i != null) IconCompat.createWithBitmap(i) else IconCompat.createWithResource(app, R.mipmap.ic_launcher))
            .setIntent(Intent(Intent.ACTION_VIEW, Uri.parse(t.url), app, MainActivity::class.java)).build(), null)
    }

    fun offerDownload(w: Web, url: String, agent: String, disposition: String, mime: String, size: Long) {
        w.tab.loading = false
        val name = Urls.fileName(if (url.startsWith("blob:") || url.startsWith("data:")) "download." + (android.webkit.MimeTypeMap.getSingleton().getExtensionFromMimeType(mime) ?: "bin") else URLUtil.guessFileName(url, disposition, mime))
        val risky = name.substringAfterLast('.').lowercase() in setOf("apk", "apks", "xapk", "apkm", "aab", "jar", "dex")
        val from = Urls.host(url).ifEmpty { w.page }
        sheet = Sheet.Ask(if (risky) "Download an app?" else "Download this file?", "$name${if (size > 0) "\n" + android.text.format.Formatter.formatShortFileSize(app, size) else ""}\nFrom $from" + if (risky) "\n\nApps from websites are the most common way phones get infected. Go on only if you trust $from." else "", "Download") { yes ->
            if (yes) runCatching {
                when {
                    url.startsWith("data:") -> { val head = url.substringBefore(','); val body = Uri.decode(url.substringAfter(',')); saveBytes(name, mime, if ("base64" in head) android.util.Base64.decode(body, 0) else body.toByteArray()) }
                    url.startsWith("blob:") -> { val k = UUID.randomUUID().toString(); w.blobWanted = k to name
                        w.evaluateJavascript("(async()=>{const b=await(await fetch(${org.json.JSONObject.quote(url)})).blob();const r=new FileReader();r.onload=()=>dispatchEvent(new CustomEvent('khoj-file',{detail:JSON.stringify({t:'file',k:'$k',m:b.type,d:r.result.split(',')[1]||''})}));r.readAsDataURL(b)})()", null) }
                    else -> download(url, name, mime, agent, w)
                }
            }.onFailure { say("The download could not start: ${it.message}") }
        }
    }
    fun download(url: String, name: String, mime: String, agent: String, w: Web?) {
        val r = DownloadManager.Request(Uri.parse(url)).setTitle(name).setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED).addRequestHeader("User-Agent", agent)
        if (mime.isNotEmpty()) r.setMimeType(mime); (w?.cookies() ?: CookieManager.getInstance()).getCookie(url)?.let { r.addRequestHeader("Cookie", it) }
        w?.tab?.url?.let { if (Urls.host(it) == Urls.host(url)) r.addRequestHeader("Referer", it) }
        if (Build.VERSION.SDK_INT >= 29) r.setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, name) else r.setDestinationInExternalFilesDir(app, Environment.DIRECTORY_DOWNLOADS, name)
        app.getSystemService(DownloadManager::class.java).enqueue(r); say("Downloading $name")
    }
    fun saveBytes(name: String, mime: String, data: ByteArray) = pool.execute {
        runCatching {
            if (Build.VERSION.SDK_INT >= 29) {
                val u = app.contentResolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, ContentValues().apply { put(MediaStore.Downloads.DISPLAY_NAME, name); if (mime.isNotEmpty()) put(MediaStore.Downloads.MIME_TYPE, mime.substringBefore(';')) })!!
                app.contentResolver.openOutputStream(u)!!.use { it.write(data) }
            } else File(app.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS), name).writeBytes(data)
        }.onSuccess { say("Saved $name to Downloads") }.onFailure { say("Could not save $name") }
    }

    // questions from sites ----------------------------------------------------------------------------
    fun askSite(t: Tab, host: String, kinds: List<String>, done: (Boolean) -> Unit) {
        val known = kinds.map { store.perm(host, it) }
        if (known.any { it == false } || t !== current && known.any { it != true }) { done(false); return }
        val need = kinds.mapNotNull { mapOf("camera" to Manifest.permission.CAMERA, "microphone" to Manifest.permission.RECORD_AUDIO, "location" to Manifest.permission.ACCESS_FINE_LOCATION)[it] }
        val go = { val a = activity; if (need.all { app.checkSelfPermission(it) == PackageManager.PERMISSION_GRANTED }) done(true) else if (a == null) done(false) else a.askAndroid(need, done) }
        if (known.all { it == true }) { go(); return }
        sheet = Sheet.Ask("Allow ${kinds.joinToString(" and ")}?", "$host wants to use your ${kinds.joinToString(" and ")}.", "Allow", "Block") { yes -> if (!t.private) kinds.forEach { store.setPerm(host, it, yes) }; if (yes) go() else done(false) }
    }
    fun pickFiles(c: ValueCallback<Array<Uri>>, p: WebChromeClient.FileChooserParams): Boolean = activity?.pickFiles(c, p) ?: false

    // forgetting --------------------------------------------------------------------------------------
    fun clear(since: Long, history: Boolean, cookies: Boolean, cache: Boolean, sites: Boolean) {
        if (history) { store.forgetSince(since); if (since == 0L) icons.clear() }
        if (cookies) { CookieManager.getInstance().removeAllCookies(null); CookieManager.getInstance().flush(); WebStorage.getInstance().deleteAllData() }
        if (cache) (current?.web ?: runCatching { WebView(app) }.getOrNull())?.clearCache(true)
        if (sites) { store.clearPerms(); GeolocationPermissions.getInstance().clearAll() }
    }
    fun leaving() { save(); CookieManager.getInstance().flush(); shield.flush() }
    fun exit(a: Activity) { if (prefs.clearOnExit) { clear(0, history = true, cookies = true, cache = true, sites = false); tabs.toList().forEach { it.drop() }; tabs.clear(); groups.clear(); endPrivate(); current = newTab() }; a.finish() }
}

class KhojApp : Application() {
    val browser by lazy { Browser(this) }
    override fun onTrimMemory(level: Int) { super.onTrimMemory(level); if (level >= TRIM_MEMORY_BACKGROUND || level in TRIM_MEMORY_RUNNING_LOW until TRIM_MEMORY_UI_HIDDEN) browser.trim(1) }
}
