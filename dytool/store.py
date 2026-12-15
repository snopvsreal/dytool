"""Dữ liệu cho chế độ nhiều tài khoản / nhiều Page (SQLite: data/app.db).

accounts  : tài khoản Facebook hoặc TikTok (cột platform), mỗi tài khoản có thư mục phiên riêng data/accounts/<id>/
pages     : kênh đăng thuộc 1 tài khoản — Fanpage Facebook, hoặc chính kênh TikTok (platform='tiktok', 1 kênh/tài khoản);
            settings JSON = mẫu edit/giọng/caption/giới hạn đăng riêng của kênh
crossposts: video của Page Facebook được đăng kèm lên kênh TikTok (cài đặt tiktok_mirror của Page)
sources   : nguồn video Douyin của 1 Page (kênh hoặc từ khóa)
videos    : video theo từng Page: new -> downloaded -> review -> approved | scheduled -> uploaded
            (hoặc rejected / failed / skipped)
logs      : nhật ký hiển thị trên giao diện
"""

import json
import sqlite3
import threading
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    fb_user TEXT,
    status TEXT DEFAULT 'chua_dang_nhap',
    created_at INTEGER
);
CREATE TABLE IF NOT EXISTS pages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    profile_id TEXT,
    asset_id TEXT,
    enabled INTEGER DEFAULT 0,
    settings TEXT DEFAULT '{}',
    UNIQUE(account_id, asset_id)
);
CREATE TABLE IF NOT EXISTS sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    page_id INTEGER NOT NULL REFERENCES pages(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,              -- channel | keyword
    value TEXT NOT NULL,
    params TEXT DEFAULT '{}',
    enabled INTEGER DEFAULT 1
);
CREATE TABLE IF NOT EXISTS videos (
    id TEXT NOT NULL,
    page_id INTEGER NOT NULL REFERENCES pages(id) ON DELETE CASCADE,
    source TEXT,
    desc TEXT,
    create_ts INTEGER,
    likes INTEGER,
    duration REAL,
    url TEXT,
    meta TEXT,
    caption TEXT,
    status TEXT DEFAULT 'new',
    error TEXT,
    fb_url TEXT,
    found_at INTEGER,
    updated_at INTEGER,
    uploaded_at INTEGER,
    PRIMARY KEY (id, page_id)
);
CREATE TABLE IF NOT EXISTS crossposts (
    video_id TEXT NOT NULL,
    src_page_id INTEGER NOT NULL,    -- Page Facebook đã đăng video
    dst_page_id INTEGER NOT NULL REFERENCES pages(id) ON DELETE CASCADE,   -- kênh TikTok đăng kèm
    status TEXT DEFAULT 'pending',   -- pending -> scheduled | uploaded | failed
    scheduled_at INTEGER,            -- giờ đăng (giống lịch Facebook); NULL = đăng ngay
    error TEXT,
    created_at INTEGER,
    updated_at INTEGER,
    PRIMARY KEY (video_id, src_page_id, dst_page_id)
);
-- 0.5.10 ghi dấu video đã xoá để quét lại không thêm lại; người dùng (2026-11-30) muốn chỉ chặn trùng theo id đang có
-- trong danh sách kênh -> bỏ bảng đó
DROP TABLE IF EXISTS deleted_videos;
CREATE TABLE IF NOT EXISTS logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts INTEGER,
    level TEXT,
    page_id INTEGER,
    msg TEXT
);
"""

# Cài đặt mặc định của 1 Page (ghi đè lên config.yaml)
DEFAULT_PAGE_SETTINGS = {
    "auto_publish": False,          # False = video phải được duyệt trên giao diện mới đăng
    "auto_schedule": False,         # video đã duyệt -> tự lên lịch trên Facebook vào khung giờ trống tiếp theo
    "schedule_slots": "07:00, 11:30, 19:30, 21:00",   # khung giờ đăng mỗi ngày (giờ Việt Nam)
    "share_groups": "",             # tên nhóm (tối đa 3, cách nhau bằng dấu phẩy) mà Page đã tham gia
    "group_text": "",               # lời đăng riêng cho bài trong nhóm (trống = dùng caption)
    "tiktok_mirror": 0,             # Page Facebook: id kênh TikTok đăng kèm mỗi video (0 = không đăng kèm)
    "caption_template": "{desc_vi}\n\n#reels #xuhuong",
    "max_posts_per_day": 6,
    "min_gap_minutes": 90,
    "poll_minutes": 20,
    "min_likes": 1000,
    "min_duration": 5,
    "max_duration": 180,
    "skip_ai": True,                # bỏ qua video làm bằng AI khi quét (douyin.ai_reason) — người dùng 2026-11-30
    "max_age_days": 0,              # chỉ lấy video đăng trên Douyin trong N ngày gần đây (0 = mọi thời gian)
    "skip_reup": True,              # bỏ video trùng nội dung (ảnh bìa gần giống + cùng độ dài) với video đã có của kênh
    "block_authors": "",            # tác giả Douyin bị chặn: mỗi dòng 1 tên hiển thị / uid / sec_uid
    "block_words": "",              # từ bị chặn trong mô tả: mỗi dòng 1 từ (không phân biệt hoa thường)
    "caption_ai": False,            # AI viết caption + hashtag lúc edit (thay {desc_vi} trong mẫu caption) — ai_caption.py
    "tt_cover": True,               # tự làm ảnh cover lúc edit (cover.py) + đặt khi đăng Facebook / TikTok / đăng kèm
    "tt_cover_style": "frame",      # frame = chữ trên khung | band = chữ trên dải màu | plain = chỉ khung hình
    "fb_cover": False,              # đặt cover cả khi đăng Facebook (thử nghiệm: chưa chạy trên Facebook thật)
    "cover_fail": "post",           # đăng mà không đặt được cover: post = vẫn đăng không cover + cảnh báo | stop = dừng
    "auto_intro": False,            # intro "hook" tự động: khoảnh khắc khung cover + tiêu đề cover (autoio.py)
    "auto_intro_dur": 1.6,          # giây (kiểu cover; kiểu hook tự theo câu thoại 2–4,5 s)
    "auto_intro_style": "hook",     # hook = mở đầu bằng đoạn cao trào của bản edit (AI chọn) | cover = khung cover phóng to
    "auto_outro": False,            # outro tự động: ảnh kênh + tên kênh + câu kêu gọi, giọng kênh đọc
    "auto_outro_dur": 3.0,          # giây (tự dài thêm cho đủ câu đọc)
    "outro_cta": "Theo dõi {kenh} để xem thêm nhé",
    "outro_voice": True,
    "hflip": True,
    "tint_color": "#0066FF",
    "tint_opacity": 0.12,
    "rotate_deg": 0,
    "subs_enabled": True,
    "dub_enabled": True,
    "text_source": "auto",          # auto | ocr (phụ đề trên video) | asr (giọng nói)
    "dub_text_only": False,         # lồng tiếng cả video chỉ có chữ, không có lời
    "dub_keep_sfx": True,
    "dub_orig": "under",            # giọng gốc nhân vật: under = giữ nhỏ phía sau giọng Việt (lồng tiếng đè) | replace = bỏ hẳn
    "dub_orig_db": -16,             # under: giọng gốc nhỏ đi bấy nhiêu dB lúc giọng Việt đọc (dub.ORIG_UNDER_DB)
    "dub_pace": "normal",           # tốc độ đọc lồng tiếng: slow | normal | fast (dub.PACES)
    "dub_duck_bg": True,            # nhạc nền to hơn giọng thì hạ + nhỏ xuống lúc giọng Việt đang đọc
    "dub_recheck": True,            # máy nghe lại từng câu đọc, câu đọc lỗi (sai / nuốt / cụt chữ) thì tự đọc lại 1 lần
    "translate_review": True,       # dịch 3 bước: AI đọc cả video (nhân vật, xưng hô) -> dịch -> AI soát lại từng câu
    "voice_polish": True,           # giọng đọc: cân đều độ to từng câu + lọc ồn thấp, sáng giọng, nén nhẹ khi trộn
    "dub_tone": "natural",          # giọng văn bản dịch: natural | funny | story | formal | review (subtitles.TONES)
    "glossary": "",                 # bảng thuật ngữ: mỗi dòng "中文 = tiếng Việt" — dịch thống nhất tên riêng, từ chuyên môn
    "sub_karaoke": False,           # phụ đề tô vàng từng từ đúng lúc giọng đọc tới (chỉ video lồng tiếng)
    "sub_avoid_faces": True,        # phụ đề đè mặt người thì dời câu đó lên / xuống (subtitles.face_safe_y)
    "sub_highlight": True,          # phụ đề tô vàng 1 cụm đáng nhấn mỗi câu (AI chọn)
    "hide_style": "ai",             # che chữ Trung: ai = xoá bằng AI (STTN, cần GPU NVIDIA; không có thì như erase) |
                                    # erase = xoá đúng ô chữ lúc câu hiện (delogo) | blur = dải mờ cả bề ngang (cũ)
    "text_translate": True,         # (ai) chữ trên hình có ý nghĩa -> vẽ lại bằng tiếng Việt; quảng cáo / tên kênh -> bỏ
    "hide_text": True,              # làm mờ chữ Trung ngoài dải phụ đề (tiêu đề, chú thích in trên video)
    "video_enhance": True,          # video gốc độ phân giải thấp: khử nhiễu + làm nét nhẹ
    "upscale_ai": True,             # ...bằng AI: phóng to Real-ESRGAN (upscale.py, GPU; ~0,7 s / khung trên GTX 1050 Ti)
    "audio_norm": True,             # cân âm lượng mọi video về cùng mức (-14 LUFS, chuẩn Reels / TikTok)
    "gender": "auto",
    "voice_male": "male, young adult, moderate pitch",
    "voice_female": "female, young adult, high pitch",
    "voice_seed": 7,
    "voice_male_profile": "",       # tên giọng có sẵn trong thư viện VoiceStudio ("" = thiết kế theo mô tả + seed)
    "voice_female_profile": "",
    "dub_speakers": True,           # mỗi nhân vật 1 giọng: nhận ra từng người nói (speakers.py), nhân vật thứ 2, 3 mỗi giới
                                    # đọc bằng giọng phụ bên dưới
    "voice_male2_profile": "",      # giọng nhân vật nam thứ 2 / 3, nữ thứ 2 / 3 ("" = tự thiết kế, dub.VOICE_VARIANTS)
    "voice_male3_profile": "",
    "voice_female2_profile": "",
    "voice_female3_profile": "",
    "edit_tpl": "",                 # mẫu dựng trong dytool Edit (edit_tpl.py), tự áp sau khi edit xong; có thì thay cho `tpl` cũ
    "tpl": {},                      # Mẫu edit kiểu CapCut (vtemplate) — sửa ở cửa sổ Mẫu edit, áp sau bước edit chính
}

# Cài đặt chỉnh riêng được cho từng video (hộp xem › Cài đặt riêng). Nhóm = cách áp dụng khi đổi lúc video đã edit:
# full = edit lại cả video · io = dựng lại intro / outro (nhanh) · cover = làm lại ảnh cover · caption = viết lại caption
VIDEO_KEY_GROUPS = {
    "full": ("subs_enabled", "dub_enabled", "dub_text_only", "dub_keep_sfx", "dub_orig", "dub_orig_db", "dub_duck_bg", "dub_pace", "text_source",
             "gender", "voice_male_profile", "voice_female_profile", "dub_speakers", "hflip"),
    "io": ("auto_intro", "auto_intro_style", "auto_intro_dur", "auto_outro", "auto_outro_dur", "outro_cta", "outro_voice"),
    "cover": ("tt_cover", "tt_cover_style"),
    "caption": ("caption_template", "caption_ai"),
}
VIDEO_KEYS = {k: g for g, ks in VIDEO_KEY_GROUPS.items() for k in ks}


# Giờ Việt Nam cố định UTC+7 (không có giờ mùa hè). Mọi lịch đăng tính theo giờ này, KHÔNG theo múi giờ của máy:
# máy đặt múi giờ khác thì lịch gửi lên Facebook / TikTok vẫn đúng giờ VN (Page / TikTok đều hiểu là giờ VN).
import datetime as _dt
VN_TZ = _dt.timezone(_dt.timedelta(hours=7))


def vn_time(ts: float) -> _dt.datetime:
    """unix ts -> datetime giờ VN (naive, để gõ vào Facebook / TikTok và hiển thị)."""
    return _dt.datetime.fromtimestamp(ts, VN_TZ).replace(tzinfo=None)


def vn_ts(d: _dt.datetime) -> int:
    """datetime giờ VN (naive) -> unix ts."""
    return int(d.replace(tzinfo=VN_TZ).timestamp())


def vn_fmt(ts, fmt: str = "%H:%M %d/%m") -> str:
    if not ts:
        return ""
    t = vn_time(ts)
    # ngày dạng "%d/%m" ở năm khác năm nay (lịch xa, bài cũ) -> thêm năm, không thì "01/12" đọc như ngày đã qua
    if fmt.endswith("%d/%m") and t.year != vn_time(time.time()).year:
        fmt += "/%Y"
    return t.strftime(fmt)


def parse_number(v, default):
    """Giá trị ô số -> int/float theo kiểu mặc định; ô mặc định là số nguyên vẫn nhận số lẻ (vd Nghiêng 1.5 độ).
    Rỗng / không phải số -> ValueError."""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        f = float(v)
    else:
        f = float(str(v).strip().replace(",", "."))      # rỗng -> ValueError
    if f != f or f in (float("inf"), float("-inf")):
        raise ValueError(v)
    return int(f) if isinstance(default, int) and f.is_integer() else f


def fold(s) -> str:
    """Chữ thường, bỏ dấu (đ -> d). Dùng để tìm kiếm không cần gõ dấu."""
    import unicodedata
    if not s:
        return ""
    s = unicodedata.normalize("NFD", str(s).lower().replace("đ", "d"))
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def search_cond(q: str, alias: str = "v") -> tuple[str, list]:
    """Điều kiện tìm video theo mã / mô tả / caption / bản dịch. Gõ không dấu -> khớp cả chữ có dấu."""
    q = q.strip()
    like = f"%{q}%"
    if q.isascii():
        fl = f"%{fold(q)}%"
        return (f"({alias}.id LIKE ? OR {alias}.desc LIKE ? OR fold({alias}.caption) LIKE ? "
                f"OR fold({alias}.desc_vi) LIKE ?)", [like, like, fl, fl])
    return (f"({alias}.id LIKE ? OR {alias}.desc LIKE ? OR {alias}.caption LIKE ? OR {alias}.desc_vi LIKE ?)",
            [like] * 4)


class Store:
    def __init__(self, path: Path):
        self.path = path
        self.lock = threading.RLock()
        self._rev_bump = 0
        self._log_rows = 0          # số dòng nhật ký đã ghi — rev() trừ đi (xem rev)
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys=ON")
        # fold(x): chữ thường + bỏ dấu tiếng Việt — tìm "meo" ra "mèo" (soát 2026-12-05)
        self.conn.create_function("fold", 1, fold, deterministic=True)
        self.migrate()

    def migrate(self) -> None:
        """Tạo bảng + nâng cấp CSDL cũ. Gọi lúc mở và sau khi khôi phục bản sao lưu (backup.restore — bản cũ thiếu cột)."""
        self.conn.executescript(SCHEMA)
        # nâng cấp CSDL cũ: thêm cột còn thiếu
        for table, col, decl in (("videos", "scheduled_at", "INTEGER"),
                                 ("videos", "desc_vi", "TEXT"),     # mô tả Douyin đã dịch (desc_vi.py), trước khi tải / edit
                                 ("videos", "ai", "TEXT"),          # lý do nhận là video AI (douyin.ai_reason); "" = không, NULL = chưa xét
                                 ("videos", "phash", "TEXT"),       # dHash 64 bit ảnh bìa (hex) — chặn video reup (worker._reup_of)
                                 ("videos", "stats", "TEXT"),       # số liệu bài đã đăng {"views","likes","comments","at"} (poststats.py)
                                 ("videos", "overrides", "TEXT"),   # cài đặt riêng video (ghi đè cài đặt kênh, VIDEO_KEYS)
                                 ("videos", "score", "REAL"),       # điểm 0–100 lúc quét (vscore.py) — tải / edit điểm cao trước
                                 ("videos", "qc", "TEXT"),          # tự kiểm tra bản edit cuối (qc.py) — JSON
                                 ("videos", "hand", "INTEGER"),     # lúc người dùng mở video CHƯA edit trong dytool Edit để tự dựng -> worker bỏ qua
                                 ("accounts", "platform", "TEXT DEFAULT 'facebook'"),   # facebook | tiktok
                                 ("pages", "platform", "TEXT DEFAULT 'facebook'")):
            if col not in {r["name"] for r in self.conn.execute(f"PRAGMA table_info({table})")}:
                self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
        self._upgrade_sources()
        self._mark_ai()
        self._fill_scores()
        # index (review 2026-12-02: trước chỉ có khoá chính): worker / trang lọc theo trạng thái, kênh, giờ cập nhật
        # mỗi vài giây; nhật ký đọc theo kênh. Tạo sau khi thêm cột (CSDL cũ). IF NOT EXISTS = chạy lại không sao
        self.conn.executescript("""
            CREATE INDEX IF NOT EXISTS ix_videos_status ON videos(status, updated_at);
            CREATE INDEX IF NOT EXISTS ix_videos_status_likes ON videos(status, likes, page_id);
            CREATE INDEX IF NOT EXISTS ix_videos_status_score ON videos(status, score, page_id);
            CREATE INDEX IF NOT EXISTS ix_videos_page_upl ON videos(page_id, uploaded_at);
            CREATE INDEX IF NOT EXISTS ix_videos_uploaded ON videos(uploaded_at);
            CREATE INDEX IF NOT EXISTS ix_videos_updated ON videos(updated_at);
            CREATE INDEX IF NOT EXISTS ix_videos_ai ON videos(page_id, status) WHERE ai > '';
            CREATE INDEX IF NOT EXISTS ix_videos_page_status ON videos(page_id, status);
            CREATE INDEX IF NOT EXISTS ix_videos_sched ON videos(scheduled_at) WHERE scheduled_at IS NOT NULL;
            CREATE INDEX IF NOT EXISTS ix_logs_page ON logs(page_id, id);
            CREATE INDEX IF NOT EXISTS ix_crossposts_status ON crossposts(status);
        """)
        self.conn.commit()

    def _fill_scores(self) -> None:
        """Video quét trước khi có điểm (cột score NULL): tính 1 lần từ like + ngày đăng (+ số liệu nếu có)."""
        rows = self.conn.execute("SELECT id, page_id, likes, create_ts, meta FROM videos WHERE score IS NULL").fetchall()
        if not rows:
            return
        from .vscore import score
        for r in rows:
            try:
                meta = json.loads(r["meta"] or "{}")
            except ValueError:
                meta = {}
            self.conn.execute("UPDATE videos SET score=? WHERE id=? AND page_id=?",
                              (score(r["likes"], r["create_ts"], meta if isinstance(meta, dict) else {}),
                               r["id"], r["page_id"]))

    def _mark_ai(self) -> None:
        """Video quét trước khi có dấu AI (cột ai NULL): xét lại theo mô tả (dữ liệu gốc Douyin không lưu nên chỉ xét
        được mô tả / hashtag). Video AI chưa tải / chưa edit (new, downloaded) của kênh bật "Bỏ qua video AI" -> bị lọc
        như lúc quét. Chỉ chạy khi còn dòng NULL (mỗi video 1 lần)."""
        rows = self.conn.execute("SELECT id, page_id, desc, status FROM videos WHERE ai IS NULL").fetchall()
        if not rows:
            return
        from .douyin import ai_reason
        skip = {}
        for p in self.conn.execute("SELECT * FROM pages").fetchall():
            skip[p["id"]] = bool(self.page_settings(p).get("skip_ai", True))
        for r in rows:
            why = ai_reason({"desc": r["desc"] or ""})
            self.conn.execute("UPDATE videos SET ai=? WHERE id=? AND page_id=?", (why, r["id"], r["page_id"]))
            if why and r["status"] in ("new", "downloaded") and skip.get(r["page_id"], True):
                self.conn.execute("UPDATE videos SET status='skipped', error=?, updated_at=? WHERE id=? AND page_id=?",
                                  (f"bị lọc: video AI ({why})", int(time.time()), r["id"], r["page_id"]))

    def _upgrade_sources(self) -> None:
        """Nguồn từ khoá tạo ở bản cũ: max_results 5 (mỗi lần chỉ lấy 5 video) -> 50 như mặc định hiện nay; bỏ
        publish_time / max_age_days (đã bỏ qua từ khi quét mọi thời gian). Chạy mỗi lần mở app, chỉ đổi nguồn cần đổi."""
        for r in self.conn.execute("SELECT id, params FROM sources WHERE kind='keyword'").fetchall():
            try:
                prm = json.loads(r["params"] or "{}")
            except ValueError:
                continue
            if "publish_time" not in prm and "max_age_days" not in prm:
                continue        # nguồn kiểu mới: số video mỗi lần là người dùng tự chọn -> giữ
            new = dict(prm)
            new.pop("publish_time", None)
            new.pop("max_age_days", None)
            if int(new.get("max_results") or 50) < 50:
                new["max_results"] = 50
            if new != prm:
                self.conn.execute("UPDATE sources SET params=? WHERE id=?", (json.dumps(new, ensure_ascii=False), r["id"]))

    def q(self, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
        with self.lock:
            try:
                return self.conn.execute(sql, args).fetchall()
            except OverflowError:       # id trên URL quá lớn cho SQLite (/pages/999…9) = không có dòng nào
                return []

    def one(self, sql: str, args: tuple = ()):
        rows = self.q(sql, args)
        return rows[0] if rows else None

    def x(self, sql: str, args: tuple = ()) -> int:
        with self.lock:
            cur = self.conn.execute(sql, args)
            self.conn.commit()
            return cur.lastrowid

    # ---- accounts / pages ----
    def account_dir(self, data: Path, account_id: int) -> Path:
        d = data / "accounts" / str(account_id)
        d.mkdir(parents=True, exist_ok=True)
        return d

    def page_settings(self, page) -> dict:
        try:
            own = json.loads(page["settings"] or "{}")
        except ValueError:          # JSON hỏng: dùng mặc định, không làm sập trang / worker
            own = {}
        s = {**DEFAULT_PAGE_SETTINGS, **(own if isinstance(own, dict) else {})}
        for k, default in DEFAULT_PAGE_SETTINGS.items():
            # ô số lỡ lưu rỗng / sai (bản cũ) -> dùng mặc định, không làm sập trang Duyệt / worker
            if isinstance(default, (int, float)) and not isinstance(default, bool):
                try:
                    s[k] = parse_number(s[k], default)
                except ValueError:
                    s[k] = default
        return s

    def video_overrides(self, video) -> dict:
        """Cài đặt riêng của 1 video (chỉ khoá trong VIDEO_KEYS, đúng kiểu với mặc định)."""
        try:
            raw = json.loads((video["overrides"] if "overrides" in video.keys() else None) or "{}")
        except (ValueError, TypeError):
            return {}
        out = {}
        for k, v in raw.items() if isinstance(raw, dict) else ():
            if k not in VIDEO_KEYS:
                continue
            d = DEFAULT_PAGE_SETTINGS[k]
            if isinstance(d, bool):
                out[k] = bool(v)
            elif isinstance(d, (int, float)):
                try:
                    out[k] = parse_number(v, d)
                except ValueError:
                    continue
            else:
                out[k] = str(v)
        return out

    def video_settings(self, page, video) -> dict:
        """Cài đặt dùng cho 1 video = cài đặt kênh + cài đặt riêng của video (nút Cài đặt riêng ở hộp xem)."""
        s = self.page_settings(page)
        if video is not None:
            s.update(self.video_overrides(video))
        return s

    def save_page_settings(self, page_id: int, settings: dict) -> None:
        self.x("UPDATE pages SET settings=? WHERE id=?", (json.dumps(settings, ensure_ascii=False), page_id))

    def upsert_page(self, account_id: int, name: str, profile_id: str, asset_id: str,
                    platform: str = "facebook") -> None:
        row = self.one("SELECT id FROM pages WHERE account_id=? AND asset_id=?", (account_id, asset_id))
        if row:
            self.x("UPDATE pages SET name=?, profile_id=? WHERE id=?", (name, profile_id, row["id"]))
        else:
            self.x("INSERT INTO pages(account_id, name, profile_id, asset_id, platform) VALUES (?,?,?,?,?)",
                   (account_id, name, profile_id, asset_id, platform))

    def tiktok_channels(self) -> list[sqlite3.Row]:
        """Các kênh TikTok (mỗi tài khoản TikTok đã đăng nhập có 1 kênh) — để chọn 'đăng kèm' cho Page Facebook."""
        return self.q("SELECT p.*, a.name acc_name FROM pages p JOIN accounts a ON a.id=p.account_id "
                      "WHERE p.platform='tiktok' ORDER BY p.id")

    # ---- đăng kèm TikTok ----
    def add_crosspost(self, video_id: str, src_page_id: int, dst_page_id: int, scheduled_at: int | None) -> None:
        now = int(time.time())
        self.x("INSERT OR IGNORE INTO crossposts(video_id, src_page_id, dst_page_id, scheduled_at, created_at, "
               "updated_at) VALUES (?,?,?,?,?,?)", (video_id, src_page_id, dst_page_id, scheduled_at, now, now))

    def set_crosspost(self, video_id: str, src_page_id: int, dst_page_id: int, **fields) -> None:
        fields["updated_at"] = int(time.time())
        cols = ", ".join(f"{k}=?" for k in fields)
        self.x(f"UPDATE crossposts SET {cols} WHERE video_id=? AND src_page_id=? AND dst_page_id=?",
               (*fields.values(), video_id, src_page_id, dst_page_id))

    HELD_NOTE = ("Dữ liệu vừa được khôi phục từ bản sao lưu — KIỂM TRA trên {where} xem bài đã lên chưa rồi mới duyệt "
                 "lại (tool không tự đăng bài từ bản sao lưu để tránh đăng trùng)")

    def hold_uploads(self) -> int:
        """Sau khi khôi phục bản sao lưu (hoặc chép CSDL sang app beta): video đang chờ đăng trong bản sao lưu có thể
        ĐÃ đăng sau lúc sao lưu -> về Chờ duyệt kèm lời nhắc; đăng kèm chưa xong -> Lỗi kèm lời nhắc. Trả số video."""
        n = 0
        with self.lock:
            for v in self.conn.execute(
                    "SELECT v.id, v.page_id, p.platform FROM videos v JOIN pages p ON p.id=v.page_id WHERE v.status IN "
                    "('approved','publish_now','schedule_pending','uploading')").fetchall():
                where = "TikTok" if v["platform"] == "tiktok" else "Facebook"
                self.conn.execute("UPDATE videos SET status='review', scheduled_at=NULL, error=?, updated_at=? "
                                  "WHERE id=? AND page_id=?",
                                  (self.HELD_NOTE.format(where=where), int(time.time()), v["id"], v["page_id"]))
                n += 1
            self.conn.execute("UPDATE crossposts SET status='failed', error=?, updated_at=? WHERE status IN "
                              "('pending','uploading')", (self.HELD_NOTE.format(where="TikTok"), int(time.time())))
            self.conn.commit()
        return n

    def claim_crosspost(self, video_id: str, src_page_id: int, dst_page_id: int, scheduled_at) -> bool:
        """Nhận lượt đăng kèm để đăng: pending -> uploading, chỉ khi còn pending với đúng giờ đã đọc (nguyên tử)."""
        with self.lock:
            cur = self.conn.execute(
                "UPDATE crossposts SET status='uploading', updated_at=? WHERE video_id=? AND src_page_id=? AND "
                "dst_page_id=? AND status='pending' AND scheduled_at IS ?",
                (int(time.time()), video_id, src_page_id, dst_page_id, scheduled_at))
            self.conn.commit()
            return cur.rowcount > 0

    # ---- videos ----
    def add_video(self, page_id: int, v: dict, source: str) -> bool:
        # chống trùng theo id video Douyin trong danh sách của kênh: có rồi thì thôi, chưa có (kể cả video đã xoá
        # khỏi danh sách) thì lấy. Kênh khác có cùng id vẫn lấy được (mỗi kênh 1 danh sách riêng)
        if self.one("SELECT 1 FROM videos WHERE id=? AND page_id=?", (v["id"], page_id)):
            return False
        now = int(time.time())
        from .vscore import score
        self.x("INSERT INTO videos(id, page_id, source, desc, create_ts, likes, duration, url, meta, found_at, updated_at, ai,"
               " score) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
               (v["id"], page_id, source, v.get("desc", ""), v.get("create_ts"), v.get("likes"), v.get("duration"),
                v.get("url"), json.dumps(v.get("meta", {}), ensure_ascii=False), now, now, v.get("ai") or "",
                score(v.get("likes"), v.get("create_ts"), v.get("meta"))))
        return True

    def add_made(self, page_id: int, v: dict) -> None:
        """Video gửi từ Create (made/send.py): ghi THẲNG Chờ duyệt (không qua "new" — luồng tự động sẽ tưởng là video cần tải)."""
        now = int(time.time())
        self.x("INSERT INTO videos(id, page_id, source, desc, desc_vi, caption, duration, meta, status, found_at, updated_at, ai)"
               " VALUES (?,?,?,?,?,?,?,?,'review',?,?,'')",
               (v["id"], page_id, "made", v.get("desc", ""), v.get("desc_vi", ""), v.get("caption", ""), v.get("duration"),
                json.dumps(v.get("meta", {}), ensure_ascii=False), now, now))

    def set_video(self, vid: str, page_id: int, **fields) -> None:
        fields["updated_at"] = int(time.time())
        cols = ", ".join(f"{k}=?" for k in fields)
        self.x(f"UPDATE videos SET {cols} WHERE id=? AND page_id=?", (*fields.values(), vid, page_id))

    def set_video_if(self, vid: str, page_id: int, expect: tuple[str, ...], **fields) -> bool:
        """Chỉ đổi khi video còn ở 1 trong các trạng thái `expect` (nguyên tử). False = trạng thái đã bị đổi
        (người dùng vừa bấm Bỏ / Huỷ lịch, hoặc worker vừa đăng) -> bỏ thao tác, không ghi đè."""
        fields["updated_at"] = int(time.time())
        cols = ", ".join(f"{k}=?" for k in fields)
        marks = ",".join("?" * len(expect))
        with self.lock:
            cur = self.conn.execute(f"UPDATE videos SET {cols} WHERE id=? AND page_id=? AND status IN ({marks})",
                                    (*fields.values(), vid, page_id, *expect))
            self.conn.commit()
            return cur.rowcount > 0

    def delete_video_if(self, vid: str, page_id: int, expect: tuple[str, ...]) -> bool:
        """Xoá 1 video khỏi danh sách nếu còn ở 1 trong các trạng thái `expect` (nguyên tử, như set_video_if). Quét
        nguồn lần sau gặp lại id này thì thêm lại như video mới. False = video đã đổi trạng thái / không còn."""
        marks = ",".join("?" * len(expect))
        with self.lock:
            cur = self.conn.execute(f"DELETE FROM videos WHERE id=? AND page_id=? AND status IN ({marks})",
                                    (vid, page_id, *expect))
            if cur.rowcount:
                self.conn.execute("DELETE FROM crossposts WHERE video_id=? AND src_page_id=? AND status='pending'",
                                  (vid, page_id))
            self.conn.commit()
            return cur.rowcount > 0

    def rev(self) -> int:
        """Phiên bản dữ liệu: tổng số dòng đã ghi (thêm / sửa / xoá) qua kết nối này — mọi lần ghi của app lẫn worker
        đều qua 1 kết nối, nên số này đổi đúng khi có gì thay đổi. Giao diện hỏi số này để tự vẽ lại (cập nhật trực tiếp).
        KHÔNG tính dòng nhật ký: worker ghi nhật ký mỗi vài giây -> trước đây trang vẽ lại cả trang 3 s / lần suốt lúc
        chạy (đo: 13 lần / 40 s, trang tốn ~16% 1 nhân). Nhật ký có ô tự hỏi riêng (hộp Nhật ký) / hiện ở lần đổi kế."""
        with self.lock:
            return self.conn.total_changes - self._log_rows + self._rev_bump

    def bump_rev(self) -> None:
        """Đổi rev khi dữ liệu thay mà total_changes không đếm (khôi phục sao lưu bằng sqlite backup)."""
        with self.lock:
            self._rev_bump += 1_000_000

    def counts(self, page_id: int | None = None) -> dict:
        sql = "SELECT status, COUNT(*) n FROM videos" + (" WHERE page_id=?" if page_id else "") + " GROUP BY status"
        return {r["status"]: r["n"] for r in self.q(sql, (page_id,) if page_id else ())}

    def uploads_since(self, page_id: int, ts: int) -> int:
        return self.one("SELECT COUNT(*) n FROM videos WHERE page_id=? AND uploaded_at>=?", (page_id, ts))["n"]

    def next_free_slot(self, page_id: int, slots: str, per_day: int, min_lead: int = 30 * 60) -> int | None:
        """Khung giờ trống tiếp theo của Page (unix ts): chưa có video nào xếp vào, ngày đó chưa đủ per_day bài,
        cách hiện tại ít nhất min_lead giây. Tìm trong 30 ngày tới."""
        import datetime as dt
        times = sorted({t.strip() for t in slots.replace(";", ",").split(",") if t.strip()})
        hm = []
        for t in times:
            try:
                h, m = (int(x) for x in t.split(":"))
            except ValueError:
                continue
            if 0 <= h <= 23 and 0 <= m <= 59:       # 25:00 / 07:60 (lưu từ bản cũ) -> bỏ, không ValueError ở dt.time
                hm.append((h, m))
        hm.sort()                   # sắp theo (giờ, phút): "7:00" trước "11:30" (sắp chuỗi thì ngược)
        if not hm:
            return None
        taken = [r["scheduled_at"] for r in self.q(
            "SELECT scheduled_at FROM videos WHERE page_id=? AND status IN ('schedule_pending','scheduled','uploading') "
            "AND scheduled_at IS NOT NULL", (page_id,))]
        # bài đã đăng ngay trong ngày cũng chiếm hạn mức ngày đó (trước chỉ đếm bài hẹn giờ -> vượt max_posts_per_day)
        taken += [r["uploaded_at"] for r in self.q(
            "SELECT uploaded_at FROM videos WHERE page_id=? AND uploaded_at>=?", (page_id, int(time.time()) - 86400))]
        taken_set = set(taken)
        today = vn_time(time.time()).date()
        earliest = time.time() + min_lead
        for d in range(31):
            day = today + dt.timedelta(days=d)
            day_start = vn_ts(dt.datetime.combine(day, dt.time()))
            used_today = sum(1 for t in taken if day_start <= t < day_start + 86400)
            for h, m in hm:
                if used_today >= per_day:
                    break
                ts = vn_ts(dt.datetime.combine(day, dt.time(h, m)))
                if ts >= earliest and ts not in taken_set:
                    return ts
        return None

    def last_upload(self, page_id: int) -> int:
        return self.one("SELECT COALESCE(MAX(uploaded_at),0) t FROM videos WHERE page_id=?", (page_id,))["t"]

    # ---- logs ----
    def log(self, msg: str, level: str = "info", page_id: int | None = None) -> None:
        with self.lock:
            self.x("INSERT INTO logs(ts, level, page_id, msg) VALUES (?,?,?,?)", (int(time.time()), level, page_id, msg))
            self._log_rows += 1
        try:        # stdout cp1252 / không có console: in lỗi không được làm hỏng việc đang làm
            print(time.strftime("%H:%M:%S"), level.upper(), msg, flush=True)
        except Exception:
            pass
