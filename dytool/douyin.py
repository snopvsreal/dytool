"""Lấy danh sách video Douyin qua Web API của TikTokDownloader (DouK-Downloader) và tải file về."""

import re
import time
from pathlib import Path

import httpx

from . import progress

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36")


class DouyinError(RuntimeError):
    pass


EMPTY = "搜索结果为空"     # lời backend TikTokDownloader khi Douyin trả 0 kết quả tìm kiếm


def sec_uid_from_url(url: str) -> str:
    m = re.search(r"/user/([\w-]+)", url)
    if not m:
        raise DouyinError(f"Link kênh không hợp lệ (cần dạng douyin.com/user/<sec_uid>): {url}")
    return m.group(1)


def _seconds(hms: str | int | float | None) -> float:
    if isinstance(hms, (int, float)):
        return float(hms)
    if not hms:
        return 0.0
    total = 0.0
    for part in str(hms).split(":"):
        total = total * 60 + float(part)
    return total


# Video làm bằng AI (người dùng 2026-11-30: "không thích quét phải video AI"). 2 dấu hiệu:
# 1) Douyin tự gắn nhãn (quy định ghi nhãn nội dung AI của Trung Quốc từ 9/2025: "作者声明：内容由AI生成", "疑似使用了AI生成
#    技术"…) -> tìm chữ nhãn trong dữ liệu gốc + trường có tên aigc / created_by_ai khác 0. CHƯA kiểm chứng tên trường trên dữ
#    liệu Douyin thật -> tìm rộng theo tên.
# 2) Mô tả / hashtag người đăng tự ghi (đo trên 395 video đã quét của người dùng: 24 video kiểu "#即梦AI", "#ai猫咪剧情",
#    "由OiiOii AI制作", "本作品由RoboNeo创作生成", "#抖音ai创作").
# chữ của nhãn — KHÔNG gồm "aigc" (trùng tên trường aigc_info… kể cả khi giá trị = 0 = không phải AI)
AI_LABEL = re.compile(r"由\s*AI\s*生成|AI\s*生成|疑似.{0,8}AI|使用了?\s*AI|人工智能生成", re.I)
AI_DESC = re.compile(r"(?<![a-z])ai(?![a-z])|ＡＩ|aigc|人工智能|即梦|可灵|海螺视频|sora|数字人|虚拟人|oiioii|roboneo",
                     re.I)
_AI_KEYS = ("aigc", "created_by_ai", "ai_generated", "is_ai")


def _ai_flag(o, depth: int = 0) -> str:
    """Trường kiểu aigc_label_type / created_by_ai / is_aigc… có giá trị khác 0 / rỗng trong dữ liệu gốc -> tên trường."""
    if depth > 4:
        return ""
    if isinstance(o, dict):
        for k, v in o.items():
            kl = str(k).lower()
            if any(x in kl for x in _AI_KEYS) and not isinstance(v, (dict, list)) and v not in (0, "0", False, None, ""):
                return kl
            got = _ai_flag(v, depth + 1) if isinstance(v, (dict, list)) else ""
            if got:
                return got
    elif isinstance(o, list):
        for v in o[:20]:
            got = _ai_flag(v, depth + 1)
            if got:
                return got
    return ""


def ai_reason(a: dict) -> str:
    """'' = không thấy dấu hiệu AI; khác '' = lý do ngắn (hiện trong "bị lọc: video AI (…)")."""
    import json as _json
    desc = a.get("desc") or ""
    m = AI_DESC.search(desc)
    if m:
        return f"mô tả có “{m.group(0).strip()}”"
    flag = _ai_flag({k: v for k, v in a.items() if k not in ("video", "music", "author", "desc")})
    if flag:
        return f"Douyin gắn nhãn AI ({flag})"
    try:
        blob = _json.dumps({k: v for k, v in a.items() if k not in ("video", "music", "desc")}, ensure_ascii=False)
    except (TypeError, ValueError):
        blob = ""
    m = AI_LABEL.search(blob)
    if m:
        return f"Douyin gắn nhãn “{m.group(0)}”"
    return ""


def normalize(raw: dict) -> dict | None:
    """Chuẩn hóa 1 item dữ liệu gốc của Douyin (source=True). Bỏ qua ảnh/album (chỉ lấy video).
    Tự phân tích vì bộ extractor của TikTokDownloader trả rỗng với kết quả tìm kiếm."""
    a = raw.get("aweme_info", raw)
    v = a.get("video") or {}
    if not a.get("aweme_id") or a.get("images") or not v:
        return None
    duration = (v.get("duration") or a.get("duration") or 0) / 1000
    # chọn luồng bitrate cao nhất, nếu không có thì dùng play_addr
    streams = [b for b in v.get("bit_rate") or [] if (b.get("play_addr") or {}).get("url_list")]
    best = max(streams, key=lambda b: b.get("bit_rate", 0))["play_addr"] if streams else v.get("play_addr") or {}
    urls = best.get("url_list") or []
    if not urls or duration <= 0:
        return None
    # luồng H.264 tốt nhất cho XEM TRƯỚC trong app: luồng bitrate cao nhất hay là H.265 (bytevc1), trình phát WebView2
    # không giải mã được -> chỉ có tiếng, không hình. Edit vẫn dùng `url` (FFmpeg đọc được H.265).
    h264 = [b for b in streams if not b.get("is_h265") and not b.get("is_bytevc1")]
    if h264:
        url_h264 = max(h264, key=lambda b: b.get("bit_rate", 0))["play_addr"]["url_list"][0]
    else:
        url_h264 = ((v.get("play_addr_h264") or {}).get("url_list") or [""])[0]
    stats = a.get("statistics") or {}
    return {
        "id": str(a["aweme_id"]),
        "desc": a.get("desc") or "",
        "create_ts": a.get("create_time"),
        "likes": stats.get("digg_count") or 0,
        "duration": duration,
        "url": urls[0],
        "ai": ai_reason(a),
        "meta": {"nickname": (a.get("author") or {}).get("nickname"),
                 # tác giả (danh sách chặn) + ảnh bìa (so ảnh để chặn video reup — worker._reup_of)
                 "author_uid": str((a.get("author") or {}).get("uid") or ""),
                 "author_sec": (a.get("author") or {}).get("sec_uid") or "",
                 "cover": next((((v.get(k) or {}).get("url_list") or [""])[0] for k in ("cover", "origin_cover",
                                                                                      "dynamic_cover")
                                if ((v.get(k) or {}).get("url_list") or [""])[0]), ""),
                 "share_url": f"https://www.douyin.com/video/{a['aweme_id']}",
                 # số chia sẻ / lưu / bình luận — chấm điểm video (vscore.py)
                 "shares": int(stats.get("share_count") or 0), "collects": int(stats.get("collect_count") or 0),
                 "comments": int(stats.get("comment_count") or 0),
                 "width": best.get("width"), "height": best.get("height"), "url_h264": url_h264},
    }


class DouyinClient:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.api = cfg["api"].rstrip("/")
        self.http = httpx.Client(timeout=120, follow_redirects=True)

    def _proxy(self) -> str:
        """Proxy chọn ở Trình duyệt › Proxy (mục "Proxy cho Douyin", có thể là proxy xoay), không có thì config.yaml.
        Lỗi lấy proxy xoay -> báo "Không kết nối được…" để worker coi như backend tạm hỏng (thử lại sau), không nhầm
        thành captcha."""
        try:
            from . import browser_mgr
            url = browser_mgr.douyin_proxy_url()
        except Exception as e:
            raise DouyinError(f"Không kết nối được proxy Douyin: {e}") from e
        return url or self.cfg.get("proxy", "") or ""

    def _post(self, path: str, body: dict) -> list[dict]:
        body = {"cookie": self.cfg.get("cookie", ""), "proxy": self._proxy(), "source": True, **body}
        try:
            r = self.http.post(self.api + path, json=body)
        except httpx.ConnectError as e:
            # worker.py / app.py nhận lỗi này qua chuỗi "Không kết nối được" — đừng đổi cụm đó
            raise DouyinError("Không kết nối được backend tải Douyin — bấm Tải Douyin ở thanh trạng thái dưới đáy "
                              f"để bật rồi thử lại ({self.api})") from e
        if r.status_code != 200:
            raise DouyinError(f"{path}: HTTP {r.status_code} {r.text[:200]}")
        js = r.json()
        data = js.get("data")
        if data is None:
            raise DouyinError(f"{path}: {js.get('message')} (cookie hết hạn hoặc bị chặn?)")
        return data if isinstance(data, list) else [data]

    def channel_videos(self, url: str, pages: int | None = None) -> list[dict]:
        """Video của kênh, mới nhất trước. pages=None = mọi video, mọi thời gian (backend lật hết các trang, từ 2016) —
        dùng cho lần quét đầu; các lần sau chỉ vài trang mới nhất (mỗi trang 18 video = 1 lần gọi Douyin)."""
        body = {"sec_user_id": sec_uid_from_url(url), "tab": "post", "count": 18}
        if pages:
            body["pages"] = int(pages)
        data = self._post("/douyin/account", body)
        return [v for v in map(normalize, data) if v]

    def search_videos(self, keyword: str, max_results: int = 50, sort_type: int = 1, offset: int = 0) -> list[dict]:
        """Tìm mọi thời gian (publish_time = 0); mặc định xếp theo nhiều like = video hot. `offset` = bỏ qua N kết quả
        đầu (con trỏ của Douyin tính theo số video) — lấy trang sau khi các video đầu đã có / đã xoá hết."""
        pages = max(1, -(-max_results // 10))
        body = {"keyword": keyword, "pages": pages, "count": 10, "publish_time": 0, "sort_type": sort_type,
                "offset": max(0, int(offset))}
        try:
            data = self._post("/douyin/search/video", body)
        except DouyinError as e:
            # "搜索结果为空" = Douyin trả 0 kết quả (từ khoá không có video, HOẶC đang bị chặn ngầm): KHÔNG tìm thêm kiểu
            # "tổng hợp" — lúc bị chặn nó cũng rỗng, chỉ làm captcha tới nhanh hơn (nhật ký 2026-11-26); worker tự phân
            # biệt bằng từ thử CANARY. Lỗi khác (HTTP, dữ liệu lạ) + trang đầu -> thử "tìm tổng hợp" rồi lọc lấy video
            if EMPTY in str(e) or offset:
                return []
            data = self._post("/douyin/search/general", body)
        return [v for v in map(normalize, data) if v][:max_results]

    def fresh_url(self, video_id: str) -> str:
        """Lấy lại link tải mới cho 1 video (link CDN của Douyin hết hạn sau vài giờ)."""
        data = self._post("/douyin/detail", {"detail_id": video_id})
        v = normalize(data[0]) if data else None
        if not v:
            raise DouyinError(f"Không lấy lại được link video {video_id}")
        return v["url"]

    def preview_url(self, video_id: str) -> str:
        """Link mới để XEM TRƯỚC trong app: luồng H.264 (trình phát WebView2 không có hình với H.265)."""
        data = self._post("/douyin/detail", {"detail_id": video_id})
        v = normalize(data[0]) if data else None
        if not v:
            raise DouyinError(f"Không lấy lại được link video {video_id}")
        return v["meta"].get("url_h264") or v["url"]

    def detail(self, video_id: str) -> dict:
        """Dữ liệu mới của 1 video (đã normalize): tên kênh tác giả, link ảnh bìa còn hạn… (hộp xem video)."""
        data = self._post("/douyin/detail", {"detail_id": video_id})
        v = normalize(data[0]) if data else None
        if not v:
            raise DouyinError(f"Không lấy được thông tin video {video_id} (video có thể đã bị xoá / để riêng tư)")
        return v

    def download(self, url: str, dest: Path) -> Path:
        tmp = dest.with_suffix(".part")
        headers = {"User-Agent": UA, "Referer": "https://www.douyin.com/"}
        for attempt in range(3):
            try:
                with self.http.stream("GET", url, headers=headers) as r:
                    r.raise_for_status()
                    with tmp.open("wb") as f:
                        for chunk in r.iter_bytes(1 << 20):
                            progress.check()       # nút Dừng
                            f.write(chunk)
                if tmp.stat().st_size < 50_000:
                    raise DouyinError("File tải về quá nhỏ, có thể link đã hết hạn")
                tmp.rename(dest)
                return dest
            except (httpx.HTTPError, DouyinError):
                if attempt == 2:
                    raise
                time.sleep(3 * (attempt + 1))
        return dest
