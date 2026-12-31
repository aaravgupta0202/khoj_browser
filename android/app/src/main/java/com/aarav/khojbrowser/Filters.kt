package com.aarav.khojbrowser

/** Reads EasyList and uBlock style rules and answers "should this be blocked?". Plain Kotlin, so it is tested without a phone. */
class Filters {
    companion object {
        const val DOCUMENT = 1; const val FRAME = 2; const val SCRIPT = 4; const val IMAGE = 8; const val STYLE = 16; const val XHR = 32
        const val MEDIA = 64; const val FONT = 128; const val SOCKET = 256; const val PING = 512; const val OTHER = 1024; const val POPUP = 2048
        private const val USUAL = FRAME or SCRIPT or IMAGE or STYLE or XHR or MEDIA or FONT or SOCKET or PING or OTHER
        private const val START = 1; private const val END = 2; private const val HOST = 4; private const val THIRD = 8; private const val FIRST = 16; private const val IMPORTANT = 32; private const val CASE = 64
        private val TYPES = mapOf("script" to SCRIPT, "image" to IMAGE, "stylesheet" to STYLE, "css" to STYLE, "xmlhttprequest" to XHR, "xhr" to XHR, "subdocument" to FRAME, "frame" to FRAME,
            "media" to MEDIA, "font" to FONT, "websocket" to SOCKET, "ping" to PING, "beacon" to PING, "other" to OTHER, "object" to OTHER, "object-subrequest" to OTHER, "document" to DOCUMENT, "doc" to DOCUMENT, "popup" to POPUP)
        private val KNOWN = setOf("env_chromium", "env_mobile", "ext_ublock", "cap_user_stylesheet", "true")
        private val SPECIAL = Regex(""":(?:has-text|-abp-contains|-abp-has|upward|nth-ancestor|xpath|matches-css|matches-attr|matches-path|matches-media|min-text-length|others|remove|remove-attr|remove-class|style|watch-attr)\(""")
        private val ELEMENT = Regex("""^([^#\s]*)#(@?)(\??)#(?!\^)(.+)$""")

        /** The part of a host that one owner registers. Rough, but good enough to tell two owners apart. */
        fun siteOf(host: String): String {
            val p = host.split('.')
            val n = if (p.size > 2 && p.last().length == 2 && p[p.size - 2].length <= 3) 3 else 2
            return p.takeLast(n).joinToString(".")
        }

        private fun alnum(c: Char) = c in 'a'..'z' || c in '0'..'9' || c == '%'
        private fun separator(c: Char) = !(c in 'a'..'z' || c in 'A'..'Z' || c in '0'..'9' || c == '_' || c == '-' || c == '.' || c == '%')

        fun splitArgs(text: String): List<String> {
            val out = ArrayList<String>(); var i = 0; val n = text.length
            while (i <= n) {
                while (i < n && text[i] == ' ') i++
                if (i < n && text[i] in "'\"`") {
                    val q = text[i]; var j = i + 1
                    while (j < n && text[j] != q) j += if (text[j] == '\\') 2 else 1
                    var k = j + 1
                    while (k < n && text[k] == ' ') k++
                    if (j < n && (k >= n || text[k] == ',')) { out.add(text.substring(i + 1, j).replace("\\$q", "$q")); i = k + 1; continue }
                }
                var j = i
                while (j < n && text[j] != ',') j += if (text[j] == '\\') 2 else 1
                j = minOf(j, n)
                out.add(text.substring(i, j).trim().replace("\\,", ",")); i = j + 1
            }
            return out
        }
    }

    class Rule(val text: String, val flags: Int, val types: Int, val on: Array<String>?, val off: Array<String>?, val redirect: String?)

    /** Rules found by one word they contain, so that a request is compared with a handful of rules, not all of them. */
    private class Index {
        val byToken = HashMap<Int, ArrayList<Rule>>(); val rest = ArrayList<Rule>(); var size = 0
        fun add(r: Rule) {
            size++
            var best = 0; var fewest = Int.MAX_VALUE; val t = r.text.lowercase(); var i = 0
            while (i < t.length) {
                if (!alnum(t[i])) { i++; continue }
                var j = i
                while (j < t.length && alnum(t[j])) j++
                // a word at an open end, or beside a *, may be only part of a longer word in the address
                val left = i > 0 && t[i - 1] != '*' || i == 0 && r.flags and (START or HOST) != 0
                val right = j < t.length && t[j] != '*' || j == t.length && r.flags and END != 0
                if (left && right && j - i > 1) {
                    val h = t.substring(i, j).hashCode(); val n = byToken[h]?.size ?: 0
                    val cost = if (t.substring(i, j) in COMMON) 100_000 + n else n
                    if (cost < fewest) { fewest = cost; best = h }
                }
                i = j
            }
            if (fewest == Int.MAX_VALUE) rest.add(r) else byToken.getOrPut(best) { ArrayList(1) }.add(r)
        }
        inline fun find(tokens: IntArray, count: Int, test: (Rule) -> Boolean): Rule? {
            for (i in 0 until count) byToken[tokens[i]]?.let { l -> for (r in l) if (test(r)) return r }
            for (r in rest) if (test(r)) return r
            return null
        }
        companion object { val COMMON = setOf("http", "https", "www", "com", "js", "net", "org") }
    }

    class HostRules<T> { val byHost = HashMap<String, ArrayList<T>>(); val allow = HashMap<String, HashSet<T>>(); val never = HashMap<T, HashSet<String>>()
        fun add(domains: List<String>, rule: T, exception: Boolean) {
            for (d in domains.ifEmpty { listOf("*") }) when {
                d.startsWith("~") -> never.getOrPut(rule) { HashSet() }.add(d.drop(1))
                exception -> allow.getOrPut(d) { HashSet() }.add(rule)
                d.startsWith("/") -> {}
                else -> byHost.getOrPut(d) { ArrayList(1) }.add(rule)
            }
            if (domains.isNotEmpty() && domains.all { it.startsWith("~") } && !exception) byHost.getOrPut("*") { ArrayList(1) }.add(rule)
        }
        fun get(keys: List<String>): List<T> {
            val off = HashSet<T>(); keys.forEach { k -> allow[k]?.let(off::addAll) }
            return keys.flatMap { byHost[it] ?: emptyList() }.distinct().filter { r -> r !in off && never[r]?.any { it in keys } != true }
        }
    }

    private val hosts = HashSet<String>(); private val thirdHosts = HashSet<String>()
    private val block = Index(); private val allow = Index(); private val important = Index(); private val redirects = Index()
    val specific = HostRules<String>(); private val genericNames = HashMap<String, String>(); private val genericRest = ArrayList<String>(); private val genericOff = HashSet<String>()
    val scripts = HostRules<List<String>>(); private val scriptsOff = HashSet<String>()
    var count = 0; private set

    // reading ------------------------------------------------------------------------------------------
    fun read(lines: Sequence<String>, trusted: Boolean, knows: (String, Boolean) -> String? = { n, _ -> n }) {
        val stack = ArrayList<Boolean>()
        for (raw in lines) {
            val line = raw.trim()
            if (line.isEmpty()) continue
            if (line.startsWith("!#")) {
                when {
                    line.startsWith("!#if ") -> stack.add(condition(line.substring(5)))
                    line.startsWith("!#else") -> if (stack.isNotEmpty()) stack[stack.size - 1] = !stack.last()
                    line.startsWith("!#endif") -> stack.removeLastOrNull()
                }
                continue
            }
            if (line[0] == '!' || line[0] == '[' || stack.contains(false)) continue
            if (line.contains("#")) { val m = ELEMENT.matchEntire(line); if (m != null) { element(m, trusted, knows); continue } }
            if (line.contains("##^") || line.contains("#@#^") || line.startsWith("# ")) continue
            network(line, trusted)
        }
    }

    private fun condition(text: String): Boolean {
        // && binds tighter than ||; the lists use no brackets worth supporting beyond that
        if ('(' in text) return false
        return text.split("||").any { part -> part.split("&&").all { w -> val s = w.trim(); if (s.startsWith("!")) s.drop(1).trim() !in KNOWN else s in KNOWN } }
    }

    private fun network(line: String, trusted: Boolean) {
        val exception = line.startsWith("@@"); var body = if (exception) line.substring(2) else line; var options = ""
        val cut = if (body.startsWith("/") && body.lastIndexOf('/') > 0) body.indexOf('$', body.lastIndexOf('/')) else body.lastIndexOf('$')
        if (cut >= 0 && cut < body.length - 1 && body[cut + 1] != '/') { options = body.substring(cut + 1); body = body.substring(0, cut) }
        if (body.length > 2 && body.startsWith("/") && body.endsWith("/")) return      // regular expressions are slow and rare
        var flags = 0; var yes = 0; var no = 0; var on: Array<String>? = null; var off: Array<String>? = null; var redirect: String? = null; var hide = false
        if (options.isNotEmpty()) for (o in options.split(',')) {
            val neg = o.startsWith("~"); val name = o.removePrefix("~").substringBefore('='); val value = o.substringAfter('=', "")
            when (name) {
                "third-party", "3p" -> flags = flags or if (neg) FIRST else THIRD
                "first-party", "1p" -> flags = flags or if (neg) THIRD else FIRST
                "important" -> flags = flags or IMPORTANT
                "match-case" -> flags = flags or CASE
                "domain", "from" -> { val d = value.split('|').filter { it.isNotEmpty() && !it.startsWith("/") }
                    on = d.filter { !it.startsWith("~") }.toTypedArray().ifEmpty { null }; off = d.filter { it.startsWith("~") }.map { it.drop(1) }.toTypedArray().ifEmpty { null } }
                "redirect", "redirect-rule" -> { if (!trusted) return; redirect = value.substringBefore(':') }
                "generichide", "ghide", "elemhide", "ehide" -> hide = true
                "all" -> yes = USUAL or DOCUMENT or POPUP
                "_" -> {}
                in TYPES -> if (neg) no = no or TYPES.getValue(name) else yes = yes or TYPES.getValue(name)
                else -> return     // an option that changes the meaning in a way not handled here
            }
        }
        if (hide) { if (exception && body.startsWith("||")) genericOff.add(body.substring(2).trimEnd('^', '/').substringBefore('/')); if (yes == 0) return }
        val types = if (yes != 0) yes else USUAL and no.inv()
        if (body.startsWith("||")) { body = body.substring(2); flags = flags or HOST } else if (body.startsWith("|")) { body = body.substring(1); flags = flags or START }
        if (body.endsWith("|")) { body = body.dropLast(1); flags = flags or END }
        body = body.trim('*').let { if (flags and CASE == 0) it.lowercase() else it }
        if (body.isEmpty() && on == null) return
        count++
        if (!exception && redirect == null && on == null && off == null && flags and HOST != 0 && types == USUAL && body.endsWith("^") && body.dropLast(1).all { alnum(it) || it == '.' || it == '-' }) {
            if (flags == HOST) { hosts.add(body.dropLast(1)); return }
            if (flags == HOST or THIRD) { thirdHosts.add(body.dropLast(1)); return }
        }
        val rule = Rule(body, flags, types, on, off, redirect)
        when { exception -> allow.add(rule); redirect != null -> { redirects.add(rule); if (options.split(',').none { it.startsWith("redirect-rule") }) block.add(rule) }
            flags and IMPORTANT != 0 -> important.add(rule); else -> block.add(rule) }
    }

    private fun element(m: MatchResult, trusted: Boolean, knows: (String, Boolean) -> String?) {
        val domains = m.groupValues[1].split(',').filter { it.isNotEmpty() }; val exception = m.groupValues[2].isNotEmpty(); val rule = m.groupValues[4].trim()
        if (rule.startsWith("+js(")) {
            val args = if (rule.length > 5) splitArgs(rule.substring(4, rule.length - 1)) else listOf("")
            if (exception && args == listOf("")) { scriptsOff.addAll(domains); return }
            if (domains.isEmpty() && !exception) return
            val fn = knows(args[0], trusted) ?: return
            scripts.add(domains, listOf(fn) + args.drop(1), exception); count++; return
        }
        if (m.groupValues[3].isNotEmpty() || SPECIAL.containsMatchIn(rule) || '{' in rule) return
        count++
        if (domains.isNotEmpty() || exception) { specific.add(domains, rule, exception); return }
        val name = Regex("""^[.#][\w-]+""").find(rule)?.value
        if (name != null) genericNames.merge(name, rule) { a, b -> "$a,$b" } else genericRest.add(rule)
    }

    // answers --------------------------------------------------------------------------------------------
    /** Null to let it pass, "" to block, or the name of a harmless stand-in to serve instead. */
    fun check(url: String, host: String, page: String, types: Int): String? {
        val low = url.lowercase(); val third = siteOf(host) != siteOf(page); val tokens = IntArray(64); var n = 0; var i = 0
        while (i < low.length && n < 64) {
            if (!alnum(low[i])) { i++; continue }
            var j = i; var h = 0
            while (j < low.length && alnum(low[j])) { h = 31 * h + low[j].code; j++ }
            if (j - i > 1) tokens[n++] = h
            i = j
        }
        val at = low.indexOf("://") + 3
        val fits = { r: Rule -> applies(r, url, low, at, host, page, third, types) }
        val must = important.find(tokens, n, fits)
        if (must == null) {
            val hit = types and USUAL != 0 && (inHosts(hosts, host) || third && inHosts(thirdHosts, host)) || block.find(tokens, n, fits) != null
            if (!hit || allow.find(tokens, n, fits) != null) return null
        }
        return redirects.find(tokens, n, fits)?.redirect ?: ""
    }

    private fun inHosts(set: HashSet<String>, host: String): Boolean {
        var h = host
        while (true) { if (h in set) return true; val dot = h.indexOf('.'); if (dot < 0) return false; h = h.substring(dot + 1) }
    }

    private fun under(page: String, d: String) = if (d.endsWith(".*")) { val b = d.dropLast(2); page.startsWith("$b.") || page.contains(".$b.") } else page == d || page.endsWith(".$d")

    private fun applies(r: Rule, url: String, low: String, at: Int, host: String, page: String, third: Boolean, types: Int): Boolean {
        if (r.types and types == 0 || r.flags and THIRD != 0 && !third || r.flags and FIRST != 0 && third) return false
        if (r.on != null && r.on.none { under(page, it) } || r.off != null && r.off.any { under(page, it) }) return false
        val s = if (r.flags and CASE != 0) url else low; val end = r.flags and END != 0
        if (r.flags and HOST != 0) {
            var i = at
            while (true) { if (match(r.text, 0, s, i, end)) return true; val dot = s.indexOf('.', i); if (dot < 0 || dot >= at + host.length) return false; i = dot + 1 }
        }
        if (r.flags and START != 0) return match(r.text, 0, s, 0, end)
        if (r.text.isEmpty()) return true
        val first = r.text[0]; var i = 0
        while (i <= s.length) {
            if (first != '^') { i = s.indexOf(first, i); if (i < 0) return false }
            if (match(r.text, 0, s, i, end)) return true
            i++
        }
        return false
    }

    /** * stands for anything, ^ for a character that separates words, or the end. */
    private fun match(p: String, pi: Int, s: String, si: Int, end: Boolean): Boolean {
        var i = pi; var j = si; var star = -1; var back = 0
        while (true) {
            if (i == p.length) { if (!end || j == s.length) return true }
            else if (p[i] == '*') { star = ++i; back = j; continue }
            else if (j < s.length && (p[i] == s[j] || p[i] == '^' && separator(s[j]))) { i++; j++; continue }
            else if (p[i] == '^' && j == s.length) { i++; continue }
            if (star < 0 || back >= s.length) return false
            i = star; j = ++back
        }
    }

    private fun keys(host: String): List<String> {
        val p = host.split('.'); val out = ArrayList<String>()
        for (i in p.indices) { out.add(p.drop(i).joinToString(".")); for (j in i + 1 until p.size) if (p.size - j <= 2) out.add(p.subList(i, j).joinToString(".") + ".*") }
        out.add("*"); return out
    }

    /** Selectors to hide on this host from the start. */
    fun hideOn(host: String): List<String> = specific.get(keys(host)) + if (noGeneric(host)) emptyList() else genericRest
    private fun noGeneric(host: String) = keys(host).any { it in genericOff }

    /** Selectors to hide because these class names and ids (".ad", "#top") are on the page. */
    fun hideNamed(host: String, names: List<String>): List<String> {
        if (noGeneric(host)) return emptyList()
        val found = names.mapNotNull { genericNames[it] }
        if (found.isEmpty()) return found
        val off = keys(host).flatMap { specific.allow[it] ?: emptySet() }.toSet()
        return if (off.isEmpty()) found else found.flatMap { it.split(',') }.filter { it !in off }
    }

    fun scriptsFor(host: String): List<List<String>> { val k = keys(host); return if (k.any { it in scriptsOff }) emptyList() else scripts.get(k) }
}
