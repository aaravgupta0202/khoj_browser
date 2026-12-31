package com.aarav.khojbrowser

import android.annotation.SuppressLint
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.net.http.SslError
import android.os.Bundle
import android.os.Message
import android.util.Base64
import android.view.MotionEvent
import android.view.View
import android.webkit.*
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.webkit.ScriptHandler
import androidx.webkit.UserAgentMetadata
import androidx.webkit.WebSettingsCompat
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayInputStream

/** A page view: Android's own Chromium, wired to the blocker. Lives only while its tab is awake. */
@SuppressLint("SetJavaScriptEnabled", "ViewConstructor", "RequiresFeature")
class Web(ctx: Context, val b: Browser, val tab: Tab) : WebView(ctx) {
    companion object {
        const val STATE = "WEBVIEW_CHROMIUM_STATE"
        fun has(f: String) = WebViewFeature.isFeatureSupported(f)
        val canBePrivate get() = has(WebViewFeature.MULTI_PROFILE)
        /** Never handed to other apps: they run code or read files. */
        private val UNSAFE = setOf("javascript", "data", "file", "content", "blob", "about", "jar", "vbscript", "filesystem", "android-app", "chrome", "khoj")
    }

    /** The site the visible page belongs to. Read by WebView's network threads. */
    @Volatile var page = ""
    @Volatile private var asked = ""
    private val scripts = LinkedHashMap<String, List<ScriptHandler>>()
    private var pullFrom = -1f
    private var fallback: String? = null; private var retried = ""; private var again = false
    var blobWanted: Pair<String, String>? = null
    var opener = ""

    init {
        if (tab.private) WebViewCompat.setProfile(this, b.privateProfile())      // has to come before anything else
        settings.apply {
            javaScriptEnabled = true; domStorageEnabled = true; databaseEnabled = true
            allowFileAccess = false; allowContentAccess = false; mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW
            setSupportMultipleWindows(true); javaScriptCanOpenWindowsAutomatically = false; mediaPlaybackRequiresUserGesture = true
            setSupportZoom(true); builtInZoomControls = true; displayZoomControls = false; useWideViewPort = true; loadWithOverviewMode = true
        }
        if (has(WebViewFeature.REQUESTED_WITH_HEADER_ALLOW_LIST)) WebSettingsCompat.setRequestedWithHeaderOriginAllowList(settings, emptySet())   // asks WebView not to tell sites the app's name; some versions do it anyway. Sending the header empty makes sites such as IRCTC refuse the page
        cookies().setAcceptThirdPartyCookies(this, b.prefs.cookies3p)
        ViewCompat.setOnApplyWindowInsetsListener(this) { _, _ -> WindowInsetsCompat.CONSUMED }      // the frame around the page already makes room
        webViewClient = Client(); webChromeClient = Chrome()
        setDownloadListener { url, agent, disposition, mime, size -> b.offerDownload(this, url, agent, disposition, mime ?: "", size) }
        setOnLongClickListener { longPress() }
        if (has(WebViewFeature.WEB_MESSAGE_LISTENER) && has(WebViewFeature.DOCUMENT_START_SCRIPT)) {
            WebViewCompat.addWebMessageListener(this, "khojBridge", setOf("*")) { _, m, origin, main, reply -> heard(m.data ?: "", origin.host ?: "", main) { reply.postMessage(it) } }
            WebViewCompat.addDocumentStartJavaScript(this, b.phoneScript, setOf("*"))
        }
        resetScripts(); look()
    }

    fun cookies(): CookieManager = if (tab.private) WebViewCompat.getProfile(this).cookieManager else CookieManager.getInstance()

    fun look() {
        val p = b.prefs; val full = page in p.desktop; val version = Regex("Chrome/(\\d+)").find(WebSettings.getDefaultUserAgent(context))?.groupValues?.get(1) ?: "130"
        // the name every Chromium browser gives: sites refuse or cripple sign-in for an app's embedded view, and a rare name makes people easy to follow
        settings.userAgentString = "Mozilla/5.0 (${if (full) "X11; Linux x86_64" else "Linux; Android 10; K"}) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/$version.0.0.0 ${if (full) "" else "Mobile "}Safari/537.36"
        if (has(WebViewFeature.USER_AGENT_METADATA)) runCatching {
            fun brand(n: String, v: String) = UserAgentMetadata.BrandVersion.Builder().setBrand(n).setMajorVersion(v).setFullVersion("$v.0.0.0").build()
            WebSettingsCompat.setUserAgentMetadata(settings, UserAgentMetadata.Builder().setBrandVersionList(listOf(brand("Chromium", version), brand("Not-A.Brand", "24"))).setFullVersion("$version.0.0.0")
                .setPlatform(if (full) "Linux" else "Android").setPlatformVersion("").setArchitecture("").setModel("").setMobile(!full).build())
        }
        settings.textZoom = p.zoom; settings.javaScriptEnabled = page !in p.noScript
        if (has(WebViewFeature.ALGORITHMIC_DARKENING)) WebSettingsCompat.setAlgorithmicDarkeningAllowed(settings, p.darkPages)
    }

    // page scripts ----------------------------------------------------------------------------------
    fun resetScripts() { scripts.values.flatten().forEach { it.remove() }; scripts.clear(); listOf("m.youtube.com", "www.youtube.com", "www.youtube-nocookie.com").forEach(::prepare); if (page.isNotEmpty()) prepare(page) }

    /** Puts a site's anti-ad scripts in place before its page starts. */
    private fun prepare(host: String) {
        if (host.isEmpty() || host in scripts || !has(WebViewFeature.DOCUMENT_START_SCRIPT)) return
        val bare = host.removePrefix("www.").removePrefix("m.")
        for (h in setOf(host, bare, "www.$bare", "m.$bare")) if (h !in scripts) {
            val code = b.shield.scriptFor(h)
            scripts[h] = if (code.isEmpty()) emptyList() else runCatching { listOf(WebViewCompat.addDocumentStartJavaScript(this, code, setOf("https://$h", "http://$h"))) }.getOrDefault(emptyList())
        }
        while (scripts.size > 60) { val k = scripts.keys.firstOrNull { "youtube" !in it && it != host } ?: break; scripts.remove(k)?.forEach { it.remove() } }
    }

    private fun heard(data: String, host: String, main: Boolean, reply: (String) -> Unit) {
        val m = runCatching { JSONObject(data) }.getOrNull() ?: return
        when (m.optString("t")) {
            "start", "names" -> {
                if (!b.shield.on(page)) { reply("""{"off":1}"""); return }
                val names = m.optJSONArray("v")?.let { a -> List(minOf(a.length(), 4000)) { a.optString(it) } }
                val css = b.shield.hide(host, names)
                if (css.isNotEmpty()) reply(JSONObject().put("hide", JSONArray(css)).toString())
            }
            "file" -> if (main) blobWanted?.let { (token, name) ->      // only what the person agreed to save
                if (m.optString("k") == token) { blobWanted = null; b.saveBytes(name, m.optString("m"), Base64.decode(m.optString("d"), Base64.DEFAULT)) }
            }
        }
    }

    // going places ---------------------------------------------------------------------------------
    fun open(url: String) {
        var to = if (b.prefs.cleanLinks) Urls.clean(url) else url; val host = Urls.host(to); fallback = null
        if (upgradable(to, host)) { fallback = to; to = "https" + to.substring(4) }
        tab.error = null; asked = host; prepare(host); desk(host); tab.loading = true; tab.progress = 5; loadUrl(to)
    }
    private fun upgradable(url: String, host: String) = b.prefs.https && url.startsWith("http://", true) && !Urls.isHome(host) && host !in b.plainOk && ':' !in url.substringAfter("://").substringBefore('/')
    private fun desk(host: String) { if (host != page) { page = host; look() } }

    override fun onOverScrolled(x: Int, y: Int, cx: Boolean, cy: Boolean) { super.onOverScrolled(x, y, cx, cy); if (cy && y == 0 && scrollY == 0 && down) canPull = true }
    private var down = false; private var canPull = false
    override fun onScrollChanged(l: Int, t: Int, ol: Int, ot: Int) { super.onScrollChanged(l, t, ol, ot); b.scrolled(t, t - ot) }
    @SuppressLint("ClickableViewAccessibility")
    override fun onTouchEvent(e: MotionEvent): Boolean {
        when (e.actionMasked) {
            MotionEvent.ACTION_DOWN -> { down = true; canPull = false; pullFrom = -1f }
            MotionEvent.ACTION_POINTER_DOWN -> { down = false; canPull = false; b.pull = 0f }
            MotionEvent.ACTION_MOVE -> if (canPull) { if (pullFrom < 0) pullFrom = e.y; b.pull = ((e.y - pullFrom) / resources.displayMetrics.density / 110f).coerceIn(0f, 1.4f) }
            MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> { if (canPull && b.pull >= 1f && e.actionMasked == MotionEvent.ACTION_UP) { performHapticFeedback(android.view.HapticFeedbackConstants.LONG_PRESS); b.reload(tab) }; down = false; canPull = false; b.pull = 0f }
        }
        return super.onTouchEvent(e)
    }

    private fun longPress(): Boolean {
        val r = hitTestResult; val x = r.extra ?: return false
        when (r.type) {
            HitTestResult.SRC_ANCHOR_TYPE -> b.sheet = Sheet.Link(x, null)
            HitTestResult.IMAGE_TYPE -> b.sheet = Sheet.Link(null, x)
            HitTestResult.SRC_IMAGE_ANCHOR_TYPE -> requestFocusNodeHref(android.os.Handler(android.os.Looper.getMainLooper()) { m -> b.sheet = Sheet.Link(m.data.getString("url"), m.data.getString("src") ?: x); true }.obtainMessage())
            HitTestResult.PHONE_TYPE, HitTestResult.EMAIL_TYPE, HitTestResult.GEO_TYPE -> b.copy(x)
            else -> return false
        }
        return true
    }

    fun sync() { tab.canBack = canGoBack(); tab.canForward = canGoForward() }

    fun pack(): ByteArray? = Bundle().let { runCatching { saveState(it) }; it.getByteArray(STATE) }
    fun unpack(state: ByteArray) = restoreState(Bundle().apply { putByteArray(STATE, state) }) != null

    private inner class Client : WebViewClient() {
        override fun shouldOverrideUrlLoading(v: WebView, r: WebResourceRequest): Boolean {
            val url = r.url.toString()
            if (!r.isForMainFrame) return !Urls.isWeb(url) && Urls.scheme(url) !in setOf("about", "blob", "data", "javascript")
            if (Urls.isWeb(url)) {
                val host = Urls.host(url)
                if (opener.isNotEmpty() && b.shield.isPopupAd(url, opener)) { b.say("Blocked a pop-up ad"); post { b.close(tab, undo = false) }; return true }
                if (Urls.reachesHome(page, host) && b.prefs.home && page.isNotEmpty()) { b.say("Stopped $page from opening $host on your home network"); return true }
                val better = if (b.prefs.cleanLinks && r.method == "GET") Urls.clean(url) else url
                if (upgradable(better, host)) { if (r.isRedirect) { tab.loading = false; tab.error = PageError("plain", host, better) } else open(better); return true }
                if (better != url && !r.isRedirect) { open(better); return true }
                asked = host; prepare(host); if ((host in b.prefs.desktop) != (page in b.prefs.desktop) || (host in b.prefs.noScript) != (page in b.prefs.noScript)) { open(better); return true }
                return false
            }
            external(url, r.hasGesture()); return true
        }

        /** Links that want another app: always asked, never sent to a part of an app that is not meant for links. */
        private fun external(url: String, tapped: Boolean) {
            if (Urls.scheme(url) in UNSAFE) return
            val i = runCatching { Intent.parseUri(url, if (url.startsWith("intent:")) Intent.URI_INTENT_SCHEME else 0) }.getOrNull() ?: return
            val back = i.getStringExtra("browser_fallback_url")?.takeIf { Urls.isWeb(it) }
            val data = i.data
            if (data?.scheme?.lowercase() in setOf("file", "content", "javascript")) return
            val clean = Intent(if (i.action in setOf(Intent.ACTION_DIAL, Intent.ACTION_SENDTO)) i.action else Intent.ACTION_VIEW, data).addCategory(Intent.CATEGORY_BROWSABLE).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK).setPackage(i.`package`)
            if (clean.`package` == context.packageName) return
            if (context.packageManager.resolveActivity(clean, 0) == null) { if (back != null) open(back) else if (tapped) b.say("No app on this phone opens that link"); return }
            b.sheet = Sheet.Ask("Open another app?", "${page.ifEmpty { "This page" }} wants to open ${clean.resolveActivity(context.packageManager)?.packageName?.let { n -> runCatching { context.packageManager.run { getApplicationLabel(getApplicationInfo(n, 0)) } }.getOrNull() } ?: "another app"}.", "Open") {
                if (it) runCatching { context.startActivity(clean) }.onFailure { b.say("That app could not be opened") } else back?.let(::open)
            }
        }

        override fun shouldInterceptRequest(v: WebView, r: WebResourceRequest): WebResourceResponse? {
            val url = r.url.toString(); val host = Urls.host(url)
            if (r.isForMainFrame) {
                b.shield.waitReady(); asked = host
                if (b.shield.isBad(host)) { post { tab.error = PageError("bad", host, url) }; return WebResourceResponse("text/html", "utf-8", ByteArrayInputStream(ByteArray(0))) }
                return null
            }
            // between a redirect and the new page, the referrer knows better which site is asking
            val from = r.requestHeaders["Referer"]?.let(Urls::host).orEmpty()
            val site = if (from.isNotEmpty() && Filters.siteOf(from) == Filters.siteOf(asked)) asked else page.ifEmpty { asked }
            val out = b.shield.answer(r, site)
            if (out != null) tab.blockedNow.incrementAndGet()
            return out
        }

        override fun onPageStarted(v: WebView, url: String, icon: Bitmap?) {
            val host = Urls.host(url); asked = host
            if (host != page) { page = host; look() }
            tab.blockedNow.set(0); tab.blocked = 0; tab.reader = false; tab.icon = null; tab.loading = true; tab.progress = 5
            if (Urls.isWeb(url)) { tab.url = url; if (tab.error?.url != url && tab.error?.kind != "bad") tab.error = null }
            tab.title = ""; sync(); b.showBar()
            if (host !in scripts) { prepare(host); b.shield.scriptFor(host).let { if (it.isNotEmpty()) evaluateJavascript(it, null) } }
        }
        override fun doUpdateVisitedHistory(v: WebView, url: String, reload: Boolean) {
            if (Urls.isWeb(url)) { tab.url = url; if (!reload && !tab.private && tab.error == null) b.store.visited(url, "") }
            sync()
        }
        override fun onPageCommitVisible(v: WebView, url: String) { if (tab.error?.kind == "wait" && !again) tab.error = null }
        override fun onPageFinished(v: WebView, url: String) {
            if (again) return
            tab.loading = false; tab.progress = 100; if (tab.title.isBlank() && tab.error == null) tab.title = v.title.orEmpty(); tab.blocked = tab.blockedNow.get(); b.shield.flush(); fallback = null; sync(); b.saveSoon() }
        override fun onReceivedError(v: WebView, r: WebResourceRequest, e: WebResourceError) {
            if (!r.isForMainFrame) return
            val url = r.url.toString(); val plain = fallback
            if (plain != null) { fallback = null; tab.error = PageError("plain", Urls.host(plain), plain); return }
            if (e.errorCode == ERROR_HOST_LOOKUP && retried != url) { retried = url; again = true; tab.error = PageError("wait", Urls.host(url), url); postDelayed({ if (tab.web === this@Web) { again = false; tab.loading = true; loadUrl(url) } }, 700); return }     // name servers drop the odd question
            retried = ""; tab.loading = false; if (e.description == "net::ERR_ABORTED") return
            tab.error = PageError(when (e.errorCode) { ERROR_HOST_LOOKUP -> if (b.online()) "name" else "offline"; ERROR_TIMEOUT -> "slow"; ERROR_CONNECT, ERROR_IO -> if (b.online()) "refused" else "offline"; else -> "other" }, Urls.host(url), url, e.description?.toString().orEmpty())
        }
        @SuppressLint("WebViewClientOnReceivedSslError")
        override fun onReceivedSslError(v: WebView, h: SslErrorHandler, e: SslError) {
            val host = Urls.host(e.url)
            if (b.certOk[host] == e.certificate.toString()) { h.proceed(); return }
            h.cancel(); if (host == asked || host == page) tab.loading = false
            // a broken certificate of a picture or advert only costs that part; the page itself gets a full warning
            if (host == asked || host == page) {
                val plain = fallback; fallback = null
                tab.error = if (plain != null) PageError("plain", host, plain) else PageError("cert", host, e.url, when (e.primaryError) { SslError.SSL_EXPIRED -> "It has expired."; SslError.SSL_DATE_INVALID -> "It has expired, or the date on your phone is wrong."; SslError.SSL_IDMISMATCH -> "It belongs to another site."; SslError.SSL_NOTYETVALID -> "It is not valid yet. Check your phone's date."
                    SslError.SSL_UNTRUSTED -> "It was made by someone your phone does not trust."; else -> "It is broken." }, e.certificate.toString())
            }
        }
        override fun onReceivedHttpAuthRequest(v: WebView, h: HttpAuthHandler, host: String, realm: String) { b.sheet = Sheet.Login(host, realm) { n, p -> if (n == null) h.cancel() else h.proceed(n, p) } }
        override fun onRenderProcessGone(v: WebView, d: RenderProcessGoneDetail): Boolean { b.crashed(this@Web, d.didCrash()); return true }
    }

    private inner class Chrome : WebChromeClient() {
        override fun onProgressChanged(v: WebView, p: Int) { tab.progress = p; if (p == 100 && !again) tab.loading = false; tab.blocked = tab.blockedNow.get() }
        override fun onReceivedTitle(v: WebView, t: String?) { if (tab.error == null && !t.isNullOrBlank()) { tab.title = t; if (!tab.private) b.store.titled(tab.url, t) } }
        override fun onReceivedIcon(v: WebView, i: Bitmap?) { tab.icon = i; if (i != null && !tab.private) b.icons.put(Urls.host(tab.url), i) }
        override fun onCreateWindow(v: WebView, dialog: Boolean, gesture: Boolean, m: Message): Boolean {
            if (!gesture) { b.say("Blocked a pop-up"); return false }
            val t = b.newTab(private = tab.private, opener = tab); val w = t.wake(b); w.opener = page
            (m.obj as WebViewTransport).webView = w; m.sendToTarget(); t.url = "about:blank"; b.select(t); return true
        }
        override fun onCloseWindow(v: WebView) { if (tab.opener != null) b.close(tab, undo = false) }
        override fun onShowCustomView(v: View, c: CustomViewCallback) { b.video?.second?.onCustomViewHidden(); b.video = v to c }
        override fun onHideCustomView() { b.video = null }
        override fun onShowFileChooser(v: WebView, c: ValueCallback<Array<android.net.Uri>>, p: FileChooserParams): Boolean = b.pickFiles(c, p)
        override fun onGeolocationPermissionsShowPrompt(origin: String, c: GeolocationPermissions.Callback) = b.askSite(tab, Urls.host(origin), listOf("location")) { c.invoke(origin, it, false) }
        override fun onPermissionRequest(r: PermissionRequest) {
            val kinds = r.resources.mapNotNull { when (it) { PermissionRequest.RESOURCE_VIDEO_CAPTURE -> "camera"; PermissionRequest.RESOURCE_AUDIO_CAPTURE -> "microphone"; PermissionRequest.RESOURCE_PROTECTED_MEDIA_ID -> "protected media"; else -> null } }
            if (kinds.size != r.resources.size || kinds.isEmpty()) { r.deny(); return }
            b.askSite(tab, r.origin.host.orEmpty(), kinds) { if (it) r.grant(r.resources) else r.deny() }
        }
        override fun onPermissionRequestCanceled(r: PermissionRequest) { if (b.sheet is Sheet.Ask) b.sheet = null }
        override fun getDefaultVideoPoster(): Bitmap = Bitmap.createBitmap(1, 1, Bitmap.Config.ARGB_8888)
    }
}
