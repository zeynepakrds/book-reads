// E2E testlerini yalıtılmış ortamda çalıştırır (bkz. e2e.mjs başındaki not).
//
//   npm run test:e2e
//
// Yaptıkları:
//   1. Geçici klasörde boş bir SQLite veritabanı açar: `alembic upgrade head`,
//      ardından başlangıç kitapları ve içerik (seed_books, seed_content).
//   2. Backend'i (FastAPI, uvicorn) boş bir portta bu veritabanıyla başlatır.
//   3. Test yöneticisini backend'e üye olarak kaydeder ve ona yönetici rolü verir.
//   4. Web'i (`next dev`) ayrı bir derleme klasörüyle ve BACKEND_URL ile başlatır.
//   5. Testi çalıştırır, iki sunucuyu kapatır, geçici klasörü siler.
// Gerçek veritabanı ve `.env.local` kullanılmaz (süreç ortam değişkenleri onları ezer).
//
// Python: PYTHON ortam değişkeni, yoksa repo kökündeki .venv, yoksa PATH'teki `python`.
//
// Google Books: varsayılan olarak backend yerel bir SAHTE Google Books sunucusuna bağlanır
// (ağ ve kota gerekmez, sonuç her çalıştırmada aynı). Gerçek Google için: E2E_GOOGLE=real
// (GOOGLE_BOOKS_API_KEY verilmezse ortak kota kullanılır ve dolmuş olabilir).
import { spawn, spawnSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createServer as createHttpServer } from "node:http";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const repo = path.resolve(root, "..");
const win = process.platform === "win32";

function findPython() {
  if (process.env.PYTHON) return process.env.PYTHON;
  const venv = path.join(repo, ".venv", win ? "Scripts/python.exe" : "bin/python");
  return existsSync(venv) ? venv : win ? "python" : "python3";
}

function freePort() {
  return new Promise((resolve, reject) => {
    const srv = createServer();
    srv.once("error", reject);
    srv.listen(0, "127.0.0.1", () => {
      const { port } = srv.address();
      srv.close(() => resolve(port));
    });
  });
}

const python = findPython();
const tmp = mkdtempSync(path.join(tmpdir(), "ayrac-e2e-"));
// E2E_DATABASE_URL verilirse (ör. boş bir PostgreSQL test veritabanı) o kullanılır; İÇİNDEKİ VERİ
// testte değişir, gerçek bir veritabanı vermeyin. Verilmezse geçici bir SQLite dosyası açılır.
const dbUrl = process.env.E2E_DATABASE_URL || `sqlite:///${path.join(tmp, "e2e.db").replace(/\\/g, "/")}`;
const [apiPort, webPort, googlePort] = [await freePort(), await freePort(), await freePort()];
const realGoogle = process.env.E2E_GOOGLE === "real";

/* -------------------- Sahte Google Books (yalnızca test) -------------------- */
const fakeVolume = {
  kind: "books#volume",
  id: "E2Etutunamaz",
  volumeInfo: {
    title: "Tutunamayanlar",
    authors: ["Oğuz Atay"],
    publisher: "Örnek Yayınevi",
    publishedDate: "1972",
    description: "<p>Uçtan uca test için sahte Google Books kaydı.</p>",
    industryIdentifiers: [{ type: "ISBN_13", identifier: "9780306406157" }],
    pageCount: 724,
    printType: "BOOK",
    language: "tr",
  },
};
const googleHits = [];
const googleStub = createHttpServer((req, res) => {
  const url = new URL(req.url, "http://127.0.0.1");
  googleHits.push(url.pathname + url.search);
  const send = (status, body) => {
    res.writeHead(status, { "Content-Type": "application/json" });
    res.end(JSON.stringify(body));
  };
  if (url.pathname.endsWith("/volumes")) {
    const q = (url.searchParams.get("q") ?? "").toLocaleLowerCase("tr");
    const match = q.includes("tutunamayan") || q.includes("9780306406157");
    return send(200, { kind: "books#volumes", totalItems: match ? 1 : 0, ...(match ? { items: [fakeVolume] } : {}) });
  }
  if (url.pathname.endsWith(`/volumes/${fakeVolume.id}`)) return send(200, fakeVolume);
  return send(404, { error: { code: 404, message: "not found" } });
});
if (!realGoogle) await new Promise((r) => googleStub.listen(googlePort, "127.0.0.1", r));
const backend = `http://127.0.0.1:${apiPort}`;
const base = `http://localhost:${webPort}`;
const adminUser = "e2e.yonetici";
const adminPass = `Yonetim-${randomBytes(12).toString("base64url")}`;

const pyEnv = {
  ...process.env,
  DATABASE_URL: dbUrl,
  // Web sunucusu 127.0.0.1'den bağlanır; X-Forwarded-For yalnızca ondan kabul edilir.
  TRUSTED_PROXIES: "127.0.0.1,::1",
  ...(realGoogle ? {} : { GOOGLE_BOOKS_API_KEY: "", GOOGLE_BOOKS_BASE_URL: `http://127.0.0.1:${googlePort}/books/v1` }),
  BOOKS_ADMIN_TOKEN: "",
  PYTHONIOENCODING: "utf-8",
  PYTHONUTF8: "1",
};

function runPy(args, label) {
  const r = spawnSync(python, args, { cwd: repo, env: pyEnv, encoding: "utf8" });
  if (r.status !== 0) {
    throw new Error(`${label} başarısız (${python} ${args.join(" ")}):\n${r.error ?? ""}${r.stdout ?? ""}${r.stderr ?? ""}`);
  }
}

// `next dev`, distDir için tsconfig.json'u yeniden yazar; çalıştırma bitince eski haline döndürürüz.
const tsconfigFile = path.join(root, "tsconfig.json");
const tsconfigBackup = readFileSync(tsconfigFile);

const procs = [];
function start(cmd, args, opts, name) {
  const p = spawn(cmd, args, { ...opts, stdio: ["ignore", "pipe", "pipe"] });
  const entry = { p, name, log: "" };
  p.stdout.on("data", (d) => (entry.log += d));
  p.stderr.on("data", (d) => (entry.log += d));
  procs.push(entry);
  return entry;
}

function stop({ p }) {
  if (p.exitCode !== null || !p.pid) return;
  if (win) {
    // PATH'e güvenmeden sistem klasöründeki taskkill çalıştırılır.
    const taskkill = path.join(process.env.SystemRoot ?? "C:\\Windows", "System32", "taskkill.exe");
    spawnSync(taskkill, ["/pid", String(p.pid), "/T", "/F"]);
  } else p.kill("SIGKILL");
}

function cleanup() {
  for (const entry of procs) stop(entry);
  googleStub.close();
  try { writeFileSync(tsconfigFile, tsconfigBackup); } catch {}
  // Windows'ta dosya kilidi birkaç saniye sürebilir; başarısız olursa işletim sistemi temp'i temizler.
  try { rmSync(tmp, { recursive: true, force: true, maxRetries: 5, retryDelay: 300 }); } catch {}
}

async function waitFor(url, entry, seconds) {
  for (let i = 0; i < seconds; i++) {
    if (entry.p.exitCode !== null) return false;
    try {
      if ((await fetch(url, { redirect: "manual" })).status < 500) return true;
    } catch {}
    await new Promise((r) => setTimeout(r, 1000));
  }
  return false;
}

let code = 1;
try {
  // 1. Veritabanı
  runPy(["-m", "alembic", "upgrade", "head"], "Veritabanı göçü");
  runPy(["-m", "app.scripts.seed_books"], "Kitap tohumlama");
  runPy(["-m", "app.scripts.seed_content"], "İçerik tohumlama");

  // 2. Backend
  const api = start(python, ["-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", String(apiPort)], { cwd: repo, env: pyEnv }, "backend");
  if (!(await waitFor(`${backend}/health`, api, 60))) throw new Error("Backend açılamadı:\n" + api.log.slice(-3000));

  // 3. Test yöneticisi: önce üye olur, sonra sunucuda yönetici rolü alır.
  const reg = await fetch(`${backend}/api/v1/auth/register`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username: adminUser, email: "e2e.yonetici@ornek.com", password: adminPass, accept_terms: true }),
  });
  if (reg.status !== 201) throw new Error(`Test yöneticisi kaydedilemedi (${reg.status}): ${await reg.text()}`);
  runPy(["-m", "app.scripts.users", "set-role", adminUser, "admin"], "Yönetici rolü");

  // 4. Web
  const env = {
    ...process.env,
    BACKEND_URL: backend,
    AYRAC_DIST_DIR: ".next-e2e",
    ADMIN_TEST_USER: adminUser,
    ADMIN_TEST_PASS: adminPass,
    BASE_URL: base,
    SEED_QUESTIONS: path.join(repo, "app", "db", "seed", "quiz_questions.json"),
    E2E_ISOLATED: "1",
    NEXT_TELEMETRY_DISABLED: "1",
  };
  const web = start(process.execPath, [path.join(root, "node_modules/next/dist/bin/next"), "dev", "-p", String(webPort)], { cwd: root, env }, "web");
  if (!(await waitFor(base, web, 120))) throw new Error("Web sunucusu açılamadı:\n" + web.log.slice(-3000));

  console.log(`Yalıtılmış test ortamı: web ${base} · backend ${backend} · Google: ${realGoogle ? "gerçek" : "sahte"} · veritabanı: ${process.env.E2E_DATABASE_URL ? "E2E_DATABASE_URL" : `geçici SQLite (${tmp})`}`);
  // spawnSync DEĞİL: bu süreçteki sahte Google sunucusu test sırasında yanıt verebilmeli.
  const t = spawn(process.execPath, [path.join(root, "tests/e2e.mjs")], { cwd: root, env, stdio: "inherit" });
  code = await new Promise((resolve) => t.on("exit", (c) => resolve(c ?? 1)));
  if (!realGoogle) console.log(`Sahte Google Books'a gelen istek: ${googleHits.length}`);
  if (code !== 0) {
    for (const entry of procs) {
      const errors = entry.log.split("\n").filter((l) => /error|Error|Traceback|exception/.test(l)).slice(-15);
      if (errors.length) console.error(`\n[${entry.name} günlüğünden son hatalar]\n${errors.join("\n")}`);
    }
  }
} catch (err) {
  console.error(err instanceof Error ? err.message : err);
} finally {
  cleanup();
}
process.exit(code);
