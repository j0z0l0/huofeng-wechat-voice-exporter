# -*- coding: utf-8 -*-
"""
core.py — GUI 调用的业务封装层
复用 exporter.py 的全部能力，向上暴露无交互的 API：
  ensure_decrypted()  带缓存的解密
  load_voice_list()   载入全部收藏语音（带本地/云端标记）
  export_items()      导出选中条目
  capture_items()     一次性扫描内存捕获云端语音（非交互）
所有日志仍走 exporter.say()，GUI 会把 stdout 重定向到自己的状态栏。
"""
import os, glob, time, sqlite3, re, hashlib
import exporter as ex

_ZSTD = None


def _zstd():
    global _ZSTD
    if _ZSTD is None:
        import zstandard
        _ZSTD = zstandard.ZstdDecompressor()
    return _ZSTD


def set_work_dir(path):
    """允许 GUI 指定工作目录（打包后 exe 同目录不可写时用用户目录）"""
    ex.WORK_DIR = path
    ex.KEY_FILE = os.path.join(path, "key_windows.txt")
    ex.DECRYPTED = os.path.join(path, "decrypted")
    ex.MISSING_JSON = os.path.join(path, "missing_voices.json")
    ex.DUMP_DIR = os.path.join(path, "silk_dumps")
    os.makedirs(ex.WORK_DIR, exist_ok=True)
    os.makedirs(ex.DUMP_DIR, exist_ok=True)


def probe_wechat():
    """返回 (root, acc)；找不到返回 (None, None)"""
    return ex.find_data_root()


def has_valid_key(root, acc):
    """只校验缓存密钥，不触发提取。返回 (ok, key_hex_or_None)"""
    msg0 = ex.get_msg0_path(root, acc)
    if not msg0 or not os.path.exists(ex.KEY_FILE):
        return False, None
    try:
        kh = open(ex.KEY_FILE, encoding="ascii").read().strip()
        return bool(ex.verify_key(kh, msg0)), kh
    except Exception:
        return False, None


def extract_key(root, acc):
    """关闭并等待用户重开微信后提取密钥（会先 taskkill 微信）"""
    msg0 = ex.get_msg0_path(root, acc)
    if not msg0:
        return None
    kh = ex.extract_key_interactive(msg0)
    if kh:
        os.makedirs(os.path.dirname(ex.KEY_FILE), exist_ok=True)
        with open(ex.KEY_FILE, "w", encoding="ascii") as f:
            f.write(kh + "\n")
    return kh


def ensure_decrypted(root, acc, key, progress=None):
    """只解密缺失或过期的库；返回解密后的 db_storage 根"""
    src_root = os.path.join(root, acc, "db_storage")
    dst_root = os.path.join(ex.DECRYPTED, acc, "db_storage")
    files = []
    for pat in ("favorite/favorite.db", "message/media_*.db", "message/message_0.db"):
        files += glob.glob(os.path.join(src_root, pat))
    files = sorted(files)
    total = len(files)
    for i, src in enumerate(files):
        rel = os.path.relpath(src, src_root)
        dst = os.path.join(dst_root, rel)
        fresh = (os.path.exists(dst) and os.path.getsize(dst) > 0
                 and os.path.getmtime(dst) >= os.path.getmtime(src))
        if not fresh:
            ex.decrypt_db_file(key, src, dst)
        if progress:
            progress(i + 1, total)
    return dst_root


def load_voice_list(root, acc, key, progress=None):
    """返回 (dec_root, items, get_voice)
    items: [{fav, fav_time, duration, dataid, dsrcid, srcname, fromusr, realchat, local, svr}]
    """
    dec = ensure_decrypted(root, acc, key, progress=progress)
    fdb = os.path.join(dec, "favorite", "favorite.db")
    uniq = ex.parse_favorites(fdb)
    svr_map, get_voice = ex.collect_local_voices(os.path.join(dec, "message"))
    for it in uniq:
        it["local"] = bool(it["dsrcid"] and int(it["dsrcid"]) in svr_map)
        if it["local"]:
            it["svr"] = int(it["dsrcid"])
    # 按收藏时间倒序，新的在前
    uniq.sort(key=lambda x: x.get("fav_time") or 0, reverse=True)
    return dec, uniq, get_voice


def export_items(items, get_voice, out_dir, fmts, denoise=0, progress=None):
    """导出选中条目（仅本地有数据的）；返回 (saved_paths, skipped)"""
    ex.OUT_DIR = out_dir
    ex.EXPORT_FMT = list(fmts)
    ex.DENOISE = int(denoise)
    os.makedirs(out_dir, exist_ok=True)
    saved, skipped = [], []
    total = len(items)
    for i, it in enumerate(items):
        if not it.get("local"):
            skipped.append(it)
            continue
        blob = get_voice(it["svr"]) if it.get("svr") else None
        if not blob:
            skipped.append(it)
            continue
        try:
            saved += ex.save_voice(blob, it)
        except Exception as e:
            ex.say("  (保存失败 fav%s: %s)" % (it.get("fav"), e), ex.RED)
            skipped.append(it)
        if progress:
            progress(i + 1, total, it)
    return saved, skipped


def capture_items(items, get_voice=None, progress=None):
    """一次性：扫描微信内存，把选中的云端语音匹配出来并保存。
    调用前用户需已在微信里播放过这些语音。返回 (captured, remaining)"""
    pid = ex.get_main_pid()
    if not pid:
        raise RuntimeError("未检测到微信进程，请先打开微信")
    ex.say("正在扫描微信内存（约 30 秒）…", ex.CYAN)
    blocks = ex.dump_silk_blocks(pid, timeout=30)
    ex.say("扫描到 %d 个缓存块，开始匹配…" % len(blocks), ex.CYAN)
    pending = list(items)
    captured = []
    total = len(pending)
    for idx, it in enumerate(pending):
        if not it.get("duration"):
            continue
        for fn in blocks:
            try:
                with open(fn, "rb") as f:
                    raw = f.read()
            except Exception:
                continue
            m = ex.find_voice(raw, it["duration"])
            if m:
                start, L, d = m
                try:
                    saved = ex.save_voice(raw[start:start + L], it)
                    captured.append((it, saved))
                    ex.say("  ✓ fav%s 已保存" % it.get("fav"), ex.GREEN)
                except Exception as e:
                    ex.say("  ✗ fav%s 保存失败: %s" % (it.get("fav"), e), ex.RED)
                break
        if progress:
            progress(idx + 1, total, it)
    remaining = [it for it in pending if it not in [c[0] for c in captured]]
    return captured, remaining


# ==================== 聊天语音 ====================

def media_svr_set(dec_root):
    """media 库里所有本地语音的 svr_id 集合"""
    s = set()
    for m in glob.glob(os.path.join(dec_root, "message", "media_*.db")):
        try:
            con = sqlite3.connect("file:" + m + "?mode=ro", uri=True)
            for r in con.execute("SELECT svr_id FROM VoiceInfo"):
                s.add(r[0])
            con.close()
        except Exception:
            pass
    return s


def load_chat_index(dec_root, progress=None):
    """返回会话列表：[{table, name, count}]，按语音条数倒序"""
    db = os.path.join(dec_root, "message", "message_0.db")
    con = sqlite3.connect("file:" + db + "?mode=ro", uri=True)
    cur = con.cursor()
    cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'Msg_%'")
    tables = [r[0] for r in cur.fetchall()]
    # 账号名 md5 -> 显示名
    names = {}
    for rowid, name in cur.execute("SELECT rowid, user_name FROM Name2Id"):
        if name:
            names[hashlib.md5(name.encode()).hexdigest()] = name
    out = []
    for i, t in enumerate(tables):
        try:
            c = cur.execute("SELECT COUNT(*) FROM %s WHERE local_type=34" % t).fetchone()[0]
        except Exception:
            c = 0
        if c:
            out.append({"table": t, "name": names.get(t[4:], t[4:] or t), "count": c})
        if progress:
            progress(i + 1, len(tables))
    con.close()
    out.sort(key=lambda x: -x["count"])
    return out


def load_chat_voices(dec_root, table, chat_name, svr_set=None, progress=None):
    """读取某个会话的语音条目（时长/发送人/时间），标记本地是否已有数据"""
    db = os.path.join(dec_root, "message", "message_0.db")
    con = sqlite3.connect("file:" + db + "?mode=ro", uri=True)
    cur = con.cursor()
    cur.execute("SELECT local_id,server_id,real_sender_id,create_time,message_content "
                "FROM %s WHERE local_type=34 ORDER BY create_time" % table)
    rows = cur.fetchall()
    # real_sender_id -> 名称
    sender_map = {}
    for rowid, name in cur.execute("SELECT rowid, user_name FROM Name2Id"):
        sender_map[rowid] = name or ""
    items = []
    for idx, (lid, svr, sender_id, ct, content) in enumerate(rows):
        dur, sender = 0, ""
        if content:
            try:
                xml = _zstd().decompress(content, max_output_size=16384).decode("utf-8", "ignore")
                m = re.search(r'voicelength="(\d+)"', xml)
                dur = int(m.group(1)) if m else 0
                s = re.search(r'fromusername="([^"]+)"', xml)
                sender = s.group(1) if s else ""
            except Exception:
                pass
        if not sender:
            sender = sender_map.get(sender_id, "")
        items.append({
            "fav": lid,
            "fav_time": ct,
            "duration": dur,
            "dataid": str(svr),
            "dsrcid": str(svr),
            "svr": svr,
            "srcname": chat_name,
            "sender": sender,
            "fromusr": sender,
            "local": (svr in svr_set) if svr_set is not None else True,
        })
        if progress:
            progress(idx + 1, len(rows))
    con.close()
    return items


def export_chat_items(items, get_voice, out_dir, chat_name, fmts, denoise=0, progress=None):
    """导出某个会话的语音，直接写入保存目录（文件名自带会话来源）"""
    ex.OUT_DIR = out_dir
    ex.EXPORT_FMT = list(fmts)
    ex.DENOISE = int(denoise)
    os.makedirs(ex.OUT_DIR, exist_ok=True)
    saved, skipped = [], []
    total = len(items)
    for i, it in enumerate(items):
        blob = get_voice(it["svr"]) if it.get("svr") else None
        if not blob or not it.get("local"):
            skipped.append(it)
            continue
        try:
            saved += ex.save_voice(blob, it)
        except Exception as e:
            ex.say("  (保存失败 %s: %s)" % (it.get("fav"), e), ex.RED)
            skipped.append(it)
        if progress:
            progress(i + 1, total, it)
    return saved, skipped
