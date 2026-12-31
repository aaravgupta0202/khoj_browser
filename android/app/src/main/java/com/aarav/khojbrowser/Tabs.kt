package com.aarav.khojbrowser

import androidx.compose.animation.*
import androidx.compose.animation.core.*
import androidx.compose.foundation.*
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.grid.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch

@Composable
fun TabsScreen(b: Browser) {
    val c = MaterialTheme.colorScheme; val private = b.privateGrid; val tabs = b.tabs.filter { it.private == private }; val grid = rememberLazyGridState(); var q by remember { mutableStateOf<String?>(null) }; var menu by remember { mutableStateOf(false) }
    val show = q?.trim().orEmpty().let { s -> if (s.isEmpty()) tabs else tabs.filter { it.name.contains(s, true) || it.url.contains(s, true) } }
    // rows of the grid: a heading for each group, then its tabs
    val cells = ArrayList<Any>(); val done = HashSet<Long>()
    for (t in show) { val g = b.groups.find { it.id == t.group }; if (g == null) cells.add(t) else if (done.add(g.id)) { cells.add(g); if (!g.closed || q != null) cells.addAll(show.filter { it.group == g.id }) } }
    LaunchedEffect(Unit) { val i = cells.indexOf(b.current as Any?); if (i > 3) grid.scrollToItem(i - 1) }
    Column(Modifier.fillMaxSize().background(c.background).systemBarsPadding()) {
        Row(Modifier.fillMaxWidth().padding(8.dp), verticalAlignment = Alignment.CenterVertically) {
            Row(Modifier.clip(CircleShape).background(c.surfaceContainerHigh).padding(4.dp)) {
                for (p in listOf(false, true)) { val bg by animateColorAsState(if (p == private) c.primary else Color.Transparent, label = "side"); val fg = if (p == private) c.onPrimary else c.onSurface
                    Row(Modifier.clip(CircleShape).background(bg).clickable { b.privateGrid = p }.padding(horizontal = 16.dp, vertical = 9.dp), verticalAlignment = Alignment.CenterVertically) { Icon(if (p) R.drawable.ic_hat_glasses else R.drawable.ic_square, null, tint = fg, size = 17.dp); Spacer(Modifier.width(7.dp)); Text(if (p) "Private" else b.tabs.count { !it.private }.let { if (it == 1) "1 tab" else "$it tabs" }, color = fg, style = MaterialTheme.typography.labelLarge) } }
            }
            Spacer(Modifier.weight(1f)); Tool(R.drawable.ic_search, "Search tabs") { q = if (q == null) "" else null }
            Box { Tool(R.drawable.ic_ellipsis_vertical, "Tab actions") { menu = true }
                DropdownMenu(menu, { menu = false }, shape = RoundedCornerShape(18.dp)) {
                    @Composable fun act(text: String, icon: Int, f: () -> Unit) = DropdownMenuItem({ Text(text) }, { menu = false; f() }, leadingIcon = { Icon(icon, null) })
                    if (!private) { act("Group by site", R.drawable.ic_layers) { b.groupBySite() }; act("Bookmark all tabs", R.drawable.ic_bookmark_plus) { val l = tabs.filter { it.url.isNotEmpty() }; if (l.isNotEmpty()) { val f = b.store.addMark(0, "Tabs of " + java.time.LocalDate.now().toString(), null); l.forEach { b.store.addMark(f, it.name, it.url) }; b.say("Saved ${l.size} tabs in Bookmarks") } } }
                    act(if (private) "Close private tabs" else "Close all tabs", R.drawable.ic_x) { b.close(tabs); if (private) b.privateGrid = false }
                } }
        }
        AnimatedVisibility(q != null) { Input(q ?: "", { q = it }, "Search open tabs", Modifier.padding(horizontal = 16.dp, vertical = 4.dp)) }
        Box(Modifier.weight(1f)) {
            if (tabs.isEmpty()) Empty(if (private) R.drawable.ic_hat_glasses else R.drawable.ic_square, if (private) "No private tabs" else "No tabs", if (private) "Pages you open here are forgotten when you close them." else "Tap + to open one.")
            else LazyVerticalGrid(GridCells.Adaptive(158.dp), state = grid, contentPadding = PaddingValues(12.dp, 6.dp, 12.dp, 96.dp), horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                items(cells, { if (it is Tab) it.id else "g${(it as Group).id}" }, { GridItemSpan(if (it is Tab) 1 else maxLineSpan) }) { x -> if (x is Tab) Card(b, x, Modifier.animateItem(tween(180), soft(), tween(150))) else GroupHead(b, x as Group, Modifier.animateItem(tween(180), soft(), tween(150))) }
            }
            FloatingActionButton({ b.openNew(private = private) }, Modifier.align(Alignment.BottomCenter).padding(20.dp), containerColor = c.primary, contentColor = c.onPrimary, shape = RoundedCornerShape(20.dp)) { Icon(R.drawable.ic_plus, if (private) "New private tab" else "New tab") }
        }
    }
}

@Composable
private fun GroupHead(b: Browser, g: Group, m: Modifier) {
    val turn by animateFloatAsState(if (g.closed) -90f else 0f, soft(), label = "chevron"); val n = b.tabs.count { it.group == g.id }
    Row(m.fillMaxWidth().clip(RoundedCornerShape(16.dp)).background(Color(g.color).copy(alpha = .2f)).clickable { b.regroup(g.copy(closed = !g.closed)) }.padding(start = 14.dp), verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.size(12.dp).clip(CircleShape).background(Color(g.color))); Spacer(Modifier.width(12.dp)); Text(g.name.ifBlank { "Group" }, Modifier.weight(1f), maxLines = 1, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.titleSmall)
        Text("$n", color = MaterialTheme.colorScheme.onSurfaceVariant); Spacer(Modifier.width(8.dp)); Icon(R.drawable.ic_chevron_down, if (g.closed) "Unfold" else "Fold", Modifier.graphicsLayer { rotationZ = turn }, size = 18.dp); Tool(R.drawable.ic_ellipsis_vertical, "Group options") { b.sheet = Sheet.GroupMenu(g) }
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun Card(b: Browser, t: Tab, m: Modifier) {
    val c = MaterialTheme.colorScheme; val here = t === b.current; val x = remember { Animatable(0f) }; val scope = rememberCoroutineScope(); val color = b.groups.find { it.id == t.group }?.let { Color(it.color) }
    Column(m.graphicsLayer { translationX = x.value; alpha = (1 - kotlin.math.abs(x.value) / (size.width * 1.1f)).coerceIn(0f, 1f); rotationZ = x.value / size.width * 5 }
        .pointerInput(t.id) { detectHorizontalDragGestures(onDragEnd = { scope.launch { if (kotlin.math.abs(x.value) > size.width * .38f) { x.animateTo(if (x.value > 0) size.width * 1.2f else -size.width * 1.2f, tween(140)); b.close(t) } else x.animateTo(0f, soft()) } }, onDragCancel = { scope.launch { x.animateTo(0f) } }) { ch, d -> ch.consume(); scope.launch { x.snapTo(x.value + d) } } }
        .clip(RoundedCornerShape(18.dp)).background(c.surfaceContainerHigh).border(if (here) 2.dp else 1.dp, if (here) c.primary else color?.copy(alpha = .6f) ?: c.outlineVariant, RoundedCornerShape(18.dp))
        .combinedClickable(onLongClickLabel = "Tab options", onLongClick = { b.sheet = Sheet.TabMenu(t) }) { b.select(t); b.screen = null }) {
        Row(Modifier.padding(start = 12.dp).height(40.dp), verticalAlignment = Alignment.CenterVertically) { SiteIcon(b, t.url, 17.dp, t.icon, t.private); Spacer(Modifier.width(8.dp)); Text(t.name, Modifier.weight(1f), maxLines = 1, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.labelMedium)
            IconButton({ b.close(t) }, Modifier.size(40.dp)) { Icon(R.drawable.ic_x, "Close ${t.name}", size = 16.dp) } }
        Box(Modifier.fillMaxWidth().aspectRatio(.82f).padding(start = 6.dp, end = 6.dp, bottom = 6.dp).clip(RoundedCornerShape(13.dp)).background(LocalLook.current.brush), Alignment.Center) {
            val i = t.thumb; if (i != null && t.url.isNotEmpty()) Image(i, null, Modifier.fillMaxSize(), Alignment.TopCenter, ContentScale.Crop) else SiteIcon(b, t.url, 40.dp, t.icon, t.private)
        }
    }
}
