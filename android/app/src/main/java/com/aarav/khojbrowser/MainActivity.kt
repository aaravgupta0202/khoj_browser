package com.aarav.khojbrowser

import android.app.SearchManager
import android.app.role.RoleManager
import android.content.Intent
import android.content.pm.ActivityInfo
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.view.ViewGroup
import android.view.WindowManager
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.widget.FrameLayout
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.*
import androidx.compose.animation.core.*
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import kotlinx.coroutines.delay

class MainActivity : ComponentActivity() {
    val b by lazy { (application as KhojApp).browser }
    private var granted: ((Boolean) -> Unit)? = null; private var picked: ValueCallback<Array<Uri>>? = null; private var read: ((String) -> Unit)? = null; private var write: (() -> String)? = null
    private val ask = registerForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { r ->
        val ok = r.isNotEmpty() && r.values.all { it }; granted?.invoke(ok); granted = null; if (!ok) b.say("Android did not give Khoj this permission. You can change that in the phone's settings")
    }
    private val pick = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { r -> picked?.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(r.resultCode, r.data)); picked = null }
    private val load = registerForActivityResult(ActivityResultContracts.OpenDocument()) { u -> val f = read; read = null
        if (u != null && f != null) Browser.pool.execute { runCatching { contentResolver.openInputStream(u)!!.use { val d = it.readNBytesUpTo(20_000_000); f(String(d)) } }.onFailure { b.say("That file could not be read") } } }
    private val store = registerForActivityResult(ActivityResultContracts.CreateDocument("text/html")) { u -> val f = write; write = null
        if (u != null && f != null) Browser.pool.execute { runCatching { contentResolver.openOutputStream(u, "wt")!!.use { it.write(f().toByteArray()) } }.onSuccess { b.say("Saved") }.onFailure { b.say("Could not save the file") } } }
    private val role = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) {}

    fun askAndroid(need: List<String>, done: (Boolean) -> Unit) { granted?.invoke(false); granted = done; ask.launch(need.toTypedArray()) }
    fun pickFiles(c: ValueCallback<Array<Uri>>, p: WebChromeClient.FileChooserParams): Boolean {
        picked?.onReceiveValue(null); picked = c
        val i = p.createIntent().apply { if (p.mode == WebChromeClient.FileChooserParams.MODE_OPEN_MULTIPLE) putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true); val types = p.acceptTypes.filter { '/' in it }; if (types.size > 1) { type = "*/*"; putExtra(Intent.EXTRA_MIME_TYPES, types.toTypedArray()) } else if (types.isEmpty()) type = "*/*" }
        return runCatching { pick.launch(i) }.onFailure { picked = null }.isSuccess
    }
    fun openFile(done: (String) -> Unit) { read = done; runCatching { load.launch(arrayOf("text/html", "*/*")) }.onFailure { b.say("This phone has no file picker") } }
    fun saveFile(name: String, text: () -> String) { write = text; runCatching { store.launch(name) }.onFailure { b.say("This phone has no file picker") } }
    fun isDefault() = Build.VERSION.SDK_INT >= 29 && getSystemService(RoleManager::class.java).isRoleHeld(RoleManager.ROLE_BROWSER)
    fun becomeDefault() {
        val m = if (Build.VERSION.SDK_INT >= 29) getSystemService(RoleManager::class.java) else null
        if (Build.VERSION.SDK_INT >= 29 && m!!.isRoleAvailable(RoleManager.ROLE_BROWSER) && !m.isRoleHeld(RoleManager.ROLE_BROWSER)) role.launch(m.createRequestRoleIntent(RoleManager.ROLE_BROWSER))
        else runCatching { startActivity(Intent(android.provider.Settings.ACTION_MANAGE_DEFAULT_APPS_SETTINGS)) }
    }
    fun dark() = b.prefs.mode == "Dark" || b.prefs.mode == "System" && resources.configuration.uiMode and 0x30 == 0x20

    /** Private tabs stay out of screenshots and the list of recent apps. */
    fun guard() { if (b.current?.private == true || b.privateGrid && b.screen == Screen.Tabs) window.addFlags(WindowManager.LayoutParams.FLAG_SECURE) else window.clearFlags(WindowManager.LayoutParams.FLAG_SECURE) }

    override fun onCreate(saved: Bundle?) {
        setTheme(if (dark()) R.style.Theme_Khoj else R.style.Theme_Khoj_Light)      // pages take "prefers dark" from here
        enableEdgeToEdge(SystemBarStyle.auto(0, 0) { dark() }, SystemBarStyle.auto(0, 0) { dark() })
        super.onCreate(saved)
        b.tabs.forEach { it.sleep() }; b.activity = this
        if (saved == null) take(intent)
        if (b.current?.url?.isNotEmpty() == true) b.current!!.wake(b)
        setContent { App(b, this) }
    }
    override fun onNewIntent(i: Intent) { super.onNewIntent(i); take(i) }
    /** Only web addresses and words to search for are taken from other apps. */
    private fun take(i: Intent) {
        val text = when (i.action) { Intent.ACTION_VIEW -> i.dataString?.takeIf { Urls.isWeb(it) }; Intent.ACTION_WEB_SEARCH -> i.getStringExtra(SearchManager.QUERY); Intent.ACTION_PROCESS_TEXT -> i.getCharSequenceExtra(Intent.EXTRA_PROCESS_TEXT)?.toString()
            Intent.ACTION_SEND -> i.getStringExtra(Intent.EXTRA_TEXT)?.let { t -> Regex("https?://\\S+").find(t)?.value ?: t }; else -> null }
        if (text.isNullOrBlank()) return
        val t = b.current?.takeIf { it.url.isEmpty() && !it.private } ?: b.newTab(); b.sheet = null; b.select(t); b.go(text.take(4000), t)
    }
    override fun onResume() { super.onResume(); b.current?.web?.onResume(); b.current?.web?.resumeTimers() }
    override fun onPause() { super.onPause(); b.leaving(); if (b.video == null) b.current?.web?.onPause() }
    override fun onDestroy() { super.onDestroy(); if (b.activity === this) { b.tabs.forEach { it.sleep() }; b.activity = null } }
    fun full(on: Boolean) = WindowCompat.getInsetsController(window, window.decorView).run {
        systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE; if (on) hide(WindowInsetsCompat.Type.systemBars()) else show(WindowInsetsCompat.Type.systemBars())
        requestedOrientation = if (on) ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE else ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED
        if (on) window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON) else window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
    }
}
private fun java.io.InputStream.readNBytesUpTo(n: Int): ByteArray { val o = java.io.ByteArrayOutputStream(); val buf = ByteArray(65536); while (o.size() < n) { val r = read(buf); if (r < 0) break; o.write(buf, 0, r) }; return o.toByteArray() }

val BAR = 60.dp

@Composable
fun App(b: Browser, a: MainActivity) {
    val tab = b.current ?: return; val private = tab.private || b.privateGrid && b.screen == Screen.Tabs
    LaunchedEffect(private, b.screen) { a.guard() }
    LaunchedEffect(b.shield.version) { if (b.shield.version > 0) b.freshRules() }
    Theme(b.prefs.preset, b.prefs.mode, private) {
        val look = LocalLook.current; val dark = look.dark
        SideEffect { WindowCompat.getInsetsController(a.window, a.window.decorView).run { isAppearanceLightStatusBars = !dark; isAppearanceLightNavigationBars = !dark } }
        BackHandler { when { b.screen == Screen.Address || b.screen != null -> b.screen = null; !b.back() -> if (b.prefs.clearOnExit) b.exit(a) else a.moveTaskToBack(true) } }
        CompositionLocalProvider(LocalContentColor provides MaterialTheme.colorScheme.onSurface) {
            Box(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
                Page(b, tab)
                AnimatedVisibility(b.screen == Screen.Address, enter = fadeIn(tween(160)) + slideInVertically(soft()) { it / 14 }, exit = fadeOut(tween(130))) { AddressScreen(b, tab) }
                AnimatedVisibility(b.screen == Screen.Tabs, enter = fadeIn(tween(180)) + scaleIn(soft(), 1.08f), exit = fadeOut(tween(160)) + scaleOut(tween(200), 1.08f)) { TabsScreen(b) }
                for ((s, body) in listOf<Pair<Screen, @Composable () -> Unit>>(Screen.Bookmarks to { BookmarksScreen(b, a) }, Screen.History to { HistoryScreen(b) }, Screen.Downloads to { DownloadsScreen(b) }, Screen.Settings to { SettingsScreen(b, a) }, Screen.Assistant to { AssistantScreen(b) }))
                    AnimatedVisibility(b.screen == s, enter = slideInHorizontally(soft()) { it / 5 } + fadeIn(tween(170)), exit = slideOutHorizontally(tween(190)) { it / 5 } + fadeOut(tween(160))) { Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) { body() } }
                Toast(b); Sheets(b, a)
                b.video?.let { (v, _) ->
                    DisposableEffect(v) { a.full(true); onDispose { a.full(false) } }
                    AndroidView({ FrameLayout(it).apply { setBackgroundColor(-0x1000000); (v.parent as? ViewGroup)?.removeView(v); addView(v, FrameLayout.LayoutParams(-1, -1)) } }, Modifier.fillMaxSize(), onRelease = { it.removeAllViews() })
                }
            }
        }
    }
}

@Composable
private fun BoxScope.Toast(b: Browser) {
    val t = b.toast; var last by remember { mutableStateOf(t) }; if (t != null) last = t
    LaunchedEffect(t) { if (t != null) { delay(if (t.second != null) 5000 else 2800); if (b.toast === t) b.toast = null } }
    AnimatedVisibility(t != null, Modifier.align(Alignment.BottomCenter).navigationBarsPadding().imePadding().padding(bottom = BAR + 14.dp, start = 16.dp, end = 16.dp), enter = slideInVertically(soft()) { it } + fadeIn(), exit = slideOutVertically { it / 2 } + fadeOut()) {
        Surface(shape = RoundedCornerShape(16.dp), color = MaterialTheme.colorScheme.inverseSurface, contentColor = MaterialTheme.colorScheme.inverseOnSurface, shadowElevation = 6.dp) {
            Row(Modifier.padding(start = 18.dp, end = 8.dp).heightIn(min = 48.dp), verticalAlignment = Alignment.CenterVertically) {
                Text(last?.first ?: "", Modifier.weight(1f, false).padding(vertical = 10.dp), style = MaterialTheme.typography.bodyMedium)
                if (last?.second != null) TextButton({ last?.second?.invoke(); b.toast = null }) { Text("Undo".takeIf { last?.first?.startsWith("Opened") != true } ?: "Show", color = MaterialTheme.colorScheme.inversePrimary) } else Spacer(Modifier.width(10.dp))
            }
        }
    }
}

@Composable
private fun Page(b: Browser, tab: Tab) {
    val top = b.prefs.barTop; val hidden = !b.barShown && tab.url.isNotEmpty() && tab.error == null
    val slide by animateFloatAsState(if (hidden) 1f else 0f, spring(stiffness = Spring.StiffnessMedium), label = "bar")
    // The page is resized once, not on every frame of the bar's movement: before the bar leaves, and after it has come back.
    val room = if (hidden || slide > 0.01f) 0.dp else BAR
    Column(Modifier.fillMaxSize().background(LocalLook.current.brush).statusBarsPadding().imePadding()) {
        Box(Modifier.weight(1f).fillMaxWidth()) {
            Box(Modifier.fillMaxSize().padding(top = if (top) room else 0.dp, bottom = if (top) 0.dp else room)) {
                AnimatedContent(tab.id to tab.url.isEmpty(), transitionSpec = { (fadeIn(tween(200)) + scaleIn(tween(220), .985f)) togetherWith fadeOut(tween(120)) }, label = "page") { (id, home) ->
                    val t = b.tabs.find { it.id == id }
                    if (t != null) { if (home) Home(b, t) else WebFrame(b, t) }
                }
                Pull(b)
            }
            Box(Modifier.align(if (top) Alignment.TopCenter else Alignment.BottomCenter).fillMaxWidth().height(BAR).graphicsLayer { translationY = slide * size.height * if (top) -1 else 1; alpha = 1 - slide * .4f }) { Bar(b, tab) }
        }
        val under by animateColorAsState(if (tab.url.isEmpty() || top) Color.Transparent else MaterialTheme.colorScheme.surfaceContainerLow, label = "under")
        Box(Modifier.fillMaxWidth().background(under)) { Spacer(Modifier.navigationBarsPadding()) }
    }
}

@Composable
private fun WebFrame(b: Browser, t: Tab) = Box(Modifier.fillMaxSize()) {
    AndroidView({ FrameLayout(it) }, Modifier.fillMaxSize(), onRelease = { it.removeAllViews() }) { f ->
        val w = t.web
        if (w != null && f.getChildAt(0) !== w) { f.removeAllViews(); (w.parent as? ViewGroup)?.removeView(w); f.addView(w, FrameLayout.LayoutParams(-1, -1)) } else if (w == null) f.removeAllViews()
    }
    AnimatedVisibility(t.error != null, enter = fadeIn(), exit = fadeOut()) { t.error?.let { ErrorPage(b, t, it) } }
}

@Composable
private fun BoxScope.Pull(b: Browser) {
    val p by animateFloatAsState(b.pull, spring(stiffness = Spring.StiffnessMedium), label = "pull")
    if (p > .02f) Box(Modifier.align(Alignment.TopCenter).graphicsLayer { translationY = (p * 72 - 48).dp.toPx(); alpha = p.coerceAtMost(1f); rotationZ = p * 270 }.size(44.dp).shadow(6.dp, CircleShape).clip(CircleShape).background(if (b.pull >= 1f) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.surfaceContainerHighest), Alignment.Center) {
        Icon(R.drawable.ic_refresh_cw, null, tint = if (b.pull >= 1f) MaterialTheme.colorScheme.onPrimary else MaterialTheme.colorScheme.onSurface)
    }
}
