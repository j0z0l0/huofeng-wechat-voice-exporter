#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
微信 4.0 收藏语音导出工具 (WeChat 4.0 Favorite Voice Exporter)
==============================================================
功能：
  1. 自动获取微信数据库密钥（首次需要重启一次微信）
  2. 一键导出本地已有的收藏语音
  3. 对云端语音：你在微信里播放一条，工具自动从内存捕获并保存
  4. 自由选择导出格式（.silk / .wav）与导出位置

仅供导出个人自己的微信语音数据使用。
"""
import os, sys, re, glob, json, time, sqlite3, hashlib, subprocess, datetime, tempfile

# ============ 环境与路径 ============
HERE = os.path.dirname(os.path.abspath(__file__))
WORK_DIR = os.path.join(HERE, "_work")                       # 工作目录(密钥/解密缓存)
KEY_FILE = os.path.join(WORK_DIR, "key_windows.txt")
DECRYPTED = os.path.join(WORK_DIR, "decrypted")
MISSING_JSON = os.path.join(WORK_DIR, "missing_voices.json")
DUMP_DIR = os.path.join(WORK_DIR, "silk_dumps")
os.makedirs(WORK_DIR, exist_ok=True)
os.makedirs(DUMP_DIR, exist_ok=True)

# 运行期可配置
OUT_DIR = None          # 导出目录（用户选择）
EXPORT_FMT = ["silk"]   # 导出格式：["silk"], ["wav"], ["silk","wav"]
DENOISE = 0             # 降噪强度：0=原始, 1=轻度, 2=较强

CYAN = "\033[96m"; GREEN = "\033[92m"; YELLOW = "\033[93m"; RED = "\033[91m"; DIM = "\033[90m"; RST = "\033[0m"

def say(msg, color=""):
    print(f"{color}{msg}{RST}", flush=True)

def ask(prompt, default=None):
    try:
        r = input(prompt).strip()
    except EOFError:
        return default if default is not None else ""
    return r if r else (default if default is not None else "")

# ---- 自动探测微信数据根目录 ----
def find_data_root():
    """按以下顺序查找微信 4.0 数据目录，返回 (root, 账号目录名)。

    1. 环境变量 WXVOICE_DATA_ROOT 指定的目录（自定义安装位置）
    2. 所有盘符下的 xwechat_files
    3. 用户目录下的 Documents/xwechat_files
    """
    cands = []

    env = os.environ.get("WXVOICE_DATA_ROOT")
    if env and os.path.isdir(env):
        cands.append(env)

    if os.name == "nt":
        import string
        for letter in string.ascii_uppercase:
            p = os.path.join(letter + ":\\", "xwechat_files")
            try:
                if os.path.isdir(p):
                    cands.append(p)
            except OSError:
                pass
    else:
        for base in ("/Users", "/home"):
            if os.path.isdir(base):
                for user in os.listdir(base):
                    p = os.path.join(base, user, "xwechat_files")
                    if os.path.isdir(p):
                        cands.append(p)

    home = os.path.expanduser("~")
    for parts in (("Documents", "xwechat_files"),
                  ("文档", "xwechat_files"),
                  ("Desktop", "xwechat_files")):
        p = os.path.join(home, *parts)
        if os.path.isdir(p):
            cands.append(p)

    seen = set()
    for root in cands:
        if root in seen:
            continue
        seen.add(root)
        try:
            subs = os.listdir(root)
        except OSError:
            continue
        for sub in subs:
            if os.path.isdir(os.path.join(root, sub, "db_storage")):
                return root, sub
    return None, None

def save_voice(silk_bytes, it):
    """按用户选择的格式与目录保存一条语音，返回保存的文件路径列表"""
    saved = []
    dt = datetime.datetime.fromtimestamp(it['fav_time']).strftime('%Y%m%d_%H%M') if it['fav_time'] else 'unknown'
    base = f"fav{it['fav']}_{dt}"
    if it['srcname']:
        base += "_" + safe(it['srcname'])
    base = base[:100]
    # 直接放在导出目录，不再为每条语音建子文件夹；同名时自动加序号
    stem = base[:96]
    n = 1
    while (os.path.exists(os.path.join(OUT_DIR, base + ".silk")) or
           os.path.exists(os.path.join(OUT_DIR, base + ".wav"))):
        n += 1
        base = f"{stem}_{n}"
    os.makedirs(OUT_DIR, exist_ok=True)
    fdir = OUT_DIR
    if "silk" in EXPORT_FMT:
        p = os.path.join(fdir, f"{base}.silk")
        with open(p, "wb") as f:
            f.write(silk_bytes)
        saved.append(p)
    if "wav" in EXPORT_FMT:
        try:
            import pilk
            p = os.path.join(fdir, f"{base}.wav")
            pilk.silk_to_wav(_tmp_silk(silk_bytes), p)
            if DENOISE:
                denoise_wav(p, p, strength=0.8 if DENOISE == 1 else 1.6)
            saved.append(p)
        except Exception as e:
            say(f"    (wav 转换失败: {e})", RED)
    return saved

def _tmp_silk(data):
    p = os.path.join(WORK_DIR, "_s.silk")
    with open(p, "wb") as f:
        f.write(data)
    return p

# ============ 步骤 1：数据库密钥 ============
def verify_key(raw_hex, msg0):
    try:
        raw = bytes.fromhex(raw_hex)
    except ValueError:
        return False
    if len(raw) != 32:
        return False
    from Crypto.Cipher import AES
    with open(msg0, "rb") as f:
        page1 = f.read(4096)
    if len(page1) != 4096:
        return False
    salt, iv, ct = page1[:16], page1[4016:4032], page1[16:32]
    enc = hashlib.pbkdf2_hmac("sha512", raw, salt, 256000, 32)
    try:
        pt = AES.new(enc, AES.MODE_CBC, iv).decrypt(ct)
    except Exception:
        return False
    return pt[0] == 0x10 and pt[1] == 0x00 and pt[4] == 0x50 and pt[5] == 0x40 and pt[7] == 0x20

def get_msg0_path(root, acc):
    g = glob.glob(os.path.join(root, acc, "db_storage", "message", "message_0.db"))
    return g[0] if g else None

def load_or_extract_key(root, acc):
    msg0 = get_msg0_path(root, acc)
    if not msg0:
        say("✗ 未找到微信数据目录(db_storage)。请确认微信已安装并登录过。", RED)
        return None
    if os.path.exists(KEY_FILE):
        try:
            kh = open(KEY_FILE, encoding="ascii").read().strip()
            if verify_key(kh, msg0):
                say("✓ 使用已有数据库密钥（有效）", GREEN)
                return kh
            say("密钥已失效（可能账号/设备变了），重新提取…", YELLOW)
        except Exception:
            pass
    say("正在获取微信数据库密钥…", CYAN)
    kh = extract_key_interactive(msg0)
    if kh:
        with open(KEY_FILE, "w", encoding="ascii") as f:
            f.write(kh + "\n")
        say(f"✓ 密钥已获取并保存", GREEN)
    return kh

def main_pid():
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
        "Get-Process Weixin -EA SilentlyContinue | Where-Object {$_.WorkingSet64 -gt 20MB} | Sort-Object WorkingSet64 -Descending | Select-Object -First 1 -ExpandProperty Id"],
        capture_output=True, text=True)
    s = r.stdout.strip()
    return int(s) if s.isdigit() else None

def extract_key_interactive(msg0):
    import frida
    from Crypto.Cipher import AES
    with open(msg0, "rb") as f:
        page1 = f.read(4096)
    salt, iv, ct = page1[:16], page1[4016:4032], page1[16:32]
    def hdr_ok(pt):
        return pt[0] == 0x10 and pt[1] == 0x00 and pt[4] == 0x50 and pt[5] == 0x40 and pt[7] == 0x20
    found = {}
    def on_msg(m, d):
        if m.get("type") != "send":
            return
        p = m.get("payload", "")
        if not isinstance(p, str):
            return
        if p.startswith("KEY:"):
            kh = p[4:]
            if kh in found:
                return
            k = bytes.fromhex(kh)
            try:
                enc = hashlib.pbkdf2_hmac("sha512", k, salt, 256000, 32)
                if hdr_ok(AES.new(enc, AES.MODE_CBC, iv).decrypt(ct)):
                    found[kh] = "raw"
                    say("*** RAW KEY captured ***", GREEN)
                    return
            except Exception:
                pass
        else:
            say("  " + p, DIM)

    subprocess.run(["taskkill", "/F", "/IM", "Weixin.exe"], capture_output=True)
    for _ in range(100):
        if main_pid() is None:
            break
        time.sleep(0.1)
    say(">>> 工具即将关闭微信，请你在桌面重新打开微信并登录 <<<", YELLOW)
    say(">>> 等待微信启动并捕获密钥（最多 180 秒）… <<<", CYAN)
    dev = frida.get_local_device()
    pid, deadline = None, time.time() + 180
    while time.time() < deadline:
        pid = main_pid()
        if pid:
            break
        time.sleep(0.04)
    if not pid:
        say("✗ 微信未启动，无法获取密钥", RED)
        return None
    session = dev.attach(pid)
    JS = r"""
    var m = Process.findModuleByName("Weixin.dll");
    var kh = Memory.scanSync(m.base, m.size, "22 ae 28 d7 98 2f 8a 42");
    if (!kh.length) { send("ERR: SHA512 K-table not found"); throw 0; }
    var Ktab = kh[0].address;
    var lea = null;
    ["48 8d","4c 8d"].forEach(function(op){
      ["05","0d","15","1d","25","2d","35","3d"].forEach(function(mr){
        if (lea) return;
        try { Memory.scanSync(m.base, m.size, op + " " + mr).forEach(function(r){
          if (lea) return;
          var I = r.address, disp = I.add(3).readS32();
          if (I.add(7).add(disp).equals(Ktab)) lea = I;
        }); } catch(e){}
      });
    });
    if (!lea) { send("ERR: K-table xref not found"); throw 0; }
    var entry = null;
    for (var b = 0; b < 8192; b++) {
      var a = lea.sub(b);
      try { if (new Uint8Array(a.sub(1).readByteArray(1))[0] === 0xCC) { entry = a; break; } } catch(e){}
    }
    if (!entry) { send("ERR: entry not found"); throw 0; }
    function checkPad(p, pad) {
      try { var b = new Uint8Array(p.readByteArray(128)); for (var j=32;j<128;j++) if (b[j]!==pad) return null;
        var s=""; for (var k=0;k<32;k++) s+=('0'+(b[k]^pad).toString(16)).slice(-2); return s; } catch(e){ return null; }
    }
    var seen = {};
    Interceptor.attach(entry, { onEnter: function(){
      var ip = checkPad(this.context.rdx, 0x36); if (ip && !seen[ip]) { seen[ip]=1; send("KEY:" + ip); }
    }});
    send("hooked sha512; waiting for PBKDF2...");
    """
    sc = session.create_script(JS)
    sc.on("message", on_msg)
    sc.load()
    t0 = time.time()
    while time.time() - t0 < 180 and not any(v == "raw" for v in found.values()):
        time.sleep(0.1)
    try:
        session.detach()
    except Exception:
        pass
    raws = [k for k, v in found.items() if v == "raw"]
    return raws[0] if raws else None

# ============ 步骤 2：解密数据库 ============
def aes_cbc_dec(key, iv, data):
    from Crypto.Cipher import AES
    return AES.new(key, AES.MODE_CBC, iv).decrypt(data)

def decrypt_db_file(raw_hex, src, dst):
    raw = bytes.fromhex(raw_hex)
    with open(src, "rb") as f:
        data = f.read()
    PAGE, RESERVE, SALT_SZ = 4096, 80, 16
    if len(data) < PAGE or len(data) % PAGE:
        return False
    salt = data[:SALT_SZ]
    enc = hashlib.pbkdf2_hmac("sha512", raw, salt, 256000, 32)
    rstart = PAGE - RESERVE
    iv0 = data[rstart:rstart + 16]
    pt0 = aes_cbc_dec(enc, iv0, data[SALT_SZ:rstart])
    if not (pt0[0] == 0x10 and pt0[1] == 0x00 and pt0[4] == 0x50 and pt0[5] == 0x40 and pt0[7] == 0x20):
        return False
    out = bytearray(b"SQLite format 3\x00")
    out += pt0 + data[rstart:PAGE]
    for i in range(1, len(data) // PAGE):
        page = data[i * PAGE:(i + 1) * PAGE]
        iv = page[rstart:rstart + 16]
        out += aes_cbc_dec(enc, iv, page[:rstart]) + page[rstart:]
    parent = os.path.dirname(dst)
    os.makedirs(parent, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=os.path.basename(dst) + ".", dir=parent)
    os.close(fd)  # 立即关闭 mkstemp 打开的句柄，避免 Windows 文件锁
    try:
        with open(tmp, "wb") as f:
            f.write(out)
        if os.path.exists(dst):
            try:
                os.remove(dst)
            except OSError:
                pass
        os.replace(tmp, dst)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return True

def decrypt_needed(raw_hex, root, acc):
    src_root = os.path.join(root, acc, "db_storage")
    dst_root = os.path.join(DECRYPTED, acc, "db_storage")
    wanted = []
    for pat in ("favorite/favorite.db", "message/media_*.db", "message/message_0.db"):
        wanted += glob.glob(os.path.join(src_root, pat))
    ok = 0
    for src in sorted(wanted):
        rel = os.path.relpath(src, src_root)
        dst = os.path.join(dst_root, rel)
        if decrypt_db_file(raw_hex, src, dst):
            ok += 1
    say(f"✓ 数据库解密完成（{ok} 个）", GREEN)
    return dst_root

# ============ 步骤 3：本地语音导出 ============
def parse_favorites(fdb):
    con = sqlite3.connect(f'file:{fdb}?mode=ro', uri=True)
    cur = con.cursor()
    cur.execute('SELECT local_id, type, update_time, content, fromusr, realchatname FROM fav_db_item ORDER BY update_time')
    rows = cur.fetchall()
    con.close()
    items = []
    for local_id, ftype, utime, content, fromusr, realchat in rows:
        if not content:
            continue
        if '<datafmt>silk</datafmt>' not in content and 'datafmt>silk<' not in content:
            continue
        for m in re.finditer(r'<dataitem\b([^>]*)>(.*?)</dataitem>', content, re.S):
            block = '<dataitem' + m.group(1) + '>' + m.group(2) + '</dataitem>'
            if '<datafmt>silk</datafmt>' not in block and 'datafmt>silk<' not in block:
                continue
            def g(p):
                mm = re.search(p, block)
                return mm.group(1) if mm else ''
            dur = re.search(r'<duration>(\d+)</duration>', block)
            full = re.search(r'<fullsize>(\d+)</fullsize>', block)
            items.append({
                'fav': local_id, 'fav_type': ftype, 'fav_time': utime,
                'dataid': g(r'dataid="([^"]+)"'),
                'dsrcid': g(r'datasourceid="(\d+)"'),
                'duration': int(dur.group(1)) if dur else 0,
                'fullsize': int(full.group(1)) if full else 0,
                'srcname': g(r'<datasrcname>([^<]*)</datasrcname>'),
                'srctime': g(r'<datasrctime>([^<]*)</datasrctime>'),
                'fromusr': fromusr or '', 'realchat': realchat or '',
            })
    seen, uniq = set(), []
    for it in items:
        if it['dataid'] and it['dataid'] in seen:
            continue
        if it['dataid']:
            seen.add(it['dataid'])
        uniq.append(it)
    return uniq

def collect_local_voices(mdb_dir):
    svr_map = {}
    for mdb in glob.glob(os.path.join(mdb_dir, 'media_*.db')):
        try:
            con = sqlite3.connect(f'file:{mdb}?mode=ro', uri=True)
            cur = con.cursor()
            cur.execute('SELECT svr_id, length(voice_data) FROM VoiceInfo')
            for svr, ln in cur.fetchall():
                svr_map[svr] = mdb
            con.close()
        except Exception:
            pass
    def get_voice(svr):
        mdb = svr_map.get(svr)
        if not mdb:
            return None
        con = sqlite3.connect(f'file:{mdb}?mode=ro', uri=True)
        cur = con.cursor()
        cur.execute('SELECT voice_data FROM VoiceInfo WHERE svr_id=?', (svr,))
        blob = cur.fetchone()[0]
        con.close()
        return blob
    return svr_map, get_voice

def safe(name):
    name = re.sub(r'[\\/:*?"<>|\r\n]', '_', name)
    return name.strip() or 'unnamed'

def denoise_wav(src_wav, dst_wav, strength=1.0):
    """去除录音底噪（重点：50Hz 电源哼声及其谐波）。
    老录音（尤其早年手机）常带 200~250Hz 交流电哼声，用 FFT 梳状 notch 抑制。
    strength 0.5~2.0，越大去除越强（可能轻微损失低频人声）。"""
    import wave
    import numpy as np
    with wave.open(src_wav, "rb") as f:
        rate = f.getframerate()
        ch = f.getnchannels()
        data = f.readframes(f.getnframes())
    a = np.frombuffer(data, dtype="<h").astype(np.float64)
    if ch > 1:
        a = a[::ch]
    frame = int(rate * 0.02)
    hop = frame // 2
    n_frames = (len(a) - frame) // hop + 1
    win = np.hanning(frame)
    freqs = np.fft.rfftfreq(frame, 1 / rate)
    # 梳状 notch：抑制 50Hz 整数倍谐波（带宽随强度加大）
    bw = 3.0 + strength  # 3~5 Hz
    mask = np.ones_like(freqs)
    for k in range(2, 11):
        fc = 50 * k
        m = (freqs >= fc - bw) & (freqs <= fc + bw)
        mask[m] = 1.0 - min(0.95, 0.55 + strength * 0.2)
    frames = []
    for i in range(n_frames):
        s = a[i * hop:i * hop + frame]
        if len(s) < frame:
            s = np.pad(s, (0, frame - len(s)))
        frames.append(s * win)
    X = [np.fft.rfft(f) for f in frames]
    Y = [x * mask for x in X]
    out = np.zeros(len(a) + frame)
    acc = np.zeros(len(a) + frame)
    for i, y in enumerate(Y):
        seg = np.fft.irfft(y, frame) * win
        p = i * hop
        out[p:p + frame] += seg
        acc[p:p + frame] += win * win
    out = out[:len(a)] / np.maximum(acc[:len(a)], 1e-6)
    # 峰值归一化保护（避免削波）
    peak = np.max(np.abs(out))
    if peak > 30000:
        out = out * (30000 / peak)
    out = np.clip(np.round(out), -32768, 32767).astype("<i2")
    with wave.open(dst_wav, "wb") as f:
        f.setparams((1, 2, rate, 0, "NONE", "NONE"))
        f.writeframes(out.tobytes())

def export_local(dec_root):
    fdb = os.path.join(dec_root, 'favorite', 'favorite.db')
    if not os.path.exists(fdb):
        say("✗ 收藏库未解密", RED)
        return [], []
    uniq = parse_favorites(fdb)
    svr_map, get_voice = collect_local_voices(os.path.join(dec_root, 'message'))
    matched, missing = [], []
    for it in uniq:
        if it['dsrcid'] and int(it['dsrcid']) in svr_map:
            it['svr'] = int(it['dsrcid'])
            matched.append(it)
        else:
            missing.append(it)
    exported = 0
    for it in matched:
        blob = get_voice(it['svr'])
        if not blob:
            continue
        save_voice(blob, it)
        exported += 1
    say(f"✓ 本地已有语音导出完成：{exported} 条 -> {OUT_DIR}", GREEN)
    with open(MISSING_JSON, 'w', encoding='utf-8') as f:
        json.dump(missing, f, ensure_ascii=False, indent=1)
    say(f"  云端语音（需播放捕获）：{len(missing)} 条", YELLOW)
    return matched, missing


# ============ 步骤 4：云端语音内存捕获 ============
def get_main_pid():
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command",
            "Get-Process Weixin -EA SilentlyContinue | Where-Object {$_.WorkingSet64 -gt 20MB} | Sort-Object WorkingSet64 -Descending | Select-Object -First 1 -ExpandProperty Id"],
            capture_output=True, text=True)
        s = r.stdout.strip()
        return int(s) if s.isdigit() else None
    except Exception:
        return None

def dump_silk_blocks(pid, timeout=120):
    import frida
    for f in os.listdir(DUMP_DIR):
        os.remove(os.path.join(DUMP_DIR, f))
    session = frida.attach(pid)
    SCRIPT = r"""
    var hits = [];
    var ranges = Process.enumerateRanges('rw-');
    var cursor = 0;
    function scanNext(){
      if (cursor >= ranges.length) {
        hits.forEach(function(addr){
          try {
            var start = addr.sub(2);
            var n = 200*1024;
            var bytes = start.readByteArray(n);
            send({t:'dump', addr: addr.toString(), data: Array.from(new Uint8Array(bytes))});
          } catch(e){}
        });
        send({t:'alldone', total: hits.length});
        return;
      }
      var r = ranges[cursor++];
      try {
        Memory.scan(r.base, r.size, "23 21 53 49 4c 4b 5f 56 33", {
          onMatch: function(addr, size){ hits.push(addr); return 'stop'; },
          onComplete: function(){}
        });
      } catch(e){}
      setImmediate(scanNext);
    }
    scanNext();
    """
    script = session.create_script(SCRIPT)
    saved = []
    def on_msg(msg, data):
        if msg.get("type") != "send":
            return
        p = msg.get("payload", {})
        if p.get("t") == "dump":
            fn = os.path.join(DUMP_DIR, p.get("addr").replace(":", "_") + ".bin")
            with open(fn, "wb") as f:
                f.write(bytes(p.get("data")))
            saved.append(fn)
        elif p.get("t") == "alldone":
            say(f"  内存扫描完成，发现 {p.get('total')} 个语音缓存块", CYAN)
    script.on("message", on_msg)
    script.load()
    time.sleep(timeout)
    try:
        session.detach()
    except Exception:
        pass
    return saved

def get_duration_ms(silk_bytes):
    import pilk
    tmp = os.path.join(WORK_DIR, "_t.silk")
    with open(tmp, "wb") as f:
        f.write(silk_bytes)
    try:
        return pilk.get_duration(tmp)
    except Exception:
        return None

def build_curve(raw, start, maxL=160000, step=500):
    """对一个 SILK 头位置，粗扫时长-长度曲线，返回 [(L, dur_ms)]"""
    curve = []
    maxL = min(maxL, len(raw) - start)
    if maxL < 2000:
        return curve
    for L in range(step, maxL + 1, step):
        d = get_duration_ms(raw[start:start + L])
        if d is None:
            continue
        curve.append((L, d))
    return curve

def find_voice(raw, target_ms):
    """在块 raw 中查找时长为 target_ms 的语音段，返回 (start, length, dur) 或 None。
    精确匹配策略：SILK 时长按 20ms 帧离散，各语音码率不同，
    目标时长的精确值只落在真实语音边界上，可避免连续缓存流误报。"""
    heads = []
    idx = 0
    while True:
        i = raw.find(b"#!SILK_V3", idx)
        if i < 0:
            break
        heads.append(i)
        idx = i + 1
    for h in heads:
        start = h - 1 if (h >= 1 and raw[h - 1] == 0x02) else h
        curve = build_curve(raw, start)
        if not curve:
            continue
        if target_ms > curve[-1][1] + 400:
            continue
        # 找第一个 dur 达到 target-15 的位置
        pos = -1
        for i, (L, d) in enumerate(curve):
            if d >= target_ms - 15:
                pos = i
                break
        if pos < 0:
            continue
        Lc = curve[pos][0]
        # 精扫：找第一个 d 落在 [target-15, target+30] 的最小 L（真实边界）
        lo2, hi2 = max(500, Lc - 600), min(len(raw) - start, Lc + 800)
        best = None
        for L in range(lo2, hi2 + 1, 10):
            d = get_duration_ms(raw[start:start + L])
            if d is None:
                continue
            if target_ms - 15 <= d <= target_ms + 30:
                best = L
                break
        if best:
            return start, best, get_duration_ms(raw[start:start + best])
    return None

def capture_cloud(missing):
    if not missing:
        say("没有需要捕获的云端语音 :)", GREEN)
        return
    say("\n" + "=" * 56, CYAN)
    say("【云端语音捕获】", CYAN)
    say(f"还有 {len(missing)} 条语音只在云端，微信播放时才会下载。", YELLOW)
    say("原理：播放时语音会进入内存，工具扫描内存并自动保存。", DIM)
    say("操作：在微信收藏里点开未导出的语音播放（可连续播多条），播完按 Enter 让工具捕获。", DIM)
    say("=" * 56, CYAN)
    pending = list(missing)
    while True:
        say(f"\n待捕获 {len(pending)} 条（示例）:", YELLOW)
        for it in pending[:15]:
            d = it['duration']
            t = f"{int(d/1000)}.{int(d%1000/100)}秒" if d else "?"
            say(f"  fav{it['fav']}  {t}  {it['srcname'] or it['fromusr'] or ''}", DIM)
        say("> 请先在微信里播放上面这些语音（一条或多条），播完按 Enter 键开始捕获…", CYAN)
        try:
            input()
        except EOFError:
            break
        pid = get_main_pid()
        if not pid:
            say("✗ 未检测到微信进程，请确认微信已打开登录", RED)
            continue
        say("正在扫描微信内存（约 30 秒），请稍候…", CYAN)
        blocks = dump_silk_blocks(pid, timeout=30)
        say(f"扫描到 {len(blocks)} 个缓存块，正在解析语音（可能需要 1-2 分钟）…", CYAN)
        newly = 0
        for it in list(pending):
            if not it.get('duration'):
                continue
            done = False
            for fn in blocks:
                try:
                    with open(fn, "rb") as f:
                        raw = f.read()
                except Exception:
                    continue
                m = find_voice(raw, it['duration'])
                if m:
                    start, L, d = m
                    silk = raw[start:start + L]
                    paths = save_voice(silk, it)
                    say(f"  ✓ 已保存 fav{it['fav']}（{d}ms）-> {', '.join(os.path.basename(p) for p in paths)}", GREEN)
                    pending.remove(it)
                    newly += 1
                    done = True
                    break
            if done:
                continue
        say(f"本轮捕获 {newly} 条，剩余 {len(pending)} 条", GREEN if newly else YELLOW)
        if not pending:
            say("全部捕获完成！", GREEN)
            break
        say("继续播放剩余语音？输入 q 退出，回车继续：", CYAN)
        try:
            r = input().strip().lower()
        except EOFError:
            break
        if r == "q":
            break
    with open(MISSING_JSON, "w", encoding="utf-8") as f:
        json.dump(pending, f, ensure_ascii=False, indent=1)

# ============ 设置向导 ============
def choose_output():
    global OUT_DIR, EXPORT_FMT, DENOISE
    print()
    say("请选择导出格式：", CYAN)
    say("  1) 仅 .silk（微信原始格式，文件小，专业）", DIM)
    say("  2) 仅 .wav（通用格式，任何播放器可开）", DIM)
    say("  3) .silk + .wav 都要（推荐）", DIM)
    ch = ask("  输入 1/2/3 [默认 3]：", "3")
    if ch == "1":
        EXPORT_FMT = ["silk"]
    elif ch == "2":
        EXPORT_FMT = ["wav"]
    else:
        EXPORT_FMT = ["silk", "wav"]
    say("是否对 .wav 做降噪（老录音常带电流声/底噪）：", CYAN)
    say("  0) 不处理，保留原始声音（推荐，最保真）", DIM)
    say("  1) 轻度降噪（去轻微底噪）", DIM)
    say("  2) 较强降噪（底噪明显时用，会轻微影响音色）", DIM)
    dc = ask("  输入 0/1/2 [默认 0]：", "0")
    DENOISE = 0 if dc == "0" else (1 if dc == "1" else 2)
    default_out = os.path.join(HERE, "output")
    say("请选择导出位置（直接回车用默认）：", CYAN)
    say(f"  [默认: {default_out}]", DIM)
    p = ask("  导出到：", default_out)
    p = p.strip().strip('"').strip("'")
    if not p:
        p = default_out
    os.makedirs(p, exist_ok=True)
    OUT_DIR = p
    say(f"✓ 导出格式：{' + '.join('.' + x for x in EXPORT_FMT)}    降噪：{DENOISE}    导出位置：{OUT_DIR}", GREEN)

# ============ 主流程 ============
def main():
    print()
    say("=" * 56, CYAN)
    say("  微信 4.0 收藏语音导出工具", CYAN)
    say("=" * 56, CYAN)
    root, acc = find_data_root()
    if not root:
        say("✗ 未找到微信数据目录。请确认微信已安装并登录。", RED)
        input("按回车退出…")
        return
    say(f"微信数据目录：{os.path.join(root, acc)}", DIM)
    choose_output()
    raw = load_or_extract_key(root, acc)
    if not raw:
        say("✗ 未能获取数据库密钥，流程中止", RED)
        input("按回车退出…")
        return
    dec_root = decrypt_needed(raw, root, acc)
    matched, missing = export_local(dec_root)
    capture_cloud(missing)
    say("\n" + "=" * 56, GREEN)
    say("全部完成！导出目录：", GREEN)
    say(OUT_DIR, GREEN)
    say("=" * 56, GREEN)
    input("按回车退出…")

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n已中断")

