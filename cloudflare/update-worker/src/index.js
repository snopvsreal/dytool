// dytool-update: trạm hỏi bản mới cho trang Cập nhật của dytool (dytool/updates.py).
// App gọi GET /latest 1 lần -> Worker hỏi GitHub (bằng token trong secret GITHUB_TOKEN: 5.000 lần / giờ thay vì 60
// lần / giờ / máy) và lưu kết quả CACHE_SECONDS ở Cloudflare -> mọi máy dùng chung, GitHub gần như không bị hỏi.
// Chỉ đọc thông tin công khai; KHÔNG tải hay chuyển tiếp file (file vẫn tải thẳng từ GitHub, app kiểm SHA256).
// Triển khai: cd cloudflare/update-worker && npx wrangler deploy ; token: npx wrangler secret put GITHUB_TOKEN

const CACHE_SECONDS = 300;
const REPO = "snopvsreal/dytool";
const TDL_REPO = "JoeanAmier/TikTokDownloader";
const BROWSER_REPO = "snopvsreal/no1tdBrowser-engine";
const BROWSER_TAG = /^(no1tdbrowser|shardx)-/;      // tag kiểu mới | kiểu cũ
const FFMPEG_ASSET = /^ffmpeg-master-latest-win64-gpl\.zip$/;
const APP_ASSET = /^dytool-app-[\d.]+\.zip$/;
const SETUP_ASSET = /^dytool-Setup-[\d.]+\.exe$/;

async function gh(env, path) {
  const headers = { "User-Agent": "dytool-update-worker", Accept: "application/vnd.github+json",
                    "X-GitHub-Api-Version": "2022-11-28" };
  if (env.GITHUB_TOKEN) headers.Authorization = `Bearer ${env.GITHUB_TOKEN}`;
  const r = await fetch(`https://api.github.com/${path}`, { headers });
  if (!r.ok) throw new Error(`GitHub ${r.status} ${path}`);
  return r.json();
}

const sha = (a) => (a && typeof a.digest === "string" && a.digest.startsWith("sha256:") ? a.digest.slice(7).toLowerCase() : "");

function asset(rel, re) {
  const a = (rel.assets || []).find((x) => re.test(x.name));
  return a ? { url: a.browser_download_url, file: a.name, size: a.size || 0, sha256: sha(a) } : null;
}

// cùng dạng với _fetch_* trong dytool/updates.py
const PARTS = {
  async dytool(env) {
    const rel = await gh(env, `repos/${REPO}/releases/latest`);
    return { version: rel.tag_name.replace(/^v/i, ""), page: rel.html_url, notes: (rel.body || "").slice(0, 4000),
             app: asset(rel, APP_ASSET), setup: asset(rel, SETUP_ASSET) };
  },
  async tdl(env) {
    const c = await gh(env, `repos/${TDL_REPO}/commits/master`);
    return { sha: c.sha, date: c.commit?.committer?.date || "",
             msg: (c.commit?.message || "").split("\n")[0].slice(0, 120),
             page: `https://github.com/${TDL_REPO}/commits/master` };
  },
  async browser(env) {
    const rels = (await gh(env, `repos/${BROWSER_REPO}/releases?per_page=30`))
      .filter((x) => BROWSER_TAG.test(String(x.tag_name || "")) && !x.draft);
    if (!rels.length) return {};
    rels.sort((a, b) => String(b.published_at || "").localeCompare(String(a.published_at || "")));
    return { version: rels[0].tag_name.replace(BROWSER_TAG, ""), page: rels[0].html_url };
  },
  async ffmpeg(env) {
    const rel = await gh(env, "repos/FFmpeg-Builds/FFmpeg-Builds/releases/tags/latest");
    const a = (rel.assets || []).find((x) => FFMPEG_ASSET.test(x.name));
    if (!a) return {};
    return { date: String(a.updated_at || rel.published_at || "").slice(0, 10), url: a.browser_download_url,
             size: a.size || 0, sha256: sha(a), page: rel.html_url };
  },
};

async function build(env) {
  const out = { at: Math.floor(Date.now() / 1000), parts: {}, errors: {} };
  await Promise.all(Object.entries(PARTS).map(async ([k, fn]) => {
    try { out.parts[k] = await fn(env); } catch (e) { out.errors[k] = String(e.message || e).slice(0, 200); }
  }));
  return out;
}

const memo = { body: null, ok: false, at: 0 };

function json(body, ok) {
  return new Response(JSON.stringify(body), { headers: {
    "Content-Type": "application/json; charset=utf-8",
    "Cache-Control": `public, max-age=${ok ? CACHE_SECONDS : 60}` } });
}

export default {
  async fetch(req, env, ctx) {
    const url = new URL(req.url);
    if (req.method !== "GET") return new Response("method not allowed", { status: 405 });
    if (url.pathname !== "/latest") return new Response("dytool-update: GET /latest", { status: 404 });
    // 1) bản trong bộ nhớ isolate (nhanh nhất)  2) KV (dùng chung mọi nơi)  3) hỏi GitHub rồi lưu
    const now = Date.now();
    if (memo.body && now - memo.at < CACHE_SECONDS * 1000) return json(memo.body, memo.ok);
    const saved = env.KV && await env.KV.get("latest", "json");
    if (saved && now - saved.at * 1000 < (saved.ok ? CACHE_SECONDS : 60) * 1000) {
      Object.assign(memo, { body: saved.body, ok: saved.ok, at: saved.at * 1000 });
      return json(saved.body, saved.ok);
    }
    const body = await build(env);
    const ok = Object.keys(body.errors).length === 0;
    if (!ok && saved?.body) {
      // GitHub lỗi / giới hạn -> trả bản đã lưu (cũ một chút vẫn hơn không có), giữ lỗi để app biết
      for (const k of Object.keys(body.errors)) if (saved.body.parts?.[k]) body.parts[k] = saved.body.parts[k];
    }
    Object.assign(memo, { body, ok, at: now });
    if (env.KV) ctx.waitUntil(env.KV.put("latest", JSON.stringify({ body, ok, at: Math.floor(now / 1000) })));
    const res = json(body, ok);
    return res;
  },
};
