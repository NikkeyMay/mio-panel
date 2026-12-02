# -*- coding: utf-8 -*-
"""澪 · 记忆（v2）：自动抽取的事实 + 遗忘曲线。

三层结构：
    messages   原始对话（永不遗忘，用于最近上下文）
    facts      事实（带 kind / importance / 槽位 / 取代关系）
    facts_fts  中文二元组索引

遗忘：R = exp(-Δt / S)，S 由类型、重要度、被想起次数决定。
被新事实取代（superseded_by）的旧事实不再注入，但不物理删除。
"""
from __future__ import annotations

import math
import re
import sqlite3
import time
import uuid

from .config import STATE, ensure_dirs

DB = STATE / "mio.db"

S0 = {"episodic": 4.5, "promise": 8.0, "profile": 14.0, "canon": 10 ** 9}
CLEAR, BLUR, DORMANT = 0.50, 0.15, 0.15


def _conn() -> sqlite3.Connection:
    ensure_dirs()
    conn = sqlite3.connect(DB, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    _init(conn)
    return conn


def _init(conn: sqlite3.Connection) -> None:
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS messages (
        id TEXT PRIMARY KEY,
        session TEXT NOT NULL,
        role TEXT NOT NULL,
        text TEXT NOT NULL,
        ts INTEGER NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_msg_ts ON messages(ts DESC);
    CREATE TABLE IF NOT EXISTS reminders (
        id TEXT PRIMARY KEY,
        text TEXT NOT NULL,
        due INTEGER NOT NULL,
        fired INTEGER DEFAULT 0,
        repeat TEXT DEFAULT '',
        created INTEGER NOT NULL
    );
    CREATE TABLE IF NOT EXISTS facts (
        id TEXT PRIMARY KEY,
        text TEXT NOT NULL,
        tags TEXT DEFAULT '',
        source TEXT DEFAULT '',
        ts INTEGER NOT NULL
    );
    """)
    # 迁移：补 v2 字段
    have = {r["name"] for r in conn.execute("PRAGMA table_info(facts)")}
    for col, ddl in (
        ("kind", "ALTER TABLE facts ADD COLUMN kind TEXT DEFAULT 'episodic'"),
        ("importance", "ALTER TABLE facts ADD COLUMN importance REAL DEFAULT 0.5"),
        ("pinned", "ALTER TABLE facts ADD COLUMN pinned INTEGER DEFAULT 0"),
        ("slot", "ALTER TABLE facts ADD COLUMN slot TEXT DEFAULT ''"),
        ("recall_count", "ALTER TABLE facts ADD COLUMN recall_count INTEGER DEFAULT 0"),
        ("last_recalled", "ALTER TABLE facts ADD COLUMN last_recalled INTEGER DEFAULT 0"),
        ("superseded_by", "ALTER TABLE facts ADD COLUMN superseded_by TEXT DEFAULT ''"),
        ("event_at", "ALTER TABLE facts ADD COLUMN event_at INTEGER DEFAULT 0"),
    ):
        if col not in have:
            conn.execute(ddl)

    row = conn.execute("SELECT sql FROM sqlite_master WHERE name='facts_fts'").fetchone()
    if row and row["sql"] and "content=" in row["sql"]:
        conn.execute("DROP TABLE facts_fts")
    conn.execute(
        "CREATE VIRTUAL TABLE IF NOT EXISTS facts_fts USING fts5("
        "idx_text, idx_tags, fid UNINDEXED, ts UNINDEXED)")
    conn.commit()

    # 老库补列：提醒的送达标记
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(reminders)")}
    if "delivered" not in cols:
        conn.execute("ALTER TABLE reminders ADD COLUMN delivered INTEGER DEFAULT 0")
        conn.commit()


# ---------------------------------------------------------------- 对话
def add_message(session: str, role: str, text: str) -> None:
    if not text:
        return
    with _conn() as conn:
        conn.execute("INSERT INTO messages(id, session, role, text, ts) VALUES (?,?,?,?,?)",
                     (uuid.uuid4().hex, session, role, text[:4000], int(time.time())))


def recent(n: int = 12, session: str = "default") -> list[dict]:
    with _conn() as conn:
        rows = conn.execute(
            "SELECT role, text FROM messages WHERE session=? ORDER BY ts DESC, rowid DESC LIMIT ?",
            (session, n)).fetchall()
    return [{"role": r["role"], "content": r["text"]} for r in reversed(rows)]


# ---------------------------------------------------------------- 索引
def _bigrams(text: str) -> list[str]:
    cjk = re.findall(r"[\u4e00-\u9fff]", text or "")
    grams = ["".join(cjk[i:i + 2]) for i in range(len(cjk) - 1)]
    words = re.findall(r"[A-Za-z0-9_]{2,}", text or "")
    return list(dict.fromkeys(grams + [w.lower() for w in words]))[:32]


def _bigram_set(text: str) -> set[str]:
    return set(_bigrams(text))


def _similar(a: str, b: str) -> bool:
    """判断两句话是不是同一件事：词袋相似 或 字面相似，任一命中即算重复。"""
    sa, sb = _bigram_set(a), _bigram_set(b)
    if not sa or not sb:
        return False
    jaccard = len(sa & sb) / len(sa | sb)
    if jaccard >= 0.6:
        return True
    import difflib

    return difflib.SequenceMatcher(None, a, b).ratio() >= 0.8


# ---------------------------------------------------------------- 事实
def add_fact(text: str, tags: str = "", source: str = "talk", kind: str = "episodic",
             importance: float = 0.5, slot: str = "") -> dict:
    text = (text or "").strip()
    if not text:
        return {"ok": False, "error": "空的"}
    kind = kind if kind in S0 else "episodic"
    importance = max(0.0, min(1.0, float(importance or 0.5)))
    now = int(time.time())
    with _conn() as conn:
        dup = conn.execute(
            "SELECT id FROM facts WHERE text=? AND superseded_by=''", (text,)).fetchone()
        if dup:
            return {"ok": True, "duplicated": True, "id": dup["id"]}
        # 语义近似：同一件事换个说法就不要重复记
        recent = conn.execute(
            "SELECT id, text FROM facts WHERE superseded_by='' ORDER BY ts DESC LIMIT 80").fetchall()
        for r in recent:
            if _similar(text, r["text"]):
                return {"ok": True, "duplicated": True, "id": r["id"], "similar": True}
        fid = uuid.uuid4().hex
        # 槽位覆盖：同一 slot 的旧事实标记被取代
        if slot:
            old = conn.execute(
                "SELECT id FROM facts WHERE slot=? AND superseded_by=''", (slot,)).fetchall()
            for r in old:
                conn.execute("UPDATE facts SET superseded_by=? WHERE id=?", (fid, r["id"]))
        conn.execute(
            "INSERT INTO facts(id, text, tags, source, ts, kind, importance, pinned, slot,"
            " recall_count, last_recalled, superseded_by, event_at)"
            " VALUES (?,?,?,?,?,?,?,0,?,0,0,'',0)",
            (fid, text[:500], tags[:120], source[:40], now, kind, importance, slot[:80]))
        conn.execute("INSERT INTO facts_fts(idx_text, idx_tags, fid, ts) VALUES (?,?,?,?)",
                     (" ".join(_bigrams(text)) or text, tags or "", fid, now))
        conn.commit()
    return {"ok": True, "id": fid}


def _row_retention(row: sqlite3.Row, now: int | None = None) -> float:
    if row["pinned"] or row["kind"] == "canon":
        return 1.0
    now = now or int(time.time())
    span = max(0.0, (now - int(row["ts"])) / 86400.0)
    # 单次离线超过 7 天，超出部分不计
    span = min(span, 7.0) + max(0.0, span - 7.0) * 0.15
    s0 = S0.get(row["kind"] or "episodic", 4.5)
    stab = s0 * (1 + 0.6 * math.log(1 + int(row["recall_count"] or 0))) * (
        0.4 + 2.6 * float(row["importance"] or 0.5))
    return math.exp(-span / max(stab, 0.1))


def clarity(r: float) -> str:
    if r >= CLEAR:
        return "清晰"
    if r >= BLUR:
        return "模糊"
    return "沉睡"


def search_facts(query: str, limit: int = 5) -> list[dict]:
    """规则检索：FTS 取候选 → 相关性 + 保持度 → 排序。不调用 LLM。"""
    grams = _bigrams(query)
    if not grams:
        return []
    expr = " OR ".join('"%s"' % g for g in grams)
    try:
        with _conn() as conn:
            rows = conn.execute(
                "SELECT f.* FROM facts_fts fts JOIN facts f ON f.id = fts.fid "
                "WHERE facts_fts MATCH ? AND f.superseded_by='' "
                "ORDER BY rank LIMIT 24", (expr,)).fetchall()
    except Exception:
        return []

    now = int(time.time())
    scored = []
    for idx, row in enumerate(rows):
        rel = 1.0 / (1.0 + idx * 0.35)          # 名次越前越相关
        ret = _row_retention(row, now)
        final = 0.7 * rel + 0.3 * ret
        if ret < DORMANT and rel < 0.6:          # 沉睡的只在高相关时放行
            continue
        scored.append((final, rel, ret, row))
    scored.sort(key=lambda x: -x[0])

    out = []
    for final, rel, ret, row in scored[:limit]:
        out.append({
            "id": row["id"], "text": row["text"], "tags": row["tags"],
            "kind": row["kind"], "importance": row["importance"],
            "retention": round(ret, 3), "clarity": clarity(ret),
            "score": round(final, 3), "pinned": bool(row["pinned"]),
        })
    return out


def touch_recall(ids: list[str]) -> None:
    if not ids:
        return
    now = int(time.time())
    with _conn() as conn:
        for fid in ids:
            conn.execute("UPDATE facts SET recall_count=recall_count+1, last_recalled=? WHERE id=?",
                         (now, fid))
        conn.commit()


def set_pinned(fid: str, pinned: bool) -> dict:
    with _conn() as conn:
        conn.execute("UPDATE facts SET pinned=? WHERE id=?", (1 if pinned else 0, fid))
        conn.commit()
    return {"ok": True}


def list_facts(limit: int = 50, include_superseded: bool = False) -> list[dict]:
    now = int(time.time())
    sql = "SELECT * FROM facts"
    if not include_superseded:
        sql += " WHERE superseded_by=''"
    sql += " ORDER BY ts DESC LIMIT ?"
    with _conn() as conn:
        rows = conn.execute(sql, (limit,)).fetchall()
    out = []
    for row in rows:
        ret = _row_retention(row, now)
        out.append({
            "id": row["id"], "text": row["text"], "kind": row["kind"],
            "tags": row["tags"], "importance": row["importance"],
            "pinned": bool(row["pinned"]), "retention": round(ret, 3),
            "clarity": clarity(ret), "ts": row["ts"],
            "superseded_by": row["superseded_by"],
        })
    return out


def stats() -> dict:
    with _conn() as conn:
        msgs = conn.execute("SELECT COUNT(*) c FROM messages").fetchone()["c"]
        facts = conn.execute("SELECT COUNT(*) c FROM facts WHERE superseded_by=''").fetchone()["c"]
        dormant = conn.execute("SELECT COUNT(*) c FROM facts WHERE superseded_by=''").fetchone()["c"]
    return {"messages": msgs, "facts": facts, "db": str(DB)}


def render_context(query: str, limit: int = 5) -> str:
    """给模型的记忆块：带清晰度标签，指示自然使用。"""
    facts = search_facts(query, limit)
    if not facts:
        return ""
    lines = ["你记得这些事（按清晰度标注；只在相关时自然带出，不要逐条复述）："]
    for f in facts:
        lines.append("- [%s] %s" % (f["clarity"], f["text"]))
    touch_recall([f["id"] for f in facts])
    return "\n".join(lines)


def compact() -> dict:
    """把已有的近似重复事实合并：保留最新一条，旧的标记为被取代。"""
    with _conn() as conn:
        rows = conn.execute(
            "SELECT id, text FROM facts WHERE superseded_by='' ORDER BY ts DESC").fetchall()
        kept: list[tuple[str, str]] = []
        merged = 0
        for row in rows:
            dup = next((k for k in kept if _similar(row["text"], k[1])), None)
            if dup:
                conn.execute("UPDATE facts SET superseded_by=? WHERE id=?", (dup[0], row["id"]))
                merged += 1
            else:
                kept.append((row["id"], row["text"]))
        conn.commit()
    return {"ok": True, "merged": merged, "kept": len(kept)}


def delete_fact(fid: str) -> dict:
    """用户主动删除：真删（连索引一起）。"""
    with _conn() as conn:
        conn.execute("DELETE FROM facts_fts WHERE fid=?", (fid,))
        cur = conn.execute("DELETE FROM facts WHERE id=?", (fid,))
        conn.commit()
        return {"ok": True, "deleted": cur.rowcount}


def update_fact(fid: str, text: str | None = None, importance: float | None = None) -> dict:
    with _conn() as conn:
        row = conn.execute("SELECT * FROM facts WHERE id=?", (fid,)).fetchone()
        if not row:
            return {"ok": False, "error": "没有这条"}
        new_text = (text if text is not None else row["text"]).strip()[:500]
        new_imp = float(row["importance"] if importance is None else importance)
        new_imp = max(0.0, min(1.0, new_imp))
        conn.execute("UPDATE facts SET text=?, importance=? WHERE id=?", (new_text, new_imp, fid))
        conn.execute("DELETE FROM facts_fts WHERE fid=?", (fid,))
        conn.execute("INSERT INTO facts_fts(idx_text, idx_tags, fid, ts) VALUES (?,?,?,?)",
                     (" ".join(_bigrams(new_text)) or new_text, row["tags"] or "", fid, row["ts"]))
        conn.commit()
    return {"ok": True}




# ---------------------------------------------------------------- 提醒
def add_reminder(text: str, due_ts: int, repeat: str = "") -> dict:
    body = (text or "").strip()
    if not body:
        return {"ok": False, "error": "提醒内容是空的"}
    rid = uuid.uuid4().hex
    with _conn() as conn:
        conn.execute("INSERT INTO reminders(id, text, due, fired, repeat, created)"
                     " VALUES (?,?,?,0,?,?)",
                     (rid, body[:200], int(due_ts), repeat, int(time.time())))
        conn.commit()
    return {"ok": True, "id": rid, "due": int(due_ts)}


def due_reminders(now: int | None = None) -> list[dict]:
    now = now or int(time.time())
    with _conn() as conn:
        rows = conn.execute(
            "SELECT * FROM reminders WHERE fired=0 AND due<=? ORDER BY due", (now,)).fetchall()
    return [dict(r) for r in rows]


def fire_reminder(rid: str) -> None:
    with _conn() as conn:
        row = conn.execute("SELECT * FROM reminders WHERE id=?", (rid,)).fetchone()
        if not row:
            return
        if row["repeat"] == "daily":
            conn.execute("UPDATE reminders SET due=due+86400 WHERE id=?", (rid,))
        else:
            conn.execute("UPDATE reminders SET fired=1, delivered=0 WHERE id=?", (rid,))
        conn.commit()


def list_reminders(limit: int = 50) -> list[dict]:
    with _conn() as conn:
        rows = conn.execute(
            "SELECT * FROM reminders WHERE fired=0 ORDER BY due LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def pending_deliveries() -> list[dict]:
    """已经到点、但还没送到界面的提醒。"""
    with _conn() as conn:
        rows = conn.execute(
            "SELECT * FROM reminders WHERE fired=1 AND delivered=0 ORDER BY due").fetchall()
    return [dict(r) for r in rows]


def mark_delivered(rid: str) -> None:
    with _conn() as conn:
        conn.execute("UPDATE reminders SET delivered=1 WHERE id=?", (rid,))
        conn.commit()


def delete_reminder(rid: str) -> dict:
    with _conn() as conn:
        cur = conn.execute("DELETE FROM reminders WHERE id=?", (rid,))
        conn.commit()
    return {"ok": True, "deleted": cur.rowcount}


def parse_when(text: str) -> int | None:
    """把「今晚八点」「明天早上七点半」「30分钟后」「2026-12-05 18:00」解析成时间戳。"""
    import datetime as _dt
    import re as _re

    s = (text or "").strip()
    if not s:
        return None

    # 中文数字转阿拉伯数字：七点半 → 7点半，十一点 → 11点，二十点 → 20点
    cn = {"零": 0, "〇": 0, "一": 1, "两": 2, "二": 2, "三": 3, "四": 4,
          "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
    def _num(mo):
        raw = mo.group(0)
        if raw == "十":
            return "10"
        if "十" in raw:
            left, _, right = raw.partition("十")
            tens = cn.get(left, 1) if left else 1
            ones = cn.get(right, 0) if right else 0
            return str(tens * 10 + ones)
        return str(cn.get(raw, raw))

    s = _re.sub(r"[零〇一两二三四五六七八九十]{1,3}(?=\s*(?:点|时|分|小时|分钟|天|日|号|月|$))", _num, s)
    now = _dt.datetime.now()

    m = _re.search(r"(\d+)\s*分钟后", s)
    if m:
        return int((now + _dt.timedelta(minutes=int(m.group(1)))).timestamp())
    m = _re.search(r"(\d+)\s*小时后", s)
    if m:
        return int((now + _dt.timedelta(hours=int(m.group(1)))).timestamp())

    m = _re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})\s*(\d{1,2})?:?(\d{2})?", s)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        h = int(m.group(4) or 0)
        mi = int(m.group(5) or 0)
        return int(_dt.datetime(y, mo, d, h, mi).timestamp())

    base = now
    if "明天" in s:
        base = now + _dt.timedelta(days=1)
    elif "后天" in s:
        base = now + _dt.timedelta(days=2)

    hour = None
    minute = 0
    m = _re.search(r"(\d{1,2})\s*[点:时]\s*(半|(\d{1,2})\s*分?)?", s)
    if m:
        hour = int(m.group(1))
        if m.group(2) == "半":
            minute = 30
        elif m.group(3):
            minute = int(m.group(3))
    if hour is None:
        if "早上" in s or "上午" in s:
            hour = 8
        elif "中午" in s:
            hour = 12
        elif "下午" in s:
            hour = 15
        elif "晚上" in s or "今晚" in s:
            hour = 20
        elif "凌晨" in s:
            hour = 2
    if hour is None:
        if "明天" in s or "后天" in s:
            hour = 9      # 只说「明天」没说几点，默认早上九点
        else:
            return None
    if ("下午" in s or "晚上" in s or "今晚" in s) and hour < 12:
        hour += 12
    target = base.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now and "明天" not in s and "后天" not in s:
        target += _dt.timedelta(days=1)
    return int(target.timestamp())


if __name__ == "__main__":
    import sys as _sys

    if len(_sys.argv) > 1 and _sys.argv[1] == "compact":
        print(compact())
    else:
        print(stats())
