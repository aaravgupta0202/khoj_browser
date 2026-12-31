package com.aarav.khojbrowser

import java.net.IDN
import java.net.URLDecoder
import java.net.URLEncoder

/** Decisions about addresses. No Android classes, so the tests run on any computer. */
object Urls {
    val ENGINES = linkedMapOf(
        "DuckDuckGo" to "https://duckduckgo.com/?q=", "Google" to "https://www.google.com/search?q=", "Brave" to "https://search.brave.com/search?q=",
        "Bing" to "https://www.bing.com/search?q=", "Startpage" to "https://www.startpage.com/sp/search?query=", "Ecosia" to "https://www.ecosia.org/search?q=")
    private val TRACKING = setOf("fbclid", "gclid", "dclid", "gbraid", "wbraid", "msclkid", "mc_eid", "igshid", "yclid", "twclid", "ttclid", "_hsenc", "_hsmi", "vero_id", "mkt_tok", "oly_anon_id", "oly_enc_id")
    private val COUNTERS = listOf(Triple("www.youtube.com", "/redirect", "q"), Triple("l.facebook.com", "/l.php", "u"), Triple("lm.facebook.com", "/l.php", "u"), Triple("l.instagram.com", "/", "u"),
        Triple("www.google.com", "/url", "url"), Triple("www.google.com", "/url", "q"), Triple("duckduckgo.com", "/l/", "uddg"))
    private val HOST = Regex("""^([\w-]+\.)+[a-z][a-z0-9-]{1,}$""", RegexOption.IGNORE_CASE)
    private val IP4 = Regex("""^\d{1,3}(\.\d{1,3}){3}$""")

    fun scheme(url: String) = url.substringBefore(':', "").lowercase()
    fun isWeb(url: String) = scheme(url).let { it == "http" || it == "https" }

    /** The host as DNS sees it, without name:password@ and port. Look-alike letters come out as xn--. */
    fun host(url: String): String {
        if ("://" !in url) return ""
        val auth = url.substringAfter("://").split('/', '?', '#', '\\').first().substringAfterLast('@')
        val h = if (auth.startsWith("[")) auth.substringBefore(']') + "]" else auth.substringBefore(':')
        return (if (h.all { it.code < 128 }) h else runCatching { IDN.toASCII(h, IDN.ALLOW_UNASSIGNED) }.getOrDefault("")).lowercase().trimEnd('.')
    }

    /** What the address bar shows while nobody types: only who you are talking to. */
    fun shown(url: String) = host(url).removePrefix("www.").ifEmpty { url }

    private fun enc(s: String) = URLEncoder.encode(s, "UTF-8")

    /** What was typed, as an address: a site if it looks like one, else a search. */
    fun from(typed: String, engine: String): String {
        val t = typed.trim()
        if (t.isEmpty()) return ""
        if (Regex("^https?://\\S+$", RegexOption.IGNORE_CASE).matches(t) && host(t).isNotEmpty()) return t
        if (t == "about:blank") return t
        val h = t.split('/', '?', '#').first(); val name = h.substringBefore(':'); val port = h.substringAfter(':', "0")
        if (' ' !in t && '@' !in h && port.toIntOrNull() != null) {
            val ascii = if (name.all { it.code < 128 }) name else runCatching { IDN.toASCII(name, IDN.ALLOW_UNASSIGNED) }.getOrDefault("")
            if (IP4.matches(name) || name.equals("localhost", true)) return "http://$t"
            if (HOST.matches(ascii)) return (if (isHome(ascii)) "http://" else "https://") + t
        }
        return (ENGINES[engine] ?: ENGINES.values.first()) + enc(t)
    }

    /** This phone and the network it is on. */
    fun isHome(host: String): Boolean {
        val h = host.trim('[', ']').trimEnd('.').lowercase()
        if (h.isEmpty()) return false
        if (h == "localhost" || listOf(".localhost", ".local", ".lan", ".internal", ".home.arpa").any(h::endsWith)) return true
        val v4 = if (IP4.matches(h)) h else if (h.startsWith("::ffff:")) h.drop(7).let { if (IP4.matches(it)) it else return true } else null
        if (v4 != null) {
            val (a, b) = v4.split('.').map { it.toInt() }
            return a == 10 || a == 127 || a == 0 || a == 192 && b == 168 || a == 172 && b in 16..31 || a == 169 && b == 254 || a == 100 && b in 64..127
        }
        if (':' in h) return h == "::1" || h == "::" || h.startsWith("fc") || h.startsWith("fd") || h.startsWith("fe8") || h.startsWith("fe9") || h.startsWith("fea") || h.startsWith("feb")
        return '.' !in h
    }

    /** A public site asking for something on the home network, such as a router's settings. */
    fun reachesHome(page: String, host: String) = page.isNotEmpty() && isHome(host) && !isHome(page)

    private fun query(url: String, name: String) = url.substringBefore('#').substringAfter('?', "").split('&').firstOrNull { it.substringBefore('=') == name }
        ?.substringAfter('=', "")?.let { runCatching { URLDecoder.decode(it, "UTF-8") }.getOrNull() }

    /** The same address without the parts that only serve to follow people, and without click counters in front of it. */
    fun clean(url: String): String {
        if (!isWeb(url)) return url
        val h = host(url); val path = "/" + url.substringAfter("://").substringAfter('/', "").substringBefore('?').substringBefore('#')
        for ((site, at, param) in COUNTERS) if (h == site && path == at) {
            val to = query(url, param)
            if (to != null && isWeb(to) && host(to).let { it.isNotEmpty() && it != h && '.' in it && !isHome(it) }) return clean(to)
        }
        val hash = url.indexOf('#').let { if (it < 0) "" else url.substring(it) }; val main = url.removeSuffix(hash)
        if ('?' !in main) return url
        val parts = main.substringAfter('?').split('&')
        val kept = parts.filter { p -> val n = p.substringBefore('=').lowercase(); n !in TRACKING && !n.startsWith("utm_") }
        return if (kept.size == parts.size) url else main.substringBefore('?') + (if (kept.isEmpty()) "" else "?" + kept.joinToString("&")) + hash
    }

    /** File names come from the site: no folders, no hidden files, no characters that change direction to disguise the ending. */
    fun fileName(raw: String): String {
        val n = raw.substringAfterLast('/').substringAfterLast('\\').filter { it.code >= 32 && it !in "\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069\u200e\u200f<>:\"|?*" }.trim().trimStart('.')
        return if (n.isEmpty()) "download" else if (n.length > 120) n.take(100) + "." + n.substringAfterLast('.', "").take(15) else n
    }

    /** Folders inside a bookmark file as browsers write it: (folder path, title, address). */
    fun readBookmarks(html: String): List<Triple<List<String>, String, String>> {
        val out = ArrayList<Triple<List<String>, String, String>>(); val path = ArrayList<String?>(); var next: String? = null
        for (m in Regex("""<h3[^>]*>(.*?)</h3>|<dl>|</dl>|<a\s[^>]*?href="([^"]*)"[^>]*>(.*?)</a>""", setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL)).findAll(html)) {
            val t = m.value.take(4).lowercase()
            when {
                t.startsWith("<h3") -> next = unescape(m.groupValues[1])
                t == "<dl>" -> { path.add(next); next = null }
                t == "</dl" -> path.removeLastOrNull()
                else -> unescape(m.groupValues[2]).let { if (isWeb(it)) out.add(Triple(path.filterNotNull(), unescape(m.groupValues[3]).ifBlank { it }, it)) }
            }
        }
        return out
    }

    fun escape(s: String) = s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\"", "&quot;")
    private fun unescape(s: String) = s.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", "\"").replace("&#39;", "'").replace("&amp;", "&")
}
