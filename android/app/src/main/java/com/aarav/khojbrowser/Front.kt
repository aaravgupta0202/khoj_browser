package com.aarav.khojbrowser

import androidx.compose.animation.*
import androidx.compose.animation.core.*
import androidx.compose.foundation.*
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextRange
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.TextFieldValue
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import org.json.JSONArray
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder
import java.time.LocalTime
import java.time.format.DateTimeFormatter

/** Address, tabs and menu. Swipe it sideways to change tabs, up to see them all. */
@Composable
fun Bar(b: Browser, t: Tab) {
    val c = MaterialTheme.colorScheme; val home = t.url.isEmpty()
    Box(Modifier.fillMaxSize().background(if (home) Color.Transparent else c.surfaceContainerLow)) {
        val p by animateFloatAsState(t.progress / 100f, tween(260), label = "progress"); val seen by animateFloatAsState(if (t.loading && t.progress < 100) 1f else 0f, tween(300), label = "seen")
        if (b.finding) { FindBar(b); return@Box }
        Row(Modifier.fillMaxSize().padding(horizontal = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            if (home) Spacer(Modifier.weight(1f)) else {
                var drag by remember { mutableFloatStateOf(0f) }; val x by animateFloatAsState(drag, soft(), label = "drag")
                Row(Modifier.weight(1f).padding(start = 6.dp).height(44.dp).graphicsLayer { translationX = x * .5f }.clip(RoundedCornerShape(22.dp)).background(c.surfaceContainerHighest)
                    .pointerInput(t.id) { detectHorizontalDragGestures(onDragEnd = { val d = drag; drag = 0f; if (kotlin.math.abs(d) > 130) { val l = b.tabs.filter { it.private == t.private }; l.getOrNull(l.indexOf(t) + if (d < 0) 1 else -1)?.let(b::select) } }, onDragCancel = { drag = 0f }) { _, d -> drag += d } }
                    .clickable(onClickLabel = "Change the address") { b.screen = Screen.Address }, verticalAlignment = Alignment.CenterVertically) {
                    val host = Urls.host(t.url); val on = b.shield.on(host); val open = t.url.startsWith("http://") || t.error?.kind == "cert"
                    Row(Modifier.fillMaxHeight().clip(RoundedCornerShape(22.dp)).clickable(onClickLabel = "Protection on this site") { b.sheet = Sheet.Site }.padding(start = 12.dp, end = 7.dp).semantics { contentDescription = if (open) "Not secure" else "Site protection" }, verticalAlignment = Alignment.CenterVertically) {
                        Icon(if (open) R.drawable.ic_lock_open else if (on) R.drawable.ic_shield_check else R.drawable.ic_shield, null, size = 19.dp, tint = if (open) c.error else if (on) c.primary else c.onSurfaceVariant)
                        AnimatedContent(t.blocked, transitionSpec = { slideInVertically { it } + fadeIn() togetherWith slideOutVertically { -it } + fadeOut() }, label = "count") { if (it > 0 && on && t.error == null) Text("$it", Modifier.padding(start = 5.dp), fontSize = 12.sp, color = c.primary, fontWeight = FontWeight.SemiBold) }
                    }
                    Text(Urls.shown(t.url), Modifier.weight(1f), maxLines = 1, overflow = TextOverflow.StartEllipsis, fontSize = 15.sp)
                    IconButton({ if (t.loading) t.web?.stopLoading().also { t.loading = false } else b.reload(t) }, Modifier.size(38.dp, 44.dp)) { AnimatedContent(t.loading, label = "reload") { Icon(if (it) R.drawable.ic_x else R.drawable.ic_refresh_cw, if (it) "Stop" else "Reload", size = 18.dp, tint = c.onSurfaceVariant) } }
                }
            }
            Tool(R.drawable.ic_plus, "New tab") { b.openNew(private = t.private) }
            val n = b.tabs.count { it.private == t.private }
            Box(Modifier.size(48.dp).tap("Show all tabs") { b.showTabs() }.semantics { contentDescription = "$n tabs open" }, Alignment.Center) {
                Box(Modifier.size(24.dp).border(2.dp, c.onSurface, RoundedCornerShape(7.dp)), Alignment.Center) { AnimatedContent(n, transitionSpec = { slideInVertically { it } + fadeIn() togetherWith slideOutVertically { -it } + fadeOut() }, label = "tabs") { Text(if (it > 99) "∞" else "$it", fontSize = 11.sp, fontWeight = FontWeight.Bold, lineHeight = 12.sp) } }
            }
            Tool(R.drawable.ic_ellipsis_vertical, "Menu") { b.sheet = Sheet.Menu }
        }
        if (seen > 0f) Box(Modifier.align(if (b.prefs.barTop) Alignment.BottomStart else Alignment.TopStart).fillMaxWidth(p.coerceIn(.04f, 1f)).height(3.dp).graphicsLayer { alpha = seen }.background(Brush.horizontalGradient(listOf(c.primary.copy(alpha = .4f), c.primary)), RoundedCornerShape(2.dp)))
    }
}

@Composable
private fun FindBar(b: Browser) {
    var q by remember { mutableStateOf("") }; val f = remember { FocusRequester() }
    LaunchedEffect(Unit) { f.requestFocus() }
    Row(Modifier.fillMaxSize().padding(horizontal = 8.dp), verticalAlignment = Alignment.CenterVertically) {
        Input(q, { q = it; b.find(it) }, "Find in page", Modifier.weight(1f).focusRequester(f), KeyboardOptions(imeAction = ImeAction.Search)) { b.current?.web?.findNext(true) }
        Text(if (q.isEmpty()) "" else "${b.found.first}/${b.found.second}", Modifier.padding(horizontal = 6.dp), style = MaterialTheme.typography.bodySmall)
        Tool(R.drawable.ic_chevron_up, "Previous") { b.current?.web?.findNext(false) }; Tool(R.drawable.ic_chevron_down, "Next") { b.current?.web?.findNext(true) }; Tool(R.drawable.ic_x, "Close search") { b.stopFind() }
    }
}

@Composable
fun Input(value: String, change: (String) -> Unit, hint: String, m: Modifier = Modifier, keys: KeyboardOptions = KeyboardOptions.Default, secret: Boolean = false, lines: Int = 1, done: () -> Unit = {}) {
    val c = MaterialTheme.colorScheme
    BasicTextField(value, change, m.fillMaxWidth(), textStyle = MaterialTheme.typography.bodyLarge.copy(color = c.onSurface), cursorBrush = SolidColor(c.primary), singleLine = lines == 1, maxLines = lines, keyboardOptions = keys, keyboardActions = KeyboardActions { done() },
        visualTransformation = if (secret) androidx.compose.ui.text.input.PasswordVisualTransformation() else androidx.compose.ui.text.input.VisualTransformation.None) { inner ->
        Box(Modifier.heightIn(min = 46.dp).clip(RoundedCornerShape(23.dp)).background(c.surfaceContainerHighest).padding(horizontal = 18.dp, vertical = 11.dp), Alignment.CenterStart) { if (value.isEmpty()) Text(hint, color = c.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.bodyLarge); inner() }
    }
}

// start page ---------------------------------------------------------------------------------------------
@Composable
fun Home(b: Browser, t: Tab) {
    val c = MaterialTheme.colorScheme; val wide = LocalConfiguration.current.run { screenHeightDp < 480 }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 24.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        Spacer(Modifier.height(if (wide) 12.dp else 64.dp))
        if (t.private) {
            Icon(R.drawable.ic_hat_glasses, null, size = 46.dp, tint = c.primary); Spacer(Modifier.height(14.dp)); Text("Private tab", style = MaterialTheme.typography.headlineSmall)
            Text("Khoj forgets these pages, sign-ins and cookies when you close the last private tab. Downloads stay. Your network and the sites you visit can still see you.", Modifier.padding(top = 8.dp, bottom = 24.dp), textAlign = TextAlign.Center, style = MaterialTheme.typography.bodyMedium, color = c.onSurfaceVariant)
        } else {
            if (b.prefs.clock) { var now by remember { mutableStateOf(LocalTime.now()) }; LaunchedEffect(Unit) { while (true) { now = LocalTime.now(); delay(60_000L - (now.second * 1000L)) } }
                Text(now.format(DateTimeFormatter.ofPattern(if (android.text.format.DateFormat.is24HourFormat(b.app)) "HH:mm" else "h:mm")), fontSize = 68.sp, fontWeight = FontWeight.Light, lineHeight = 74.sp) }
            Image(androidx.compose.ui.res.painterResource(R.drawable.logo_word), "Khoj", Modifier.height(34.dp).padding(top = 4.dp), colorFilter = androidx.compose.ui.graphics.ColorFilter.tint(c.onSurface.copy(alpha = .85f))); Spacer(Modifier.height(26.dp))
        }
        Row(Modifier.widthIn(max = 560.dp).fillMaxWidth().tap("Search or type an address") { b.screen = Screen.Address }.clip(RoundedCornerShape(28.dp)).background(c.onSurface.copy(alpha = if (LocalLook.current.dark) .13f else .08f)).height(56.dp).padding(horizontal = 20.dp), verticalAlignment = Alignment.CenterVertically) {
            Icon(R.drawable.ic_search, null, tint = c.onSurfaceVariant); Spacer(Modifier.width(14.dp)); Text("Search or type an address", color = c.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
        if (!t.private) { Tiles(b); Spacer(Modifier.height(20.dp)); Protection(b) }
        Spacer(Modifier.height(24.dp))
    }
}

@OptIn(ExperimentalFoundationApi::class, ExperimentalLayoutApi::class)
@Composable
private fun Tiles(b: Browser) {
    val marks = b.store.marksVersion; val hidden = b.prefs.hiddenTop
    val list by produceState(emptyList<Pair<String, String>>(), marks, hidden) {
        value = withContext(Dispatchers.IO) {
            val m = b.store.marks(0).filter { !it.folder }.take(8).map { it.url!! to it.title }; val have = m.map { Urls.host(it.first) }.toSet()
            (m + b.store.top(20).filter { Urls.host(it.url) !in hidden && Urls.host(it.url) !in have }.map { it.url to Urls.shown(it.url).substringBeforeLast('.') }).take(8)
        }
    }
    FlowRow(Modifier.widthIn(max = 560.dp).fillMaxWidth().padding(top = 26.dp), maxItemsInEachRow = 4) {
        list.forEach { (url, name) ->
            Column(Modifier.weight(1f).combinedClickable(onLongClickLabel = "More", onLongClick = { b.sheet = Sheet.Link(url, null) }) { b.go(url) }.padding(vertical = 10.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                Box(Modifier.size(54.dp).clip(RoundedCornerShape(18.dp)).background(MaterialTheme.colorScheme.onSurface.copy(alpha = .09f)), Alignment.Center) { SiteIcon(b, url, 28.dp) }
                Text(name, Modifier.padding(top = 7.dp, start = 4.dp, end = 4.dp), maxLines = 1, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        repeat((4 - list.size % 4) % 4) { Spacer(Modifier.weight(1f)) }
    }
}

@Composable
private fun Protection(b: Browser) {
    val c = MaterialTheme.colorScheme; val n by animateIntAsState(b.prefs.blocked.coerceAtMost(Int.MAX_VALUE.toLong()).toInt(), tween(900, easing = FastOutSlowInEasing), label = "blocked")
    Row(Modifier.widthIn(max = 560.dp).fillMaxWidth().clip(RoundedCornerShape(22.dp)).background(c.onSurface.copy(alpha = .06f)).padding(18.dp), verticalAlignment = Alignment.CenterVertically) {
        Icon(if (b.prefs.shield) R.drawable.ic_shield_check else R.drawable.ic_shield, null, tint = c.primary, size = 26.dp); Spacer(Modifier.width(16.dp))
        Column(Modifier.weight(1f)) {
            Text(if (!b.prefs.shield) "Blocking is off" else if (n == 0) "Ads and trackers are blocked" else "${"%,d".format(n)} ads and trackers blocked", style = MaterialTheme.typography.titleSmall)
            if (b.shield.status != "Up to date" && b.prefs.shield) Text(if (b.shield.status == "Updating" && b.shield.rules == 0) "Getting the filter lists for the first time" else b.shield.status, style = MaterialTheme.typography.bodySmall, color = c.onSurfaceVariant)
        }
        if (b.shield.status == "Updating") CircularProgressIndicator(Modifier.size(20.dp), strokeWidth = 2.dp)
    }
}

// typing an address -----------------------------------------------------------------------------------------
@Composable
fun AddressScreen(b: Browser, t: Tab) {
    val c = MaterialTheme.colorScheme; val focus = remember { FocusRequester() }; var q by remember { mutableStateOf(TextFieldValue(t.url, TextRange(0, t.url.length))) }; val typed = if (q.text == t.url) "" else q.text.trim()
    var pages by remember { mutableStateOf(emptyList<Pair<String, String>>()) }; var words by remember { mutableStateOf(emptyList<String>()) }
    LaunchedEffect(Unit) { delay(40); focus.requestFocus() }
    LaunchedEffect(typed) {
        pages = withContext(Dispatchers.IO) { (if (typed.isEmpty()) b.store.history(n = 8).map { it.url to it.title } else b.store.findMarks(typed, 3).filter { !it.folder }.map { it.url!! to it.title } + b.store.suggest(typed).map { it.url to it.title }).distinctBy { it.first }.take(8) }.let { if (t.private && typed.isEmpty()) emptyList() else it }
        if (typed.length < 2 || !b.prefs.suggest || t.private || "://" in typed) words = emptyList() else { delay(180); words = withContext(Dispatchers.IO) { suggestions(typed) } }
    }
    Column(Modifier.fillMaxSize().background(c.background).systemBarsPadding().imePadding()) {
        val field = @Composable {
            Row(Modifier.fillMaxWidth().padding(8.dp), verticalAlignment = Alignment.CenterVertically) {
                Tool(R.drawable.ic_arrow_left, "Back") { b.screen = null }
                BasicTextField(q, { q = it }, Modifier.weight(1f).focusRequester(focus), textStyle = MaterialTheme.typography.bodyLarge.copy(color = c.onSurface), cursorBrush = SolidColor(c.primary), singleLine = true,
                    keyboardOptions = KeyboardOptions(autoCorrectEnabled = false, keyboardType = KeyboardType.Uri, imeAction = ImeAction.Go), keyboardActions = KeyboardActions { b.go(q.text, t) }) { inner ->
                    Row(Modifier.height(48.dp).clip(RoundedCornerShape(24.dp)).background(c.surfaceContainerHighest).padding(start = 18.dp), verticalAlignment = Alignment.CenterVertically) {
                        Box(Modifier.weight(1f)) { if (q.text.isEmpty()) Text("Search or type an address", color = c.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis); inner() }
                        if (q.text.isNotEmpty()) Tool(R.drawable.ic_x, "Clear") { q = TextFieldValue("") }
                    }
                }
                Spacer(Modifier.width(8.dp))
            }
        }
        if (b.prefs.barTop) field()
        LazyColumn(Modifier.weight(1f).fillMaxWidth(), reverseLayout = !b.prefs.barTop) {
            if (typed.isNotEmpty()) item("search") { Entry(typed, "Search with ${b.prefs.engine}", { Icon(R.drawable.ic_search, null) }, Modifier.animateItem()) { b.go((Urls.ENGINES[b.prefs.engine] ?: Urls.ENGINES.values.first()) + URLEncoder.encode(typed, "UTF-8"), t) } }
            else if (t.url.isNotEmpty()) item("this") { Entry(t.name, Urls.shown(t.url), { SiteIcon(b, t.url, own = t.icon, private = t.private) }, end = { Row { Tool(R.drawable.ic_copy, "Copy address") { b.copy(t.url); b.screen = null }; Tool(R.drawable.ic_share_2, "Share") { b.share(t.url, t.name) } } }) }
            items(words, { "w$it" }) { w -> Entry(w, null, { Icon(R.drawable.ic_search, null, tint = c.onSurfaceVariant) }, Modifier.animateItem(), { Tool(R.drawable.ic_arrow_left, "Edit $w", Modifier.graphicsLayer { rotationZ = 45f }, tint = c.onSurfaceVariant) { q = TextFieldValue(w, TextRange(w.length)) } }) { b.go(w, t) } }
            val open = if (typed.length < 2) emptyList() else b.tabs.filter { it !== t && it.private == t.private && it.url.isNotEmpty() && (it.title.contains(typed, true) || it.url.contains(typed, true)) }.take(3)
            items(open, { "t${it.id}" }) { o -> Entry(o.name, "Switch to this tab", { SiteIcon(b, o.url, own = o.icon) }, Modifier.animateItem()) { b.screen = null; b.select(o) } }
            items(pages, { "p${it.first}" }) { (u, n) -> Entry(n.ifBlank { Urls.shown(u) }, u.substringAfter("://").removePrefix("www.").trimEnd('/').take(90), { SiteIcon(b, u) }, Modifier.animateItem()) { b.go(u, t) } }
        }
        if (!b.prefs.barTop) field()
    }
}
private fun suggestions(q: String): List<String> = runCatching {
    val c = URL("https://duckduckgo.com/ac/?type=list&q=" + URLEncoder.encode(q, "UTF-8")).openConnection() as HttpURLConnection; c.connectTimeout = 3000; c.readTimeout = 3000
    JSONArray(c.inputStream.bufferedReader().use { it.readText() }).getJSONArray(1).let { a -> List(minOf(a.length(), 5)) { a.getString(it) } }.filter { it != q }
}.getOrDefault(emptyList())

// when a page cannot be shown ---------------------------------------------------------------------------------
@Composable
fun ErrorPage(b: Browser, t: Tab, e: PageError) {
    if (e.kind == "wait") { Box(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)); return }
    val c = MaterialTheme.colorScheme; val danger = e.kind == "bad" || e.kind == "cert"; var more by remember(e) { mutableStateOf(false) }
    val (title, text) = when (e.kind) {
        "bad" -> "This site is dangerous" to "${e.host} is on a list of sites that steal passwords or spread harmful software. Khoj did not open it."
        "cert" -> "This connection is not private" to "The certificate of ${e.host} is not valid. ${e.detail} Someone could be reading along or showing you a false site."
        "plain" -> "This site has no secure connection" to "${e.host} only answers without encryption. Anyone on your network could read or change what you see there. Do not type passwords or card numbers."
        "name" -> "Site not found" to "There is no site called ${e.host}, or its address could not be looked up. Check the spelling."
        "offline" -> "You are offline" to "Check your Wi-Fi or mobile data."
        "slow" -> "${e.host} took too long" to "The site may be busy or down. Try again in a moment."
        "refused" -> "${e.host} is not answering" to "The site may be down, or your network blocks it."
        "crash" -> "This page keeps stopping" to "It may need more memory than your phone has free. Close other apps, then try again."
        else -> "This page could not be opened" to e.detail.ifEmpty { "Something went wrong." }
    }
    Column(Modifier.fillMaxSize().background(c.background).verticalScroll(rememberScrollState()).padding(32.dp), Arrangement.Center, Alignment.CenterHorizontally) {
        Box(Modifier.size(92.dp).clip(CircleShape).background(if (danger) c.error.copy(alpha = .18f) else c.surfaceContainerHigh), Alignment.Center) { Icon(if (danger || e.kind == "plain") R.drawable.ic_shield_alert else R.drawable.ic_wifi_off, null, size = 40.dp, tint = if (danger) c.error else c.primary) }
        Spacer(Modifier.height(24.dp)); Text(title, style = MaterialTheme.typography.headlineSmall, textAlign = TextAlign.Center); Spacer(Modifier.height(10.dp)); Text(text, style = MaterialTheme.typography.bodyLarge, color = c.onSurfaceVariant, textAlign = TextAlign.Center); Spacer(Modifier.height(26.dp))
        val leave = { t.error = null; if (t.web?.canGoBack() == true) t.web!!.goBack() else b.home(t) }
        if (danger || e.kind == "plain") {
            Button(leave) { Text("Go back") }
            if (e.kind == "plain") TextButton({ b.plainOk.add(e.host); t.error = null; t.web?.open(e.url) }) { Text("Open it anyway") }
            else { TextButton({ more = !more }) { Text(if (more) "Hide details" else "Details") }
                AnimatedVisibility(more) { Column(horizontalAlignment = Alignment.CenterHorizontally) { Text(if (e.kind == "bad") "If you are sure this is a mistake, you can open the site until Khoj restarts." else "If this is your own device or a site you run, you can go on until Khoj restarts.", textAlign = TextAlign.Center, style = MaterialTheme.typography.bodyMedium)
                    TextButton({ if (e.kind == "bad") b.shield.allowedBad.add(e.host) else b.certOk[e.host] = e.cert; t.error = null; t.web?.open(e.url) }) { Text("Open ${e.host} anyway", color = c.error) } } } }
        } else Button({ t.crashes = 0; b.reload(t) }) { Text("Try again") }
    }
}
