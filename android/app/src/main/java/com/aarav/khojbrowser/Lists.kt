package com.aarav.khojbrowser

import android.app.DownloadManager
import android.content.Intent
import android.text.format.DateUtils
import android.text.format.Formatter
import androidx.activity.compose.BackHandler
import androidx.compose.animation.*
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext

@Composable
fun Frame(b: Browser, title: String, tools: @Composable RowScope.() -> Unit = {}, back: () -> Unit = { b.screen = null }, body: @Composable ColumnScope.() -> Unit) = Column(Modifier.fillMaxSize().systemBarsPadding().imePadding()) {
    Row(Modifier.fillMaxWidth().padding(4.dp), verticalAlignment = Alignment.CenterVertically) { Tool(R.drawable.ic_arrow_left, "Back", onClick = back); Text(title, Modifier.weight(1f).padding(start = 6.dp), maxLines = 1, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.titleLarge); tools() }
    body()
}

@Composable
fun BookmarksScreen(b: Browser, a: MainActivity) {
    val path = remember { mutableStateListOf<Mark>() }; var q by remember { mutableStateOf("") }; val v = b.store.marksVersion; var menu by remember { mutableStateOf(false) }; val at = path.lastOrNull()?.id ?: 0L
    val list by produceState<List<Mark>?>(null, v, at, q) { value = withContext(Dispatchers.IO) { if (q.isBlank()) b.store.marks(at) else b.store.findMarks(q.trim()) } }
    val up = { if (path.isEmpty()) b.screen = null else path.removeAt(path.size - 1).let {} }
    BackHandler(path.isNotEmpty()) { up() }
    Frame(b, path.lastOrNull()?.title ?: "Bookmarks", {
        Tool(R.drawable.ic_folder_plus, "New folder") { b.sheet = Sheet.EditMark(Mark(0, at, "", null), true) }
        Box { Tool(R.drawable.ic_ellipsis_vertical, "More") { menu = true }
            DropdownMenu(menu, { menu = false }, shape = RoundedCornerShape(18.dp)) {
                DropdownMenuItem({ Text("Import from a file") }, { menu = false; a.openFile { html -> val n = b.store.importMarks(Urls.readBookmarks(html)); b.say(if (n == 0) "No new bookmarks in that file" else "Added $n bookmarks") } }, leadingIcon = { Icon(R.drawable.ic_download, null) })
                DropdownMenuItem({ Text("Export to a file") }, { menu = false; a.saveFile("khoj-bookmarks.html") { b.store.exportMarks() } }, leadingIcon = { Icon(R.drawable.ic_upload, null) })
            } }
    }, up) {
        Input(q, { q = it }, "Search bookmarks", Modifier.padding(horizontal = 16.dp, vertical = 6.dp))
        AnimatedContent(at, Modifier.weight(1f), transitionSpec = { fadeIn() + slideInHorizontally { it / 8 } togetherWith fadeOut() }, label = "folder") { _ ->
            val l = list
            if (l != null && l.isEmpty()) Empty(R.drawable.ic_bookmark, if (q.isBlank()) "Nothing here yet" else "No bookmark matches", if (q.isBlank()) "Open a page, then tap Bookmark in the menu. You can also import a file from another browser." else "Try another word.")
            else LazyColumn(Modifier.fillMaxSize()) {
                items(l.orEmpty(), { it.id }) { m ->
                    Entry(m.title, m.url?.let(Urls::shown), { if (m.folder) Icon(R.drawable.ic_folder, null, tint = MaterialTheme.colorScheme.primary) else SiteIcon(b, m.url!!) }, Modifier.animateItem(), {
                        var open by remember { mutableStateOf(false) }
                        Box { Tool(R.drawable.ic_ellipsis_vertical, "Options for ${m.title}") { open = true }
                            DropdownMenu(open, { open = false }, shape = RoundedCornerShape(18.dp)) {
                                if (m.folder) DropdownMenuItem({ Text("Open all in tabs") }, { open = false; b.store.marks(m.id).filter { !it.folder }.take(30).forEach { b.newTab(it.url!!).title = it.title }; b.saveSoon(); b.say("Opened in the background") }) else DropdownMenuItem({ Text("Open in new tab") }, { open = false; b.openNew(m.url!!) })
                                DropdownMenuItem({ Text("Edit") }, { open = false; b.sheet = Sheet.EditMark(m, false) })
                                DropdownMenuItem({ Text("Delete") }, { open = false; val gone = b.store.dropMark(m); b.say(if (gone.size > 1) "Deleted ${m.title} and ${gone.size - 1} inside it" else "Deleted ${m.title.take(40)}") { b.store.putBack(gone) } })
                            } }
                    }) { if (m.folder) { q = ""; path.add(m) } else b.go(m.url!!) }
                }
            }
        }
    }
}

@Composable
fun HistoryScreen(b: Browser) {
    var q by remember { mutableStateOf("") }; var v by remember { mutableIntStateOf(0) }; val sheet = b.sheet
    val list by produceState<List<Visit>?>(null, q, v, sheet) { value = withContext(Dispatchers.IO) { b.store.history(q.trim()) } }
    Frame(b, "History", { Tool(R.drawable.ic_trash_2, "Clear browsing data") { b.sheet = Sheet.Clear } }) {
        Input(q, { q = it }, "Search history", Modifier.padding(horizontal = 16.dp, vertical = 6.dp)); val l = list
        if (l != null && l.isEmpty()) Empty(R.drawable.ic_history, if (q.isBlank()) "No history yet" else "Nothing found", if (q.isBlank()) "Pages you visit show up here. Private tabs never do." else "Try another word.")
        else LazyColumn(Modifier.weight(1f)) {
            l.orEmpty().groupBy { DateUtils.getRelativeTimeSpanString(it.at, System.currentTimeMillis(), DateUtils.DAY_IN_MILLIS).toString() }.forEach { (day, visits) ->
                item(day) { Heading(day) }
                items(visits, { it.url }) { h -> Entry(h.title.ifBlank { Urls.shown(h.url) }, DateUtils.formatDateTime(b.app, h.at, DateUtils.FORMAT_SHOW_TIME) + "  ·  " + Urls.shown(h.url), { SiteIcon(b, h.url) }, Modifier.animateItem(), { Tool(R.drawable.ic_x, "Remove", tint = MaterialTheme.colorScheme.onSurfaceVariant) { b.store.forget(h.url); v++ } }) { b.go(h.url) } }
            }
        }
    }
}

private class Load(val id: Long, val name: String, val state: Int, val done: Long, val total: Long, val mime: String?, val at: Long)

@Composable
fun DownloadsScreen(b: Browser) {
    val dm = remember { b.app.getSystemService(DownloadManager::class.java) }; var list by remember { mutableStateOf<List<Load>?>(null) }
    fun read(): List<Load> = dm.query(DownloadManager.Query())?.use { c ->
        fun s(n: String): Int = c.getColumnIndexOrThrow(n)
        val l = ArrayList<Load>()
        while (c.moveToNext()) l.add(Load(c.getLong(s("_id")), c.getString(s("title")) ?: "File", c.getInt(s("status")), c.getLong(s("bytes_so_far")), c.getLong(s("total_size")), c.getString(s("media_type")), c.getLong(s("last_modified_timestamp"))))
        l
    }.orEmpty().sortedByDescending { it.id }
    LaunchedEffect(Unit) { while (true) { list = withContext(Dispatchers.IO) { read() }; delay(if (list!!.any { it.state and (DownloadManager.STATUS_RUNNING or DownloadManager.STATUS_PENDING) != 0 }) 500 else 2500) } }
    Frame(b, "Downloads", { Tool(R.drawable.ic_external_link, "Open the phone's Downloads") { runCatching { b.activity?.startActivity(Intent(DownloadManager.ACTION_VIEW_DOWNLOADS)) } } }) {
        val l = list
        if (l != null && l.isEmpty()) Empty(R.drawable.ic_download, "No downloads", "Files you download are kept in your phone's Downloads folder.") else LazyColumn(Modifier.weight(1f)) {
            items(l.orEmpty(), { it.id }) { d ->
                val size = Formatter.formatShortFileSize(b.app, maxOf(d.total, d.done)); val run = d.state == DownloadManager.STATUS_RUNNING
                Column(Modifier.animateItem()) {
                    Entry(d.name, when (d.state) { DownloadManager.STATUS_SUCCESSFUL -> "$size  ·  ${DateUtils.getRelativeTimeSpanString(d.at)}"; DownloadManager.STATUS_FAILED -> "Failed"; DownloadManager.STATUS_PAUSED -> "Waiting for the network"; DownloadManager.STATUS_PENDING -> "Starting"; else -> "${Formatter.formatShortFileSize(b.app, d.done)} of ${if (d.total > 0) size else "unknown size"}" },
                        { Icon(if (d.state == DownloadManager.STATUS_FAILED) R.drawable.ic_info else R.drawable.ic_file, null) }, end = { Tool(R.drawable.ic_trash_2, "Delete ${d.name}", tint = MaterialTheme.colorScheme.onSurfaceVariant) { b.sheet = Sheet.Ask("Delete this file?", d.name, "Delete") { if (it) { dm.remove(d.id); list = read() } } } }) {
                        if (d.state == DownloadManager.STATUS_SUCCESSFUL) runCatching { val u = dm.getUriForDownloadedFile(d.id); if (d.mime == "application/vnd.android.package-archive") b.activity?.startActivity(Intent(DownloadManager.ACTION_VIEW_DOWNLOADS)) else b.activity?.startActivity(Intent(Intent.ACTION_VIEW).setDataAndType(u, d.mime ?: "*/*").addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)) }.onFailure { b.say("No app on this phone opens this file") }
                    }
                    if (run) { val p by animateFloatAsState(if (d.total > 0) d.done.toFloat() / d.total else 0f, label = "load"); if (d.total > 0) LinearProgressIndicator({ p }, Modifier.fillMaxWidth().padding(start = 64.dp, end = 24.dp, bottom = 8.dp)) else LinearProgressIndicator(Modifier.fillMaxWidth().padding(start = 64.dp, end = 24.dp, bottom = 8.dp)) }
                }
            }
        }
    }
}

// assistant -------------------------------------------------------------------------------------------------
/** The bits of Markdown that models use: headings, bold, code, lists. */
@Composable
private fun Marked(text: String) {
    val c = MaterialTheme.colorScheme
    fun line(s: String): AnnotatedString = buildAnnotatedString {
        var i = 0
        for (m in Regex("""\*\*(.+?)\*\*|`([^`]+)`""").findAll(s)) { append(s.substring(i, m.range.first)); if (m.groupValues[1].isNotEmpty()) withStyle(SpanStyle(fontWeight = FontWeight.SemiBold)) { append(m.groupValues[1]) } else withStyle(SpanStyle(fontFamily = FontFamily.Monospace, background = c.surfaceContainerHighest)) { append(m.groupValues[2]) }; i = m.range.last + 1 }
        append(s.substring(i))
    }
    SelectionContainer { Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        text.split("```").forEachIndexed { n, part ->
            if (n % 2 == 1) Text(part.substringAfter('\n', part).trimEnd(), Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp)).background(c.surfaceContainerHighest).horizontalScroll(rememberScrollState()).padding(12.dp), fontFamily = FontFamily.Monospace, style = MaterialTheme.typography.bodySmall)
            else part.trim().split("\n").filter { it.isNotBlank() }.forEach { l ->
                val h = Regex("^#{1,6} ").find(l); val li = Regex("""^\s*(?:[-*•]|(\d+)[.)])\s+""").find(l)
                if (h != null) Text(line(l.substring(h.value.length)), style = MaterialTheme.typography.titleMedium, modifier = Modifier.padding(top = 4.dp))
                else if (li != null) Row { Text(li.groupValues[1].ifEmpty { "•" } + "  ", color = c.primary); Text(line(l.substring(li.value.length)), style = MaterialTheme.typography.bodyLarge) } else Text(line(l), style = MaterialTheme.typography.bodyLarge)
            }
        }
    } }
}

@Composable
fun AssistantScreen(b: Browser) {
    val s = b.assistant; val c = MaterialTheme.colorScheme; var q by remember { mutableStateOf("") }; val state = rememberLazyListState(); val page = b.current?.url?.isNotEmpty() == true; val ready = remember(b.prefs.ai, b.prefs.aiModel, b.prefs.aiBase, b.screen) { s.ready() }
    LaunchedEffect(s.lines.size, s.lines.lastOrNull()?.text?.length) { if (s.lines.isNotEmpty()) state.animateScrollToItem(s.lines.size) }
    fun send(t: String) { if (t.isNotBlank() && !s.busy) { q = ""; s.send(t) } }
    Frame(b, "Assistant", { if (s.lines.isNotEmpty()) Tool(R.drawable.ic_plus, "New chat") { s.reset() }; Tool(R.drawable.ic_settings, "Assistant settings") { b.screen = Screen.Settings } }) {
        if (!ready) { Box(Modifier.weight(1f)) { Column { Box(Modifier.weight(1f)) { Empty(R.drawable.ic_sparkles, "Choose who answers", "Use your own API key for Gemini, OpenAI or OpenRouter, or a model running on your computer for free.") }; Button({ b.screen = Screen.Settings }, Modifier.align(Alignment.CenterHorizontally).padding(bottom = 48.dp)) { Text("Set up the assistant") } } } }
        else {
            LazyColumn(Modifier.weight(1f).fillMaxWidth(), state, PaddingValues(16.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
                if (s.lines.isEmpty()) item { Column(Modifier.fillMaxWidth().padding(top = 40.dp), horizontalAlignment = Alignment.CenterHorizontally) { Icon(R.drawable.ic_sparkles, null, tint = c.primary, size = 38.dp); Spacer(Modifier.height(12.dp)); Text("Ask anything", style = MaterialTheme.typography.titleLarge); Text(b.prefs.aiModel, color = c.onSurfaceVariant, style = MaterialTheme.typography.bodySmall); Spacer(Modifier.height(20.dp))
                    if (page) for (x in listOf("Summarise this page", "Explain this page simply", "What are the key facts here?")) SuggestionChip({ s.usePage = true; send(x) }, { Text(x) }, shape = CircleShape) } }
                items(s.lines) { l -> if (l.mine) Box(Modifier.fillMaxWidth().animateItem()) { Text(l.text, Modifier.align(Alignment.CenterEnd).padding(start = 48.dp).clip(RoundedCornerShape(20.dp, 20.dp, 6.dp, 20.dp)).background(c.primaryContainer).padding(16.dp, 11.dp), style = MaterialTheme.typography.bodyLarge) }
                    else Column(Modifier.fillMaxWidth().animateItem()) { if (l.text.isEmpty()) LinearProgressIndicator(Modifier.width(72.dp).padding(vertical = 12.dp).clip(CircleShape)) else Marked(l.text); if (l.text.isNotEmpty() && !(s.busy && l === s.lines.last())) IconButton({ b.copy(l.text) }, Modifier.size(40.dp)) { Icon(R.drawable.ic_copy, "Copy answer", size = 16.dp, tint = c.onSurfaceVariant) } } }
                if (s.error.isNotEmpty()) item { Text(s.error, Modifier.clip(RoundedCornerShape(16.dp)).background(c.error.copy(alpha = .15f)).padding(16.dp), color = c.error) }
                item("end") { Spacer(Modifier.height(1.dp)) }
            }
            if (page) FilterChip(s.usePage, { s.usePage = !s.usePage }, { Text(if (s.usePage) "Sends ${Urls.shown(b.current!!.url)} along" else "Include this page", maxLines = 1) }, Modifier.padding(start = 16.dp), shape = CircleShape, leadingIcon = { Icon(if (s.usePage) R.drawable.ic_check else R.drawable.ic_file, null, size = 16.dp) })
            Row(Modifier.padding(12.dp, 6.dp), verticalAlignment = Alignment.Bottom) {
                Input(q, { q = it }, "Message", Modifier.weight(1f), KeyboardOptions(imeAction = ImeAction.Default), lines = 5); Spacer(Modifier.width(8.dp))
                FilledIconButton({ if (s.busy) s.stop() else send(q) }, Modifier.size(46.dp), s.busy || q.isNotBlank()) { AnimatedContent(s.busy, label = "send") { Icon(if (it) R.drawable.ic_square else R.drawable.ic_send, if (it) "Stop" else "Send", size = 19.dp) } }
            }
        }
    }
}

// settings ----------------------------------------------------------------------------------------------------
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun Choice(title: String, options: List<String>, now: String, pick: (String) -> Unit) = Column(Modifier.padding(horizontal = 20.dp, vertical = 8.dp)) {
    if (title.isNotEmpty()) Text(title, style = MaterialTheme.typography.bodyLarge)
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) { options.forEach { FilterChip(it == now, { pick(it) }, { Text(it) }, shape = CircleShape) } }
}

@Composable
fun SettingsScreen(b: Browser, a: MainActivity) {
    val p = b.prefs; val c = MaterialTheme.colorScheme; var part by remember { mutableStateOf("") }
    val up = { if (part.isEmpty()) b.screen = null else part = "" }
    BackHandler(part.isNotEmpty()) { part = "" }
    Frame(b, part.ifEmpty { "Settings" }, back = up) {
        AnimatedContent(part, Modifier.weight(1f), transitionSpec = { fadeIn() + slideInHorizontally { if (targetState.isEmpty()) -it / 8 else it / 8 } togetherWith fadeOut() }, label = "part") { at ->
            Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(bottom = 32.dp).wrapContentWidth(Alignment.CenterHorizontally).widthIn(max = 720.dp).fillMaxWidth()) {
                when (at) {
                    "" -> {
                        @Composable fun go(name: String, about: String, icon: Int) = Entry(name, about, { Icon(icon, null, tint = c.primary) }, end = { Icon(R.drawable.ic_chevron_right, null, Modifier.padding(end = 12.dp), c.onSurfaceVariant, 18.dp) }) { part = name }
                        if (!a.isDefault()) Row(Modifier.fillMaxWidth().padding(16.dp).tap { a.becomeDefault() }.clip(RoundedCornerShape(22.dp)).background(LocalLook.current.brush).padding(20.dp), verticalAlignment = Alignment.CenterVertically) { Icon(R.drawable.ic_globe, null, tint = c.primary, size = 28.dp); Spacer(Modifier.width(16.dp)); Column { Text("Make Khoj your browser", style = MaterialTheme.typography.titleMedium); Text("Links from other apps open here, protected.", color = c.onSurfaceVariant, style = MaterialTheme.typography.bodySmall) } }
                        go("Look", "Colours, light or dark, address bar", R.drawable.ic_palette); go("Search", "${p.engine}, suggestions", R.drawable.ic_search); go("Protection", "Ads, trackers, dangerous sites", R.drawable.ic_shield_check); go("Privacy", "Cookies, history, what Khoj forgets", R.drawable.ic_lock)
                        go("Pages", "Text size, dark pages", R.drawable.ic_type); go("Tabs and memory", "What stays open, how much memory", R.drawable.ic_layers); go("Assistant", if (b.assistant.ready()) "${b.assistant.provider.name}, ${p.aiModel}" else "Not set up", R.drawable.ic_sparkles); go("About", "Version ${BuildConfig.VERSION_NAME}", R.drawable.ic_info)
                    }
                    "Look" -> {
                        Heading("Colours"); PRESETS.entries.chunked(4).forEach { row -> Row(Modifier.padding(horizontal = 14.dp)) { row.forEach { (name, x) -> Column(Modifier.weight(1f).clip(RoundedCornerShape(16.dp)).clickable { p.preset = name }.padding(6.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                            Box(Modifier.size(58.dp).clip(RoundedCornerShape(19.dp)).background(androidx.compose.ui.graphics.Brush.linearGradient(listOf(x.a, x.b))).then(if (p.preset == name) Modifier.border(2.5.dp, c.primary, RoundedCornerShape(19.dp)) else Modifier), Alignment.Center) { Box(Modifier.size(20.dp).clip(CircleShape).background(x.accent)) }; Text(name, Modifier.padding(top = 5.dp), style = MaterialTheme.typography.labelMedium) } } } }
                        Choice("Light or dark", listOf("System", "Light", "Dark"), p.mode) { p.mode = it; a.recreate() }
                        Choice("Address bar", listOf("Bottom", "Top"), if (p.barTop) "Top" else "Bottom") { p.barTop = it == "Top" }
                        Toggle("Hide the bar while scrolling", on = p.barHides) { p.barHides = it }; Toggle("Clock on the start page", on = p.clock) { p.clock = it }
                        if (p.hiddenTop.isNotEmpty()) Entry("Show removed sites again", "${p.hiddenTop.size} sites were removed from the start page") { p.hiddenTop = emptySet() }
                    }
                    "Search" -> { Choice("Search with", Urls.ENGINES.keys.toList(), p.engine) { p.engine = it }; Toggle("Suggest searches while typing", "What you type goes to DuckDuckGo, letter by letter. Never in private tabs.", p.suggest) { p.suggest = it } }
                    "Protection" -> {
                        Toggle("Block ads and trackers", "${"%,d".format(p.blocked)} blocked so far", p.shield) { p.shield = it; b.freshRules() }
                        AnimatedVisibility(p.shield) { Column { Heading("What to block"); Shield.LISTS.forEach { (id, l) -> Toggle(l.name, l.about, id in p.lists) { p.lists = b.flip(p.lists, id); b.shield.start(); b.shield.start(false) } } } }
                        Entry("Update the lists now", "${b.shield.status}. ${"%,d".format(b.shield.rules)} rules", { if (b.shield.status == "Updating") CircularProgressIndicator(Modifier.size(20.dp), strokeWidth = 2.dp) else Icon(R.drawable.ic_refresh_cw, null) }) { if (b.shield.status != "Updating") b.shield.start(true) }
                        Heading("Dangers"); Toggle("Warn about dangerous sites", "Sites known to steal passwords or spread harmful software", p.malware) { p.malware = it }; Toggle("Always use secure connections", "Asks before opening a site without encryption", p.https) { p.https = it }
                        Toggle("Protect your home network", "Websites cannot reach your router, printer or other devices", p.home) { p.home = it }
                        if (p.shieldOff.isNotEmpty()) { Heading("Not protected"); p.shieldOff.sorted().forEach { h -> Entry(Urls.shown("https://$h"), "Tap to protect again", { SiteIcon(b, "https://$h") }) { b.toggleShield(h) } } }
                    }
                    "Privacy" -> {
                        Toggle("Block third-party cookies", "Stops companies from following you between sites. Turn off if a sign-in does not work.", !p.cookies3p) { p.cookies3p = !it; b.tabs.forEach { t -> t.web?.let { w -> w.cookies().setAcceptThirdPartyCookies(w, !it) } } }
                        Toggle("Clean links", "Removes parts of addresses that only serve to follow you", p.cleanLinks) { p.cleanLinks = it }; Toggle("Forget everything when I leave", "Going back out of Khoj clears history, cookies and tabs", p.clearOnExit) { p.clearOnExit = it }
                        Entry("Clear browsing data", "History, cookies, stored files", { Icon(R.drawable.ic_trash_2, null) }) { b.sheet = Sheet.Clear }
                    }
                    "Pages" -> {
                        Column(Modifier.padding(horizontal = 20.dp, vertical = 8.dp)) { var z by remember { mutableFloatStateOf(p.zoom.toFloat()) }; Text("Text size: ${z.toInt()}%", style = MaterialTheme.typography.bodyLarge); Slider(z, { z = it }, valueRange = 70f..200f, steps = 12, onValueChangeFinished = { p.zoom = z.toInt(); b.relook() }); Text("Pages will look like this.", fontSize = androidx.compose.ui.unit.TextUnit(16f * z / 100, androidx.compose.ui.unit.TextUnitType.Sp)) }
                        Toggle("Darken bright pages", "For sites without a dark version. Works while Khoj itself is dark.", p.darkPages) { p.darkPages = it; b.relook() }
                        Text("Sites with their own dark version follow Khoj by themselves.", Modifier.padding(20.dp, 6.dp), style = MaterialTheme.typography.bodySmall, color = c.onSurfaceVariant)
                    }
                    "Tabs and memory" -> {
                        Toggle("Reopen tabs at start", on = p.restore) { p.restore = it }; val names = listOf("Fast", "Balanced", "Light"); Choice("Memory", names, names[p.saver.coerceIn(0, 2)]) { p.saver = names.indexOf(it); b.trim() }
                        Text(listOf("Keeps up to 8 pages ready. Best for phones with 8 GB of memory or more.", "Keeps the last 3 pages ready. Others sleep and load again when you open them.", "Keeps only the page in front. Uses the least memory.")[p.saver.coerceIn(0, 2)], Modifier.padding(horizontal = 20.dp), style = MaterialTheme.typography.bodySmall, color = c.onSurfaceVariant)
                        Entry("Pages in memory now", "${b.tabs.count { it.web != null }} of ${b.tabs.size} tabs")
                    }
                    "Assistant" -> AssistantSettings(b)
                    "About" -> {
                        val open = { u: String -> b.screen = null; b.openNew(u) }
                        Row(Modifier.padding(20.dp, 12.dp), verticalAlignment = Alignment.CenterVertically) {
                            Box(Modifier.size(64.dp).clip(RoundedCornerShape(18.dp)), Alignment.Center) { Image(androidx.compose.ui.res.painterResource(R.drawable.logo_back), null, Modifier.requiredSize(96.dp)); Image(androidx.compose.ui.res.painterResource(R.drawable.logo_front), "Khoj", Modifier.requiredSize(96.dp)) }
                            Spacer(Modifier.width(16.dp)); Column { Image(androidx.compose.ui.res.painterResource(R.drawable.logo_word), "Khoj", Modifier.height(34.dp).padding(bottom = 4.dp), colorFilter = androidx.compose.ui.graphics.ColorFilter.tint(c.onSurface)); Text("Version ${BuildConfig.VERSION_NAME}, for Android", color = c.onSurfaceVariant, style = MaterialTheme.typography.bodyMedium) } }
                        Text("“Khoj” is Hindi for search, or discovery. It is a free browser built to be easy to use and shaped by whoever uses it. No accounts, no usage reports.\n\nKhoj is open source under the MIT licence. Anyone can read the code, change it and help to improve it.", Modifier.padding(20.dp, 6.dp), style = MaterialTheme.typography.bodyMedium)
                        Entry("Source code", "github.com/aaravgupta0202/khoj_browser", { Icon(R.drawable.ic_external_link, null) }) { open("https://github.com/aaravgupta0202/khoj_browser") }
                        Heading("Made by Aarav Gupta"); Entry("Portfolio", "aarav-cc.netlify.app", { Icon(R.drawable.ic_globe, null) }) { open("https://aarav-cc.netlify.app/") }; Entry("LinkedIn", "linkedin.com/in/aarav-gupta-230269375", { Icon(R.drawable.ic_external_link, null) }) { open("https://www.linkedin.com/in/aarav-gupta-230269375/") }
                        Heading("Built with"); Entry("Engine", android.webkit.WebView.getCurrentWebViewPackage()?.let { "Android System WebView ${it.versionName}. Keep it updated in the Play Store: that is where security fixes for pages come from." }); Entry("Filter lists", "EasyList, uBlock Origin, Fanboy, HaGeZi. Downloaded from their makers."); Entry("Reader", "Mozilla Readability, Apache License 2.0") }
                }
            }
        }
    }
}

@Composable
private fun AssistantSettings(b: Browser) {
    val p = b.prefs; val s = b.assistant; val c = MaterialTheme.colorScheme; val pro = s.provider; var key by remember(p.ai) { mutableStateOf("") }; var saved by remember(p.ai) { mutableStateOf(b.vault["ai.${p.ai}"].isNotEmpty()) }; var models by remember(p.ai) { mutableStateOf<List<String>?>(null) }; var error by remember(p.ai) { mutableStateOf("") }; var busy by remember { mutableStateOf(false) }; var q by remember(p.ai) { mutableStateOf("") }
    val names = Assistant.PROVIDERS.mapValues { it.value.name }
    Choice("Who answers", names.values.toList(), pro.name) { n -> p.ai = names.entries.first { it.value == n }.key; p.aiModel = ""; p.aiBase = "" }
    Text(pro.about, Modifier.padding(horizontal = 20.dp, vertical = 4.dp), style = MaterialTheme.typography.bodySmall, color = c.onSurfaceVariant)
    if (p.ai == "computer" || p.ai == "custom") { Heading("Address"); Input(p.aiBase, { p.aiBase = it.trim() }, pro.base.ifEmpty { "https://" }, Modifier.padding(horizontal = 16.dp), KeyboardOptions(autoCorrectEnabled = false, keyboardType = KeyboardType.Uri)) }
    if (pro.key) { Heading("API key"); Row(Modifier.padding(horizontal = 16.dp), verticalAlignment = Alignment.CenterVertically) { Input(key, { key = it.trim() }, if (saved) "A key is saved. Type to replace it" else "Paste your key", Modifier.weight(1f), KeyboardOptions(autoCorrectEnabled = false, keyboardType = KeyboardType.Password), secret = true)
        if (key.isNotEmpty()) TextButton({ b.vault["ai.${p.ai}"] = key; key = ""; saved = true; b.say("Key saved, sealed by your phone's secure storage") }) { Text("Save") } else if (saved) TextButton({ b.vault["ai.${p.ai}"] = ""; saved = false }) { Text("Remove") } } }
    Heading("Model"); Entry(p.aiModel.ifEmpty { "None chosen" }, "Tap to see what the server offers", { if (busy) CircularProgressIndicator(Modifier.size(20.dp), strokeWidth = 2.dp) else Icon(R.drawable.ic_sparkles, null) }) { busy = true; error = ""; s.models { l, e -> busy = false; models = l; error = e } }
    if (error.isNotEmpty()) Text(error, Modifier.padding(horizontal = 20.dp), color = c.error)
    models?.let { l -> if (l.size > 12) Input(q, { q = it }, "Search ${l.size} models", Modifier.padding(horizontal = 16.dp, vertical = 6.dp)); l.filter { it.contains(q, true) }.take(60).forEach { m -> Entry(m, end = { if (m == p.aiModel) Icon(R.drawable.ic_check, "Chosen", Modifier.padding(end = 12.dp), c.primary) }) { p.aiModel = m } }; if (l.isEmpty() && error.isEmpty()) Text("The server offers no models.", Modifier.padding(horizontal = 20.dp)) }
}
