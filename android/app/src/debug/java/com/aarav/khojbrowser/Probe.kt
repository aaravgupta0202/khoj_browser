package com.aarav.khojbrowser

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import org.json.JSONArray
import org.json.JSONObject

/** Lets tests/phone.py drive the app: adb shell am broadcast -n .../.Probe --es op tabs. Not part of the release build. */
class Probe : BroadcastReceiver() {
    override fun onReceive(c: Context, i: Intent) {
        val b = (c.applicationContext as KhojApp).browser; val a = i.getStringExtra("a").orEmpty(); val x = i.getStringExtra("b").orEmpty(); val t = b.current!!
        resultData = runCatching { when (i.getStringExtra("op")) {
            "state" -> JSONObject().put("url", t.url).put("title", t.title).put("loading", t.loading).put("error", t.error?.kind).put("blocked", t.blockedNow.get()).put("private", t.private).put("back", t.canBack).put("n", b.tabs.size).put("live", b.tabs.count { it.web != null })
                .put("screen", b.screen?.name).put("sheet", b.sheet?.let { (it as? Sheet.Ask)?.title ?: it.javaClass.simpleName }).put("text", (b.sheet as? Sheet.Ask)?.text).put("toast", b.toast?.first).put("status", b.shield.status).put("rules", b.shield.rules).put("video", b.video != null).put("bar", b.barShown).put("secure", b.activity?.window?.attributes?.flags?.and(0x2000) != 0)
                .put("tabs", JSONArray(b.tabs.map { JSONObject().put("url", it.url).put("title", it.name).put("group", b.groups.find { g -> g.id == it.group }?.name).put("private", it.private).put("live", it.web != null).put("thumb", it.thumb != null) })).put("groups", JSONArray(b.groups.map { it.name })).put("total", b.prefs.blocked).put("find", "${b.found}").put("canPrivate", Web.canBePrivate)
            "go" -> b.go(a); "new" -> b.openNew(a, x == "private"); "select" -> b.select(b.tabs[a.toInt()]); "close" -> b.close(b.tabs[a.toInt()]); "closeall" -> b.close(b.tabs.toList(), false); "back" -> b.back()
            "screen" -> { if (a == "Tabs") b.showTabs() else b.screen = if (a.isEmpty()) null else Screen.valueOf(a) }
            "sheet" -> b.sheet = when (a) { "Menu" -> Sheet.Menu; "Site" -> Sheet.Site; "Clear" -> Sheet.Clear; "TabMenu" -> Sheet.TabMenu(t); "Link" -> Sheet.Link(x, x + "/a.png"); "GroupMenu" -> Sheet.GroupMenu(b.groups[0]); "EditGroup" -> Sheet.EditGroup(null, listOf(t)); "EditMark" -> Sheet.EditMark(b.store.allMarks().first { !it.folder }, false); else -> null }
            "answer" -> { val s = b.sheet; b.sheet = null; if (s is Sheet.Ask) s.done(a == "yes") else if (s is Sheet.Login) s.done(a, x) }
            "undo" -> { b.toast?.second?.invoke(); b.toast = null }
            "group" -> b.group(b.tabs.filter { a in it.url }, x, Browser.COLORS[1]); "bysite" -> b.groupBySite()
            "mark" -> b.store.addMark(0, a, x); "import" -> b.store.importMarks(Urls.readBookmarks(a)); "export" -> b.store.exportMarks()
            "history" -> JSONArray(b.store.history(a).map { it.url + " " + it.title }); "reader" -> b.read(); "desktop" -> b.toggleDesktop(); "find" -> { b.finding = true; b.find(a) }; "reload" -> b.reload(); "home" -> b.home(); "trim" -> b.trim(1); "save" -> b.save()
            "shield" -> b.toggleShield(Urls.host(t.url)); "clear" -> b.clear(0, true, true, true, true); "vault" -> { b.vault[a] = x; b.vault[a] }
            "pref" -> { val f = b.prefs; when (a) { "preset" -> f.preset = x; "mode" -> { f.mode = x; b.activity?.recreate() }; "bar" -> f.barTop = x == "top"; "ai" -> f.ai = x; "aiBase" -> f.aiBase = x; "aiModel" -> f.aiModel = x; "dark" -> { f.darkPages = x == "1"; b.relook() }; "zoom" -> { f.zoom = x.toInt(); b.relook() }; "suggest" -> f.suggest = x == "1"; "script" -> { f.noScript = b.flip(f.noScript, x); t.web?.look() } } }
            "ask" -> { b.assistant.usePage = x == "page"; b.assistant.send(a) }; "chat" -> JSONObject().put("busy", b.assistant.busy).put("error", b.assistant.error).put("lines", JSONArray(b.assistant.lines.map { it.text }))
            "ua" -> { t.web!!.settings.userAgentString = a.ifEmpty { null }; t.web!!.loadUrl(x) }; "has" -> Web.has(a); "kill" -> t.web?.loadUrl("chrome://crash"); else -> "?" } }.fold({ it.toString() }, { "ERROR $it" })
    }
}
