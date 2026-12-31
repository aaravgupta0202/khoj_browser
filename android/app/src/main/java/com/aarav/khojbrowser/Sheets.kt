package com.aarav.khojbrowser

import androidx.compose.animation.*
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun Sheets(b: Browser, a: MainActivity) {
    val s = b.sheet ?: return
    if (s is Sheet.Ask) {
        AlertDialog({ b.sheet = null; s.done(false) }, { Button({ b.sheet = null; s.done(true) }) { Text(s.yes) } }, dismissButton = { TextButton({ b.sheet = null; s.done(false) }) { Text(s.no) } }, title = { Text(s.title) }, text = { Text(s.text, Modifier.verticalScroll(rememberScrollState())) }, shape = RoundedCornerShape(28.dp)); return
    }
    if (s is Sheet.Login) {
        var n by remember { mutableStateOf("") }; var p by remember { mutableStateOf("") }
        AlertDialog({ b.sheet = null; s.done(null, null) }, { Button({ b.sheet = null; s.done(n, p) }) { Text("Sign in") } }, dismissButton = { TextButton({ b.sheet = null; s.done(null, null) }) { Text("Cancel") } }, title = { Text("Sign in to ${s.host}") },
            text = { Column(verticalArrangement = Arrangement.spacedBy(10.dp)) { Input(n, { n = it }, "Name"); Input(p, { p = it }, "Password", keys = KeyboardOptions(keyboardType = KeyboardType.Password), secret = true) } }, shape = RoundedCornerShape(28.dp)); return
    }
    val state = rememberModalBottomSheetState(true); val close = { b.sheet = null }
    ModalBottomSheet(close, sheetState = state, containerColor = MaterialTheme.colorScheme.surfaceContainerLow) {
        Column(Modifier.verticalScroll(rememberScrollState()).padding(bottom = 20.dp)) {
            when (s) {
                Sheet.Menu -> Menu(b, a, close); Sheet.Site -> Site(b); Sheet.Clear -> Clear(b, close)
                is Sheet.Link -> LinkMenu(b, s, close); is Sheet.TabMenu -> TabMenu(b, s.tab, close); is Sheet.GroupMenu -> GroupMenu(b, s.group, close); is Sheet.EditMark -> EditMark(b, s, close); is Sheet.EditGroup -> EditGroup(b, s, close); else -> {}
            }
        }
    }
}

@Composable
private fun Act(text: String, icon: Int, about: String? = null, tint: Color = MaterialTheme.colorScheme.onSurface, f: () -> Unit) = Entry(text, about, { Icon(icon, null, tint = tint) }, onClick = f)

@Composable
private fun Menu(b: Browser, a: MainActivity, close: () -> Unit) {
    val t = b.current ?: return; val page = t.url.isNotEmpty(); val c = MaterialTheme.colorScheme; val v = b.store.marksVersion; val mark = remember(t.url, v) { if (page) b.store.marked(t.url) else null }
    fun go(s: Screen) { close(); b.screen = s }
    if (page) Row(Modifier.fillMaxWidth().padding(horizontal = 12.dp), Arrangement.SpaceBetween) {
        @Composable fun q(name: String, icon: Int, on: Boolean = true, lit: Boolean = false, f: () -> Unit) = Column(Modifier.weight(1f).tap(name, on, f).padding(vertical = 8.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            Box(Modifier.size(48.dp).clip(CircleShape).background(if (lit) c.primary else c.surfaceContainerHighest), Alignment.Center) { Icon(icon, null, tint = if (lit) c.onPrimary else c.onSurface.copy(alpha = if (on) 1f else .3f)) }; Text(name, Modifier.padding(top = 6.dp), style = MaterialTheme.typography.labelMedium, maxLines = 1) }
        q("Back", R.drawable.ic_arrow_left) { close(); b.back() }; q("Forward", R.drawable.ic_arrow_right, t.canForward) { close(); t.web?.goForward() }
        q(if (mark != null) "Saved" else "Bookmark", R.drawable.ic_bookmark, lit = mark != null) { if (mark != null) b.sheet = Sheet.EditMark(mark, false) else { close(); val id = b.store.addMark(0, t.name, t.url); b.say("Bookmarked"); b.store.marked(t.url)?.takeIf { it.id == id } } }
        q("Share", R.drawable.ic_share_2) { close(); b.share(t.url, t.name) }; q("Find", R.drawable.ic_search) { close(); b.finding = true }
    }
    Spacer(Modifier.height(6.dp))
    Act("New private tab", R.drawable.ic_hat_glasses) { close(); b.openNew(private = true) }
    Act("Bookmarks", R.drawable.ic_bookmark) { go(Screen.Bookmarks) }; Act("History", R.drawable.ic_history) { go(Screen.History) }; Act("Downloads", R.drawable.ic_download) { go(Screen.Downloads) }
    Act("Assistant", R.drawable.ic_sparkles, if (page) "Ask about this page, or anything else" else null) { go(Screen.Assistant) }
    if (page) {
        HorizontalDivider(Modifier.padding(horizontal = 20.dp, vertical = 6.dp), color = c.outlineVariant)
        Act("Reader view", R.drawable.ic_book_open_text, "Only the article, without clutter") { close(); b.read() }
        val desk = Urls.host(t.url) in b.prefs.desktop; Toggle("Desktop site", on = desk, icon = { Icon(R.drawable.ic_monitor, null) }) { close(); b.toggleDesktop() }
        Act("Add to home screen", R.drawable.ic_house) { close(); b.pin() }; Act("Print or save as PDF", R.drawable.ic_file) { close(); b.print() }; Act("Go to the start page", R.drawable.ic_globe) { close(); b.home() }
    }
    HorizontalDivider(Modifier.padding(horizontal = 20.dp, vertical = 6.dp), color = c.outlineVariant); Act("Settings", R.drawable.ic_settings) { go(Screen.Settings) }
}

@Composable
private fun Site(b: Browser) {
    val t = b.current ?: return; val host = Urls.host(t.url); val c = MaterialTheme.colorScheme; val on = b.shield.on(host); val safe = t.url.startsWith("https://") && t.error?.kind != "cert"; var v by remember { mutableIntStateOf(0) }
    Column(Modifier.fillMaxWidth().padding(24.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        val bg by animateColorAsState(if (on) c.primary else c.surfaceContainerHighest, label = "shield")
        Box(Modifier.size(84.dp).tap(if (on) "Turn protection off for this site" else "Turn protection on") { if (b.prefs.shield) b.toggleShield(host) else { b.prefs.shield = true; b.freshRules(); b.reload() } }.clip(CircleShape).background(bg), Alignment.Center) { Icon(if (on) R.drawable.ic_shield_check else R.drawable.ic_shield, null, size = 40.dp, tint = if (on) c.onPrimary else c.onSurfaceVariant) }
        Spacer(Modifier.height(14.dp)); Text(host, style = MaterialTheme.typography.titleMedium, textAlign = TextAlign.Center)
        Text(if (!on) "Protection is off here. Tap the shield to turn it on." else if (t.blocked == 0) "Protected. Nothing had to be blocked." else if (t.blocked == 1) "1 ad or tracker blocked on this page" else "${t.blocked} ads and trackers blocked on this page", color = c.onSurfaceVariant, style = MaterialTheme.typography.bodyMedium, textAlign = TextAlign.Center)
        if (on) Text("If something looks broken, tap the shield to turn protection off for this site.", Modifier.padding(top = 6.dp), color = c.onSurfaceVariant, style = MaterialTheme.typography.bodySmall, textAlign = TextAlign.Center)
    }
    Entry(if (safe) "The connection is encrypted" else "The connection is not encrypted", if (safe) t.web?.certificate?.issuedBy?.let { "Certificate from ${it.oName.ifEmpty { it.cName }}" } else "Do not type passwords or card numbers here.", { Icon(if (safe) R.drawable.ic_lock else R.drawable.ic_lock_open, null, tint = if (safe) c.primary else c.error) })
    Toggle("Allow scripts", "Most sites need them", host !in b.prefs.noScript, icon = { Icon(R.drawable.ic_puzzle, null) }) { b.prefs.noScript = b.flip(b.prefs.noScript, host); t.web?.look(); b.reload() }
    val perms = remember(host, v) { b.store.perms(host) }
    if (perms.isNotEmpty()) { Heading("What this site may use"); perms.forEach { (k, ok) -> Entry(k.replaceFirstChar { it.uppercase() }, if (ok) "Allowed" else "Blocked", { Icon(if (ok) R.drawable.ic_check else R.drawable.ic_x, null) }, end = { TextButton({ b.store.setPerm(host, k, null); v++ }) { Text("Ask again") } }) } }
    Entry("Clear this site's cookies", "Signs you out here", { Icon(R.drawable.ic_trash_2, null) }) {
        val m = t.web?.cookies() ?: return@Entry; val site = Filters.siteOf(host)
        for (h in setOf(host, site)) m.getCookie("https://$h")?.split(';')?.map { it.substringBefore('=').trim() }?.forEach { n -> for (d in listOf("", "; domain=$h", "; domain=.$h", "; domain=.$site")) for (x in listOf("", "; Secure")) m.setCookie("https://$h", "$n=; Max-Age=0; path=/$d$x") }
        m.flush(); t.web?.evaluateJavascript("try{localStorage.clear();sessionStorage.clear()}catch{}", null); b.sheet = null; b.say("Cleared"); b.reload()
    }
}

@Composable
private fun LinkMenu(b: Browser, s: Sheet.Link, close: () -> Unit) {
    val t = b.current ?: return; val url = s.url?.takeIf { Urls.isWeb(it) }
    Text((url ?: s.image ?: "").take(300), Modifier.padding(20.dp, 4.dp), maxLines = 3, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    if (url != null) {
        Act("Open in new tab", R.drawable.ic_plus) { close(); b.openNew(url, t.private, t, behind = true) }
        if (!t.private) Act("Open in private tab", R.drawable.ic_hat_glasses) { close(); b.openNew(url, true) }
        Act("Copy link", R.drawable.ic_copy) { close(); b.copy(Urls.clean(url)) }; Act("Share link", R.drawable.ic_share_2) { close(); b.share(url) }
        Act("Bookmark link", R.drawable.ic_bookmark_plus) { b.sheet = Sheet.EditMark(Mark(0, 0, Urls.shown(url), url), true) }
        if (t.url.isEmpty()) Act("Remove from start page", R.drawable.ic_x) { close(); b.store.marked(url)?.takeIf { it.parent == 0L }?.let { m -> val gone = b.store.dropMark(m); b.say("Bookmark deleted") { b.store.putBack(gone) } } ?: run { b.prefs.hiddenTop += Urls.host(url) } }
    }
    val image = s.image?.takeIf { Urls.isWeb(it) }
    if (image != null) { Act("Open image", R.drawable.ic_external_link) { close(); b.openNew(image, t.private, t, behind = true) }; Act("Save image", R.drawable.ic_download) { close(); val w = t.web; b.download(image, Urls.fileName(android.webkit.URLUtil.guessFileName(image, null, null)), "", w?.settings?.userAgentString ?: "", w) } }
}

@Composable
private fun TabMenu(b: Browser, t: Tab, close: () -> Unit) {
    Entry(t.name, Urls.shown(t.url).ifEmpty { null }, { SiteIcon(b, t.url, own = t.icon, private = t.private) })
    if (!t.private) {
        b.groups.filter { it.id != t.group }.forEach { g -> Entry("Move to ${g.name}", icon = { Box(Modifier.size(14.dp).clip(CircleShape).background(Color(g.color))) }) { close(); b.move(t, g.id) } }
        Act("New group with this tab", R.drawable.ic_layers) { b.sheet = Sheet.EditGroup(null, listOf(t)) }
        if (t.group != 0L) Act("Take out of the group", R.drawable.ic_x) { close(); b.move(t, 0) }
        if (t.url.isNotEmpty()) Act("Bookmark", R.drawable.ic_bookmark_plus) { b.sheet = Sheet.EditMark(Mark(0, 0, t.name, t.url), true) }
    }
    if (t.url.isNotEmpty()) { Act("Duplicate", R.drawable.ic_copy) { close(); b.newTab(t.url, t.private, t).title = t.title; b.saveSoon() }; Act("Share", R.drawable.ic_share_2) { close(); b.share(t.url, t.name) } }
    if (b.tabs.count { it.private == t.private } > 1) Act("Close other tabs", R.drawable.ic_trash_2) { close(); b.close(b.tabs.filter { it.private == t.private && it !== t }) }
    Act("Close", R.drawable.ic_x) { close(); b.close(t) }
}

@Composable
private fun GroupMenu(b: Browser, g: Group, close: () -> Unit) {
    val l = b.tabs.filter { it.group == g.id }
    Entry(g.name, "${l.size} tabs", { Box(Modifier.size(16.dp).clip(CircleShape).background(Color(g.color))) })
    Act("Name and colour", R.drawable.ic_pencil) { b.sheet = Sheet.EditGroup(g, emptyList()) }; Act("New tab in this group", R.drawable.ic_plus) { close(); val t = b.newTab(); b.move(t, g.id); b.select(t); b.screen = null }
    Act("Save as bookmark folder", R.drawable.ic_bookmark_plus) { close(); val f = b.store.addMark(0, g.name, null); l.filter { it.url.isNotEmpty() }.forEach { b.store.addMark(f, it.name, it.url) }; b.say("Saved in Bookmarks") }
    Act("Ungroup", R.drawable.ic_layers) { close(); l.forEach { b.move(it, 0) } }; Act("Close these tabs", R.drawable.ic_x) { close(); b.close(l) }
}

@Composable
private fun EditGroup(b: Browser, s: Sheet.EditGroup, close: () -> Unit) {
    var name by remember { mutableStateOf(s.group?.name ?: "") }; var color by remember { mutableIntStateOf(s.group?.color ?: Browser.COLORS[b.groups.size % Browser.COLORS.size]) }
    Column(Modifier.padding(horizontal = 20.dp)) {
        Text(if (s.group == null) "New group" else "Group", style = MaterialTheme.typography.titleLarge); Spacer(Modifier.height(14.dp)); Input(name, { name = it.take(40) }, "Name, for example Trip or Work")
        Row(Modifier.fillMaxWidth().padding(vertical = 14.dp), Arrangement.SpaceBetween) { Browser.COLORS.forEach { x -> Box(Modifier.size(38.dp).tap("Colour") { color = x }.clip(CircleShape).background(Color(x)), Alignment.Center) { if (x == color) Icon(R.drawable.ic_check, "Chosen", tint = Color.White, size = 18.dp) } } }
        Button({ close(); val n = name.trim().ifEmpty { "Group" }; if (s.group == null) b.group(s.tabs, n, color) else b.regroup(s.group.copy(name = n, color = color)) }, Modifier.fillMaxWidth()) { Text(if (s.group == null) "Create" else "Save") }
    }
}

@Composable
private fun EditMark(b: Browser, s: Sheet.EditMark, close: () -> Unit) {
    val m = s.mark; var title by remember { mutableStateOf(m.title) }; var url by remember { mutableStateOf(m.url ?: "") }; var parent by remember { mutableLongStateOf(m.parent) }; val folders = remember { b.store.folders().filter { it.first != m.id || !m.folder } }; var open by remember { mutableStateOf(false) }
    Column(Modifier.padding(horizontal = 20.dp), Arrangement.spacedBy(10.dp)) {
        Text(if (m.folder) if (s.fresh) "New folder" else "Edit folder" else if (s.fresh) "New bookmark" else "Edit bookmark", style = MaterialTheme.typography.titleLarge); Input(title, { title = it }, "Name"); if (!m.folder) Input(url, { url = it.trim() }, "Address", keys = KeyboardOptions(autoCorrectEnabled = false, keyboardType = KeyboardType.Uri))
        Box { Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(23.dp)).background(MaterialTheme.colorScheme.surfaceContainerHighest).clickable { open = true }.padding(18.dp, 13.dp), verticalAlignment = Alignment.CenterVertically) { Icon(R.drawable.ic_folder, null, size = 18.dp); Spacer(Modifier.width(12.dp)); Text(folders.find { it.first == parent }?.second ?: "Bookmarks", Modifier.weight(1f)); Icon(R.drawable.ic_chevron_down, "Choose a folder", size = 18.dp) }
            DropdownMenu(open, { open = false }) { folders.forEach { (id, n) -> DropdownMenuItem({ Text(n) }, { parent = id; open = false }) } } }
        Row(Modifier.fillMaxWidth(), Arrangement.spacedBy(10.dp)) {
            if (!s.fresh) OutlinedButton({ close(); val gone = b.store.dropMark(m); b.say("Deleted ${m.title.take(40)}") { b.store.putBack(gone) } }, Modifier.weight(1f)) { Text("Delete") }
            Button({ val u = if (m.folder) null else Urls.from(url, b.prefs.engine); if (s.fresh) b.store.addMark(parent, title, u) else if (!b.store.editMark(m, title, u, parent)) b.say("A folder cannot go inside itself"); close() }, Modifier.weight(1f), (m.folder && title.isNotBlank()) || Urls.isWeb(Urls.from(url, b.prefs.engine))) { Text("Save") }
        }
    }
}

@Composable
private fun Clear(b: Browser, close: () -> Unit) {
    val spans = linkedMapOf("Last hour" to 3_600_000L, "Last day" to 86_400_000L, "Last week" to 604_800_000L, "Everything" to 0L); var span by remember { mutableStateOf("Last hour") }; var h by remember { mutableStateOf(true) }; var k by remember { mutableStateOf(false) }; var f by remember { mutableStateOf(true) }; var p by remember { mutableStateOf(false) }
    Text("Clear browsing data", Modifier.padding(horizontal = 20.dp), style = MaterialTheme.typography.titleLarge); Choice("", spans.keys.toList(), span) { span = it }
    Toggle("History", "Of the time chosen above", h) { h = it }; Toggle("Cookies and site data", "All of it, whatever the time. Signs you out of sites", k) { k = it }; Toggle("Stored pictures and files", "All of it. Pages load a little slower once", f) { f = it }; Toggle("Site permissions", "Camera, microphone and location choices", p) { p = it }
    Button({ close(); b.clear(spans.getValue(span).let { if (it == 0L) 0 else System.currentTimeMillis() - it }, h, k, f, p); b.say("Cleared") }, Modifier.fillMaxWidth().padding(20.dp, 10.dp), h || k || f || p) { Text("Clear") }
}
