package com.aarav.khojbrowser

import com.aarav.khojbrowser.Filters.Companion.FRAME
import com.aarav.khojbrowser.Filters.Companion.IMAGE
import com.aarav.khojbrowser.Filters.Companion.SCRIPT
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

class FiltersTest {
    private fun of(vararg rules: String) = Filters().apply { read(rules.asSequence(), true) }
    private fun Filters.hit(url: String, page: String = "site.com", types: Int = SCRIPT) = check(url, url.substringAfter("://").substringBefore('/').substringBefore(':'), page, types)

    @Test fun hostRules() {
        val f = of("||ads.com^", "||cdn.net^\$third-party", "||shop.com/banner")
        assertNotNull(f.hit("https://ads.com/x.js")); assertNotNull(f.hit("https://a.b.ads.com/x.js"))
        assertNull(f.hit("https://notads.com/x.js")); assertNull(f.hit("https://ads.com.evil.org/x"))
        assertNotNull(f.hit("https://cdn.net/a")); assertNull(f.hit("https://cdn.net/a", "www.cdn.net"))
        assertNotNull(f.hit("https://img.shop.com/banner1.png")); assertNull(f.hit("https://shop.com/x/banner"))
    }

    @Test fun patterns() {
        val f = of("/adframe.", "-ad-300x", "|https://start.com/a", "end.js|", "/track*pixel^", "&ad_id=", "/CaseY/*\$match-case")
        assertNotNull(f.hit("https://x.com/adframe.html")); assertNotNull(f.hit("https://x.com/a-ad-300x250.png"))
        assertNotNull(f.hit("https://start.com/abc")); assertNull(f.hit("https://x.com/?u=https://start.com/a"))
        assertNotNull(f.hit("https://x.com/end.js")); assertNull(f.hit("https://x.com/end.js?v=1"))
        assertNotNull(f.hit("https://x.com/track/me/pixel?1")); assertNotNull(f.hit("https://x.com/track.pixel")); assertNull(f.hit("https://x.com/track/pixels"))
        assertNotNull(f.hit("https://x.com/?a=1&ad_id=2")); assertNotNull(f.hit("https://x.com/CaseY/1")); assertNull(f.hit("https://x.com/casey/1"))
    }

    @Test fun options() {
        val f = of("||a.com^\$script", "||b.com^\$~image", "/promo.\$domain=site.com|~sub.site.com", "||c.com^\$important", "@@||c.com^", "||d.com^", "@@||d.com/ok^", "@@/fine/*\$domain=good.*", "||e.com^\$removeparam=x")
        assertNotNull(f.hit("https://a.com/x")); assertNull(f.hit("https://a.com/x", types = IMAGE))
        assertNull(f.hit("https://b.com/x", types = IMAGE)); assertNotNull(f.hit("https://b.com/x", types = FRAME))
        assertNotNull(f.hit("https://z.com/promo.js")); assertNull(f.hit("https://z.com/promo.js", "sub.site.com")); assertNull(f.hit("https://z.com/promo.js", "other.com"))
        assertNotNull(f.hit("https://c.com/x")); assertNotNull(f.hit("https://d.com/x")); assertNull(f.hit("https://d.com/ok/x"))
        assertNull(f.hit("https://d.com/fine/", "www.good.co.uk")); assertNull(f.hit("https://e.com/?x=1"))
    }

    @Test fun standInsNeedTrust() {
        assertEquals("noop.js", of("||t.com/a.js\$script,redirect=noop.js").hit("https://t.com/a.js"))
        assertNull(Filters().apply { read(sequenceOf("||t.com/a.js\$script,redirect=noop.js"), false) }.hit("https://t.com/a.js"))
        assertNull(of("||t.com/a.js\$script,redirect-rule=noop.js").hit("https://t.com/a.js"))
    }

    @Test fun hiding() {
        val f = of("##.ad-box", "###top-ad", "##.ad-box > img", "##div[data-ad]", "site.com##.promo", "site.com#@#.ad-box", "~x.com##.nox", "news.*##.n", "a.com##div:has-text(x)", "@@||quiet.com^\$generichide", "shop.com#@#.promo", "shop.com,site.com##.both")
        assertTrue(f.hideOn("www.site.com").containsAll(listOf(".promo", "div[data-ad]", ".nox", ".both")))
        assertFalse(".nox" in f.hideOn("x.com")); assertTrue(".n" in f.hideOn("news.co.in"))
        assertEquals(listOf("#top-ad"), f.hideNamed("other.com", listOf("#top-ad", ".x")))
        assertEquals(listOf(".ad-box > img"), f.hideNamed("site.com", listOf(".ad-box")))
        assertTrue(f.hideOn("quiet.com").none { it == "div[data-ad]" }); assertTrue(f.hideNamed("quiet.com", listOf(".ad-box")).isEmpty())
        assertTrue(f.hideOn("a.com").none { "has-text" in it })
    }

    @Test fun conditionsAndScriptlets() {
        val f = of("!#if env_firefox", "||fox.com^", "!#else", "||chrome.com^", "!#endif", "!#if env_mobile && !env_firefox", "||m.com^", "!#endif", "yt.com##+js(set, a.b, 'x,y', c\\,d)", "m.yt.com#@#+js()")
        assertNull(f.hit("https://fox.com/")); assertNotNull(f.hit("https://chrome.com/")); assertNotNull(f.hit("https://m.com/"))
        assertEquals(listOf(listOf("set", "a.b", "x,y", "c,d")), f.scriptsFor("www.yt.com")); assertTrue(f.scriptsFor("m.yt.com").isEmpty())
    }

    /** The real lists, if the desktop tests have downloaded them. */
    @Test fun realLists() {
        val dir = File(System.getProperty("java.io.tmpdir"), "khoj-test-lists").takeIf { File(it, "easylist.txt").exists() } ?: return
        val began = System.nanoTime(); val f = Filters()
        for (n in listOf("easylist", "easyprivacy", "ublock", "ublock-1", "ublock-2", "ublock-privacy", "cookies", "cookies-1")) File(dir, "$n.txt").takeIf { it.exists() }?.useLines { f.read(it, n.startsWith("ublock")) }
        println("${f.count} rules in ${(System.nanoTime() - began) / 1_000_000} ms")
        assertTrue(f.count > 100_000)
        for (u in listOf("https://www.google-analytics.com/analytics.js", "https://securepubads.g.doubleclick.net/tag/js/gpt.js", "https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js", "https://connect.facebook.net/en_US/fbevents.js"))
            assertNotNull(u, f.hit(u, "www.ndtv.com"))
        for (u in listOf("https://en.wikipedia.org/w/load.php", "https://m.media-amazon.com/images/I/21-lHLRbUgL.css", "https://code.jquery.com/jquery-3.7.1.min.js", "https://abs.twimg.com/responsive-web/client-web/main.js"))
            assertNull(u, f.hit(u, "www.example.com"))
        val t = System.nanoTime(); repeat(20_000) { f.hit("https://cdn.site${it % 300}.com/assets/js/app.${it % 90}.min.js?v=$it&utm=ad", "www.page${it % 50}.com") }
        val each = (System.nanoTime() - t) / 20_000 / 1000.0; println("$each microseconds a request"); assertTrue("$each", each < 400)
    }
}
