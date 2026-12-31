package com.aarav.khojbrowser

import org.junit.Assert.*
import org.junit.Test

class UrlsTest {
    private fun from(s: String) = Urls.from(s, "DuckDuckGo")
    private val search = "https://duckduckgo.com/?q="

    @Test fun typed() {
        assertEquals("https://ndtv.com", from(" ndtv.com ")); assertEquals("https://a.co.in/x?y=1", from("a.co.in/x?y=1")); assertEquals("http://x.org", from("http://x.org")); assertEquals("https://x.org:8080/a", from("x.org:8080/a"))
        assertEquals("http://192.168.1.1", from("192.168.1.1")); assertEquals("http://localhost:3000", from("localhost:3000")); assertEquals("http://nas.local", from("nas.local"))
        assertEquals(search + "best+biryani", from("best biryani")); assertEquals(search + "cricket", from("cricket")); assertEquals(search + "3.14", from("3.14")); assertEquals("", from("  "))
        for (bad in listOf("javascript:alert(1)", "data:text/html,x", "file:///sdcard/a", "content://x", "intent://x#Intent;end", "user@mail.com")) assertTrue(bad, from(bad).startsWith(search))
    }
    @Test fun hosts() {
        assertEquals("evil.com", Urls.host("https://google.com@evil.com/")); assertEquals("evil.com", Urls.host("https://google.com:443@evil.com:8443/a@b")); assertEquals("evil.com", Urls.host("https://evil.com\\@google.com"))
        assertEquals("[::1]", Urls.host("http://[::1]:80/")); assertEquals("xn--80ak6aa92e.com", Urls.host("https://аррӏе.com/")); assertEquals("a.com", Urls.host("HTTPS://A.com.?x")); assertEquals("", Urls.host("about:blank"))
    }
    @Test fun home() {
        for (h in listOf("localhost", "router", "nas.local", "10.0.0.1", "192.168.0.1", "172.16.0.1", "172.31.9.9", "127.0.0.1", "169.254.1.1", "0.0.0.0", "[::1]", "[fe80::1]", "[fd00::1]", "[::ffff:192.168.1.1]", "[::ffff:c0a8:101]", "100.64.0.1")) assertTrue(h, Urls.isHome(h))
        for (h in listOf("example.com", "8.8.8.8", "172.32.0.1", "[2606:4700::1]", "")) assertFalse(h, Urls.isHome(h))
        assertTrue(Urls.reachesHome("example.com", "192.168.1.1")); assertFalse(Urls.reachesHome("192.168.1.5", "192.168.1.1")); assertFalse(Urls.reachesHome("", "192.168.1.1"))
    }
    @Test fun cleaning() {
        assertEquals("https://a.com/?id=1#x", Urls.clean("https://a.com/?utm_source=t&id=1&fbclid=9#x")); assertEquals("https://a.com/", Urls.clean("https://a.com/?gclid=1"))
        val same = "https://a.com/s?q=a%20b+c&&x"; assertEquals(same, Urls.clean(same))
        assertEquals("https://b.org/p?z=1", Urls.clean("https://www.google.com/url?sa=t&url=https%3A%2F%2Fb.org%2Fp%3Fz%3D1%26utm_medium%3Dx"))
        for (u in listOf("https://www.youtube.com/redirect?q=http%3A%2F%2F192.168.1.1", "https://l.facebook.com/l.php?u=javascript%3Aalert(1)")) assertEquals(u, Urls.clean(u))
    }
    @Test fun names() {
        assertEquals("a.pdf", Urls.fileName("../../x/a.pdf")); assertEquals("htaccess", Urls.fileName("..htaccess")); assertEquals("photofdp.apk", Urls.fileName("photo\u202efdp.apk")); assertEquals("download", Urls.fileName("..")); assertTrue(Urls.fileName("x".repeat(500) + ".pdf").let { it.length < 130 && it.endsWith(".pdf") })
    }
    @Test fun bookmarkFiles() {
        val html = "<DL><p><DT><H3 ADD_DATE=\"1\">Work</H3><DL><p><DT><A HREF=\"https://a.com/?x=1&amp;y=2\" ICON=\"data:x\">A &lt;b&gt;</A><DT><H3>Deep</H3><DL><p><DT><A HREF=\"https://b.com\">B</A></DL><p></DL><p><DT><A HREF=\"javascript:alert(1)\">no</A><DT><A HREF=\"https://c.com\"></A></DL>"
        assertEquals(listOf(Triple(listOf("Work"), "A <b>", "https://a.com/?x=1&y=2"), Triple(listOf("Work", "Deep"), "B", "https://b.com"), Triple(emptyList(), "https://c.com", "https://c.com")), Urls.readBookmarks(html))
    }
    @Test fun assistantKeepsNewest() {
        val m = Assistant.messages(listOf(true to "old".repeat(100), false to "x", true to "new"), "p".repeat(500), 400)
        assertEquals("system", m.getJSONObject(0).getString("role")); assertEquals("new", m.getJSONObject(m.length() - 1).getString("content")); assertEquals("user", m.getJSONObject(1).getString("role")); assertFalse("old" in m.toString())
    }
}
