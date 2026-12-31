package com.aarav.khojbrowser

import androidx.annotation.DrawableRes
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/** The same eight looks as on the desktop: an accent and two background colours. */
class Preset(accent: Long, a: Long, b: Long) { val accent = Color(accent); val a = Color(a); val b = Color(b) }
val PRESETS = linkedMapOf(
    "Dusk" to Preset(0xFF7C6AF7, 0xFF2B2350, 0xFF15343F), "Saffron" to Preset(0xFFE8892B, 0xFF4A2413, 0xFF3B1330), "Monsoon" to Preset(0xFF2F9EC4, 0xFF12303F, 0xFF1D2A4D), "Neem" to Preset(0xFF4F9D5D, 0xFF16352A, 0xFF2E3317),
    "Gulmohar" to Preset(0xFFE0524D, 0xFF4A1A24, 0xFF46280F), "Jamun" to Preset(0xFFC25BB0, 0xFF3A1840, 0xFF1F1D4D), "Slate" to Preset(0xFF7D8BA1, 0xFF232A33, 0xFF1B2027), "Ink" to Preset(0xFFD9D9DE, 0xFF0E0E10, 0xFF0E0E10))

class Look(val dark: Boolean, val a: Color, val b: Color, val accent: Color) { val brush get() = Brush.linearGradient(listOf(a, b)) }
val LocalLook = staticCompositionLocalOf { Look(true, Color.Black, Color.Black, Color.White) }

@Composable
fun Theme(preset: String, mode: String, private: Boolean, content: @Composable () -> Unit) {
    val dark = private || when (mode) { "Light" -> false; "Dark" -> true; else -> isSystemInDarkTheme() }
    val p = if (private) Preset(0xFFB9A7E8, 0xFF17131F, 0xFF0F0D14) else PRESETS[preset] ?: PRESETS.values.first()
    @Composable fun Color.anim() = animateColorAsState(this, tween(450), label = "colour").value
    val accent = (if (dark) lerp(p.accent, Color.White, .22f) else if (p.accent.luminance() > .5f) Color(0xFF3A3A40) else lerp(p.accent, Color.Black, .22f)).anim()
    val a = (if (dark) p.a else lerp(p.accent, Color.White, .80f)).anim(); val b = (if (dark) p.b else lerp(p.b, Color.White, .88f)).anim()
    val base = (if (dark) lerp(p.a, Color(0xFF0C0C10), .72f) else lerp(p.accent, Color.White, .95f)).anim(); val text = if (dark) Color(0xFFF1EFF6) else Color(0xFF1B1A20)
    fun up(n: Float) = if (dark) lerp(base, Color.White, n) else lerp(base, Color.Black, n * .6f)
    val on = if (accent.luminance() > .4f) Color(0xFF15131C) else Color.White
    val c = (if (dark) darkColorScheme() else lightColorScheme()).copy(primary = accent, onPrimary = on, primaryContainer = lerp(base, accent, .28f), onPrimaryContainer = text, secondaryContainer = lerp(base, accent, .22f), onSecondaryContainer = text,
        background = base, onBackground = text, surface = base, onSurface = text, onSurfaceVariant = text.copy(alpha = .72f), surfaceVariant = up(.10f), surfaceContainerLowest = base, surfaceContainerLow = up(.05f), surfaceContainer = up(.07f),
        surfaceContainerHigh = up(.10f), surfaceContainerHighest = up(.14f), outline = text.copy(alpha = .38f), outlineVariant = text.copy(alpha = .14f), error = if (dark) Color(0xFFFF9C93) else Color(0xFFB3261E), surfaceTint = Color.Transparent)
    CompositionLocalProvider(LocalLook provides Look(dark, a, b, accent)) { MaterialTheme(c, content = content) }
}

fun <T> soft() = spring<T>(dampingRatio = .82f, stiffness = Spring.StiffnessMediumLow)

@Composable
fun Icon(@DrawableRes id: Int, about: String?, m: Modifier = Modifier, tint: Color = LocalContentColor.current, size: Dp = 22.dp) = androidx.compose.material3.Icon(painterResource(id), about, m.size(size), tint)

/** A tap target that gives a little under the finger. */
@Composable
fun Modifier.tap(label: String? = null, enabled: Boolean = true, onClick: () -> Unit): Modifier {
    val s = remember { MutableInteractionSource() }; val down by s.collectIsPressedAsState(); val k by animateFloatAsState(if (down) .96f else 1f, soft(), label = "press")
    return graphicsLayer { scaleX = k; scaleY = k }.clickable(s, ripple(), enabled, label, Role.Button, onClick)
}

@Composable
fun Tool(@DrawableRes id: Int, about: String, m: Modifier = Modifier, enabled: Boolean = true, tint: Color = MaterialTheme.colorScheme.onSurface, onClick: () -> Unit) =
    IconButton(onClick, m.size(48.dp), enabled) { Icon(id, about, tint = if (enabled) tint else tint.copy(alpha = .3f)) }

@Composable
fun SiteIcon(b: Browser, url: String, size: Dp = 22.dp, own: android.graphics.Bitmap? = null, private: Boolean = false) {
    val host = Urls.host(url); val v = b.icons.version; val i = remember(host, own, v) { (own ?: if (private) null else b.icons.get(host))?.asImageBitmap() }
    if (i != null) androidx.compose.foundation.Image(i, null, Modifier.size(size).clip(RoundedCornerShape(size / 5)))
    else if (host.isEmpty()) Icon(if (private) R.drawable.ic_hat_glasses else R.drawable.ic_globe, null, size = size)
    else Box(Modifier.size(size).clip(RoundedCornerShape(size / 4)).background(Color(Browser.COLORS[(host.hashCode() and 0xFFFF) % Browser.COLORS.size])), Alignment.Center) { Text(Urls.shown(url).take(1).uppercase(), color = Color.White, fontSize = (size.value * .55f).sp, fontWeight = FontWeight.SemiBold, lineHeight = (size.value * .6f).sp) }
}

/** One line in any list of the app. */
@Composable
fun Entry(title: String, about: String? = null, icon: (@Composable () -> Unit)? = null, m: Modifier = Modifier, end: (@Composable () -> Unit)? = null, onClick: (() -> Unit)? = null) =
    Row(m.fillMaxWidth().then(if (onClick != null) Modifier.clickable(onClick = onClick) else Modifier).heightIn(min = 56.dp).padding(start = 20.dp, end = if (end == null) 20.dp else 8.dp, top = 8.dp, bottom = 8.dp), verticalAlignment = Alignment.CenterVertically) {
        if (icon != null) { Box(Modifier.size(26.dp), Alignment.Center) { icon() }; Spacer(Modifier.width(18.dp)) }
        Column(Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.bodyLarge, maxLines = 2, overflow = TextOverflow.Ellipsis)
            if (!about.isNullOrEmpty()) Text(about, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 4, overflow = TextOverflow.Ellipsis)
        }
        if (end != null) end()
    }

@Composable
fun Toggle(title: String, about: String? = null, on: Boolean, m: Modifier = Modifier, icon: (@Composable () -> Unit)? = null, change: (Boolean) -> Unit) = Entry(title, about, icon, m, { Switch(on, change, Modifier.padding(end = 8.dp)) }) { change(!on) }

@Composable
fun Heading(text: String) = Text(text, Modifier.padding(start = 20.dp, end = 20.dp, top = 22.dp, bottom = 6.dp), color = MaterialTheme.colorScheme.primary, style = MaterialTheme.typography.titleSmall)

@Composable
fun Empty(@DrawableRes icon: Int, title: String, text: String) = Column(Modifier.fillMaxSize().padding(40.dp), Arrangement.Center, Alignment.CenterHorizontally) {
    Box(Modifier.size(84.dp).clip(CircleShape).background(MaterialTheme.colorScheme.surfaceContainerHigh), Alignment.Center) { Icon(icon, null, size = 34.dp, tint = MaterialTheme.colorScheme.primary) }
    Spacer(Modifier.height(20.dp)); Text(title, style = MaterialTheme.typography.titleMedium); Spacer(Modifier.height(6.dp))
    Text(text, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant, textAlign = androidx.compose.ui.text.style.TextAlign.Center)
}
