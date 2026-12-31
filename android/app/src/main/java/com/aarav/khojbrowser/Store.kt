package com.aarav.khojbrowser

import android.content.ContentValues
import android.content.Context
import android.database.Cursor
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import java.security.KeyStore
import java.util.concurrent.Executors
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec
import kotlin.properties.ReadWriteProperty
import kotlin.reflect.KProperty

/** Settings. Each one redraws whatever shows it. */
class Prefs(app: Context) {
    private val file = app.getSharedPreferences("khoj", Context.MODE_PRIVATE)

    @Suppress("UNCHECKED_CAST")
    private inner class Of<T : Any>(val default: T, val changed: () -> Unit = {}) : ReadWriteProperty<Prefs, T> {
        private var value by mutableStateOf<T?>(null)
        override fun getValue(thisRef: Prefs, property: KProperty<*>): T = value ?: ((file.all[property.name]?.let { if (it is Set<*>) it.toSet() else it } ?: default) as T).also { value = it }
        override fun setValue(thisRef: Prefs, property: KProperty<*>, value: T) {
            this.value = value
            file.edit().apply { when (value) { is Boolean -> putBoolean(property.name, value); is Int -> putInt(property.name, value); is Long -> putLong(property.name, value)
                is Set<*> -> putStringSet(property.name, value as Set<String>); else -> putString(property.name, value.toString()) } }.apply()
            changed()
        }
    }

    var preset: String by Of("Dusk"); var mode: String by Of("Dark"); var barTop: Boolean by Of(false); var barHides: Boolean by Of(true); var clock: Boolean by Of(true)
    var engine: String by Of("DuckDuckGo"); var suggest: Boolean by Of(false)
    var shield: Boolean by Of(true); var lists: Set<String> by Of(setOf("easylist", "easyprivacy", "ublock", "privacy", "cookies")); var shieldOff: Set<String> by Of(emptySet())
    var malware: Boolean by Of(true); var https: Boolean by Of(true); var home: Boolean by Of(true); var cookies3p: Boolean by Of(false); var cleanLinks: Boolean by Of(true)
    var darkPages: Boolean by Of(false); var zoom: Int by Of(100); var desktop: Set<String> by Of(emptySet()); var noScript: Set<String> by Of(emptySet())
    var saver: Int by Of(1); var restore: Boolean by Of(true); var clearOnExit: Boolean by Of(false); var blocked: Long by Of(0L); var asked: Boolean by Of(false)
    var ai: String by Of("gemini"); var aiBase: String by Of(""); var aiModel: String by Of("")
    var hiddenTop: Set<String> by Of(emptySet())
}

/** API keys, sealed with a key that never leaves the phone's secure hardware. */
class Vault(app: Context) {
    private val file = app.getSharedPreferences("vault", Context.MODE_PRIVATE)
    private fun key(): SecretKey {
        val ks = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (ks.getKey("khoj", null) as? SecretKey)?.let { return it }
        return KeyGenerator.getInstance("AES", "AndroidKeyStore").apply {
            init(KeyGenParameterSpec.Builder("khoj", KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT).setBlockModes("GCM").setEncryptionPaddings("NoPadding").build())
        }.generateKey()
    }
    operator fun set(name: String, value: String) {
        if (value.isEmpty()) { file.edit().remove(name).apply(); return }
        val c = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.ENCRYPT_MODE, key()) }
        file.edit().putString(name, Base64.encodeToString(c.iv + c.doFinal(value.toByteArray()), Base64.NO_WRAP)).apply()
    }
    operator fun get(name: String): String = runCatching {
        val d = Base64.decode(file.getString(name, null) ?: return "", Base64.NO_WRAP)
        String(Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, d, 0, 12)) }.doFinal(d, 12, d.size - 12))
    }.getOrDefault("")
}

data class Mark(val id: Long, val parent: Long, val title: String, val url: String?) { val folder get() = url == null }
data class Visit(val url: String, val title: String, val at: Long, val count: Int = 1)
data class SavedTab(val id: Long, val url: String, val title: String, val group: Long, val state: ByteArray?)
data class Group(val id: Long, val name: String, val color: Int, val closed: Boolean = false)

class Store(app: Context) : SQLiteOpenHelper(app, "khoj.db", null, 1) {
    val io = Executors.newSingleThreadExecutor()!!
    var marksVersion by mutableIntStateOf(0); private set
    init { setWriteAheadLoggingEnabled(true) }

    override fun onCreate(db: SQLiteDatabase) {
        db.execSQL("CREATE TABLE marks(id INTEGER PRIMARY KEY, parent INTEGER NOT NULL DEFAULT 0, title TEXT NOT NULL, url TEXT, pos INTEGER NOT NULL DEFAULT 0)")
        db.execSQL("CREATE INDEX marks_parent ON marks(parent)"); db.execSQL("CREATE INDEX marks_url ON marks(url)")
        db.execSQL("CREATE TABLE visits(url TEXT PRIMARY KEY, title TEXT NOT NULL, host TEXT NOT NULL, count INTEGER NOT NULL, at INTEGER NOT NULL)")
        db.execSQL("CREATE INDEX visits_at ON visits(at)")
        db.execSQL("CREATE TABLE perms(host TEXT, kind TEXT, allow INTEGER, PRIMARY KEY(host, kind))")
        db.execSQL("CREATE TABLE tabs(id INTEGER PRIMARY KEY, url TEXT, title TEXT, grp INTEGER, pos INTEGER, state BLOB)")
        db.execSQL("CREATE TABLE groups(id INTEGER PRIMARY KEY, name TEXT, color INTEGER, closed INTEGER)")
    }
    override fun onUpgrade(db: SQLiteDatabase, old: Int, new: Int) {}

    private fun <T> list(sql: String, vararg args: Any, row: (Cursor) -> T): List<T> = readableDatabase.rawQuery(sql, args.map { it.toString() }.toTypedArray()).use { c -> ArrayList<T>(c.count).apply { while (c.moveToNext()) add(row(c)) } }
    private fun like(q: String) = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"

    // bookmarks
    private val mark = { c: Cursor -> Mark(c.getLong(0), c.getLong(1), c.getString(2), c.getString(3)) }
    fun marks(parent: Long) = list("SELECT id,parent,title,url FROM marks WHERE parent=? ORDER BY url IS NOT NULL, pos, id", parent, row = mark)
    fun allMarks() = list("SELECT id,parent,title,url FROM marks ORDER BY pos, id", row = mark)
    fun findMarks(q: String, n: Int = 200) = list("SELECT id,parent,title,url FROM marks WHERE title LIKE ? ESCAPE '\\' OR url LIKE ? ESCAPE '\\' LIMIT $n", like(q), like(q), row = mark)
    fun marked(url: String) = list("SELECT id,parent,title,url FROM marks WHERE url=? LIMIT 1", url, row = mark).firstOrNull()
    fun addMark(parent: Long, title: String, url: String?, id: Long? = null): Long {
        val v = ContentValues().apply { put("parent", parent); put("title", title.trim().ifEmpty { url ?: "Folder" }.take(300)); put("url", url); id?.let { put("id", it) }
            put("pos", list("SELECT COALESCE(MAX(pos),0)+1 FROM marks WHERE parent=?", parent) { it.getInt(0) }[0]) }
        return writableDatabase.insertWithOnConflict("marks", null, v, SQLiteDatabase.CONFLICT_REPLACE).also { marksVersion++ }
    }
    /** False if a folder would end up inside itself. */
    fun editMark(m: Mark, title: String, url: String?, parent: Long): Boolean {
        var p = parent; val up = allMarks().associate { it.id to it.parent }
        while (m.folder && p != 0L) { if (p == m.id) return false; p = up[p] ?: 0 }
        writableDatabase.update("marks", ContentValues().apply { put("title", title.trim().ifEmpty { m.title }); put("url", if (m.folder) null else url); put("parent", parent) }, "id=?", arrayOf("${m.id}"))
        marksVersion++; return true
    }
    /** Removes a bookmark, or a folder with everything in it. Returns what was removed, for Undo. */
    fun dropMark(m: Mark): List<Mark> {
        val all = allMarks().groupBy { it.parent }; val gone = arrayListOf(m); var i = 0
        while (i < gone.size) gone.addAll(all[gone[i++].id].orEmpty().filter { it !in gone })
        writableDatabase.run { beginTransaction(); try { gone.forEach { delete("marks", "id=?", arrayOf("${it.id}")) }; setTransactionSuccessful() } finally { endTransaction() } }
        marksVersion++; return gone
    }
    fun putBack(gone: List<Mark>) = gone.forEach { addMark(it.parent, it.title, it.url, it.id) }
    fun folders(): List<Pair<Long, String>> {
        val kids = allMarks().filter { it.folder }.groupBy { it.parent }; val out = arrayListOf(0L to "Bookmarks")
        fun walk(p: Long, path: String, deep: Int) { if (deep < 30) kids[p]?.forEach { val n = if (path.isEmpty()) it.title else "$path / ${it.title}"; out.add(it.id to n); walk(it.id, n, deep + 1) } }
        walk(0, "", 0); return out
    }
    fun importMarks(items: List<Triple<List<String>, String, String>>): Int {
        val db = writableDatabase; var n = 0; val have = allMarks(); val known = have.mapNotNull { it.url }.toHashSet(); val ids = HashMap<Pair<Long, String>, Long>()
        have.filter { it.folder }.forEach { ids[it.parent to it.title] = it.id }
        db.beginTransaction()
        try {
            for ((path, title, url) in items) if (known.add(url)) { var p = 0L; for (f in path) { val at = p; p = ids.getOrPut(at to f) { addMark(at, f, null) } }; addMark(p, title, url); n++ }
            db.setTransactionSuccessful()
        } finally { db.endTransaction() }
        return n
    }
    fun exportMarks(): String {
        val kids = allMarks().groupBy { it.parent }; val b = StringBuilder("<!DOCTYPE NETSCAPE-Bookmark-file-1>\n<META HTTP-EQUIV=\"Content-Type\" CONTENT=\"text/html; charset=UTF-8\">\n<TITLE>Bookmarks</TITLE>\n<H1>Bookmarks</H1>\n")
        fun walk(p: Long) { b.append("<DL><p>\n"); kids[p]?.forEach { if (it.folder) { b.append("<DT><H3>${Urls.escape(it.title)}</H3>\n"); walk(it.id) } else b.append("<DT><A HREF=\"${Urls.escape(it.url!!)}\">${Urls.escape(it.title)}</A>\n") }; b.append("</DL><p>\n") }
        walk(0); return b.toString()
    }

    // history
    private val visit = { c: Cursor -> Visit(c.getString(0), c.getString(1), c.getLong(2), c.getInt(3)) }
    fun visited(url: String, title: String) = io.execute {
        val db = writableDatabase; val now = System.currentTimeMillis()
        db.execSQL("INSERT INTO visits VALUES(?,?,?,1,?) ON CONFLICT(url) DO UPDATE SET count=count+1, at=excluded.at, title=CASE WHEN excluded.title='' THEN title ELSE excluded.title END".takeIf { android.os.Build.VERSION.SDK_INT >= 30 }
            ?: "INSERT OR REPLACE INTO visits VALUES(?,?,?,COALESCE((SELECT count+1 FROM visits WHERE url=?1),1),?)", arrayOf<Any>(url, title, Urls.host(url), now))
    }
    fun titled(url: String, title: String) = io.execute { writableDatabase.execSQL("UPDATE visits SET title=? WHERE url=?", arrayOf(title, url)) }
    fun history(q: String = "", n: Int = 500) = list("SELECT url,title,at,count FROM visits WHERE title LIKE ? ESCAPE '\\' OR url LIKE ? ESCAPE '\\' ORDER BY at DESC LIMIT $n", like(q), like(q), row = visit)
    fun top(n: Int) = list("SELECT 'https://'||host||'/', host, MAX(at), SUM(count) s FROM visits WHERE url LIKE 'https://%' GROUP BY host ORDER BY s DESC LIMIT $n", row = visit)
    fun suggest(q: String): List<Visit> = list("SELECT url,title,at,count FROM visits WHERE url LIKE ? ESCAPE '\\' OR title LIKE ? ESCAPE '\\' ORDER BY (host LIKE ? OR host LIKE ?) DESC, count DESC, at DESC LIMIT 6", like(q), like(q), "$q%", "www.$q%", row = visit)
    fun forget(url: String) { writableDatabase.delete("visits", "url=?", arrayOf(url)) }
    fun forgetSince(at: Long) { writableDatabase.delete("visits", "at>=?", arrayOf("$at")) }

    // what a site may do
    fun perm(host: String, kind: String) = list("SELECT allow FROM perms WHERE host=? AND kind=?", host, kind) { it.getInt(0) == 1 }.firstOrNull()
    fun perms(host: String) = list("SELECT kind,allow FROM perms WHERE host=?", host) { it.getString(0) to (it.getInt(1) == 1) }
    fun setPerm(host: String, kind: String, allow: Boolean?) {
        if (allow == null) writableDatabase.delete("perms", "host=? AND kind=?", arrayOf(host, kind))
        else writableDatabase.execSQL("INSERT OR REPLACE INTO perms VALUES(?,?,?)", arrayOf<Any>(host, kind, if (allow) 1 else 0))
    }
    fun clearPerms() { writableDatabase.delete("perms", null, null) }

    // open tabs
    fun saveTabs(tabs: List<SavedTab>, groups: List<Group>) = io.execute {
        val db = writableDatabase; db.beginTransaction()
        try {
            db.delete("tabs", null, null); db.delete("groups", null, null)
            tabs.forEachIndexed { i, t -> db.insert("tabs", null, ContentValues().apply { put("id", t.id); put("url", t.url); put("title", t.title); put("grp", t.group); put("pos", i); put("state", t.state?.takeIf { it.size < 400_000 }) }) }
            groups.forEach { g -> db.insert("groups", null, ContentValues().apply { put("id", g.id); put("name", g.name); put("color", g.color); put("closed", if (g.closed) 1 else 0) }) }
            db.setTransactionSuccessful()
        } finally { db.endTransaction() }
    }
    fun savedTabs() = list("SELECT id,url,title,grp,state FROM tabs ORDER BY pos") { SavedTab(it.getLong(0), it.getString(1), it.getString(2), it.getLong(3), it.getBlob(4)) }
    fun savedGroups() = list("SELECT id,name,color,closed FROM groups") { Group(it.getLong(0), it.getString(1), it.getInt(2), it.getInt(3) == 1) }
}
