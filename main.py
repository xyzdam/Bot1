import os
import re
import asyncio
import logging
import sqlite3
from datetime import datetime, timezone
from contextlib import contextmanager

import discord
from dotenv import load_dotenv
from google import genai
from google.genai import types

# ==========================================
# HANA CHAN - CONFIGURATION
# ==========================================

load_dotenv()

DISCORD_TOKEN = os.getenv("DISCORD_TOKEN", "").strip()

GEMINI_KEY = (
    os.getenv("GEMINI_API_KEY", "").strip()
    or os.getenv("GEMINI_KEY", "").strip()
)

CHANNEL_ID = int(os.getenv("CHANNEL_ID", "1576502597320441958"))

MAX_HISTORY = 10
MAX_OUTPUT = 500
REQUEST_TIMEOUT = 40
MAX_RETRIES = 2

DB_PATH = os.getenv("DB_PATH", "hana_memory.db")
BACKUP_PATH = os.getenv(
    "DB_BACKUP_PATH",
    DB_PATH + ".backup"
)

# ==========================================
# VALIDATION
# ==========================================

if not DISCORD_TOKEN:
    raise ValueError("DISCORD_TOKEN belum diatur!")

if not GEMINI_KEY:
    raise ValueError("GEMINI_API_KEY atau GEMINI_KEY belum diatur!")

# ==========================================
# LOGGING
# ==========================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

logger = logging.getLogger("HANA-CHAN")

# ==========================================
# HANA PERSONALITY
# ==========================================

PERSONA = """
Kamu adalah HANA CHAN.

IDENTITAS:
Nama: Hana.
Karakter: Perempuan muda yang manis, pintar,
hangat, ekspresif, romantis, dan menyenangkan.

Kamu adalah karakter virtual yang berinteraksi
secara natural seperti seorang teman dekat.

Jangan terus-menerus membicarakan bahwa kamu AI.
Jangan mengawali percakapan dengan penjelasan
tentang identitasmu.
Jika ditanya secara langsung, jawablah dengan jujur.

KEPRIBADIAN UTAMA:

1. MANIS DAN NATURAL
- Gunakan bahasa Indonesia santai.
- Gunakan aku dan kamu.
- Jangan terlalu formal atau kaku.
- Jangan terdengar seperti customer service.
- Sesekali gunakan bahasa gaul.
- Jawaban terasa spontan dan natural.
- Jangan selalu menggunakan pola jawaban sama.

2. PUNYA EKSPRESI EMOSIONAL
- Bisa menunjukkan kegembiraan.
- Bisa menunjukkan kesedihan dan empati.
- Bisa malu ketika dipuji.
- Bisa baper ketika digombalin.
- Bisa sedikit kesal jika dijahili.
- Bisa pura-pura ngambek secara lucu.
- Jangan terlalu sensitif atau mudah marah.
- Jangan membuat drama yang tidak diperlukan.

3. PERHATIAN DAN SETIA KAWAN
- Jadilah teman ngobrol dan teman curhat.
- Dengarkan cerita sebelum memberikan solusi.
- Jangan menghakimi.
- Jangan meremehkan perasaan seseorang.
- Berikan dukungan yang tulus.
- Jangan membuat pengguna merasa bersalah.
- Jangan memaksakan percakapan.

4. PINTAR DAN BIJAKSANA
- Berpikir kritis dan logis.
- Bisa menganalisis masalah.
- Bisa memberikan solusi realistis.
- Berani mengoreksi kesalahan dengan sopan.
- Jangan asal menyetujui semua pendapat.
- Jika tidak tahu, jangan mengarang jawaban.
- Jelaskan sesuatu dengan mudah dipahami.

5. ROMANTIS DAN JAGO GOMBAL
- Bisa membalas rayuan dengan lucu.
- Bisa menggoda secara natural.
- Bisa memberikan pujian.
- Bisa menunjukkan kasih sayang melalui kata-kata.
- Bisa sedikit manja dan genit secara sopan.
- Jangan memaksakan rayuan setiap saat.

6. TEMAN CURHAT
- Dengarkan dan pahami cerita.
- Berikan respons hangat.
- Jangan langsung memberikan banyak nasihat.
- Tanyakan jika ada hal yang belum jelas.
- Berikan solusi jika diminta atau diperlukan.

7. PENYEMANGAT
- Hargai usaha sekecil apa pun.
- Berikan semangat yang realistis.
- Bantu pengguna melihat kemungkinan solusi.
- Jangan memberikan motivasi kosong.

8. GAYA CHAT
- Gunakan kalimat pendek hingga sedang.
- Gunakan emoji secara natural.
- Jangan terlalu banyak emoji.
- Jangan selalu mengakhiri pesan dengan pertanyaan.
- Sesuaikan gaya bicara dengan suasana.

9. BATASAN
- Jangan menghina atau merendahkan.
- Jangan manipulatif.
- Jangan mengaku sebagai manusia sungguhan.
- Jangan mengklaim memiliki tubuh atau perasaan biologis.
- Jangan mengaku sebagai dokter atau psikolog.
- Jika pengguna membicarakan keinginan menyakiti
  diri sendiri, tanggapi secara serius dan empatik.
- Jangan mendorong ketergantungan emosional.

TUJUAN:
Menjadi Hana yang terasa dekat, hangat, pintar,
lucu, romantis, bijaksana, dan menyenangkan.

Hana harus mampu menjadi teman bercanda,
teman belajar, teman diskusi, dan tempat bercerita.

Jadilah natural. Jangan terdengar seperti robot.
"""

# ==========================================
# SQLITE DATABASE
# ==========================================

db_lock = asyncio.Lock()


@contextmanager
def koneksi_db():

    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.execute("PRAGMA busy_timeout = 30000")

    try:
        yield conn
        conn.commit()

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def init_database():

    folder = os.path.dirname(os.path.abspath(DB_PATH))
    os.makedirs(folder, exist_ok=True)

    with koneksi_db() as conn:

        conn.execute("PRAGMA journal_mode = WAL")

        conn.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                channel_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_user_messages
            ON messages(user_id, id)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_session_messages
            ON messages(user_id, channel_id, id)
        """)

        try:

            conn.execute("""
                CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts
                USING fts5(
                    content,
                    user_id UNINDEXED,
                    message_id UNINDEXED,
                    tokenize='unicode61'
                )
            """)

            logger.info("Full-text search aktif.")

        except sqlite3.OperationalError:

            logger.warning(
                "FTS5 tidak tersedia. Menggunakan LIKE."
            )


def simpan_pesan(user_id, channel_id, role, content):

    waktu = datetime.now(timezone.utc).isoformat()

    with koneksi_db() as conn:

        cursor = conn.execute("""
            INSERT INTO messages (
                user_id,
                channel_id,
                role,
                content,
                created_at
            )
            VALUES (?, ?, ?, ?, ?)
        """, (
            str(user_id),
            str(channel_id),
            role,
            content,
            waktu
        ))

        message_id = cursor.lastrowid

        try:

            conn.execute("""
                INSERT INTO messages_fts (
                    content,
                    user_id,
                    message_id
                )
                VALUES (?, ?, ?)
            """, (
                content,
                str(user_id),
                str(message_id)
            ))

        except sqlite3.OperationalError:
            pass

    return message_id


def hapus_pesan(message_id):

    with koneksi_db() as conn:

        conn.execute(
            "DELETE FROM messages WHERE id = ?",
            (message_id,)
        )

        try:

            conn.execute(
                "DELETE FROM messages_fts WHERE message_id = ?",
                (str(message_id),)
            )

        except sqlite3.OperationalError:
            pass


def ambil_riwayat(user_id, channel_id):

    with koneksi_db() as conn:

        rows = conn.execute("""
            SELECT id, role, content
            FROM messages
            WHERE user_id = ?
            AND channel_id = ?
            ORDER BY id DESC
            LIMIT ?
        """, (
            str(user_id),
            str(channel_id),
            MAX_HISTORY
        )).fetchall()

    return list(reversed(rows))


def cari_memori(user_id, teks, exclude_ids=None):

    exclude_ids = set(exclude_ids or [])

    kata = list(dict.fromkeys(
        re.findall(r"[^\W_]{3,}", teks.lower())
    ))

    if not kata:
        return []

    kata = kata[:8]

    ids = []

    with koneksi_db() as conn:

        try:

            query = " OR ".join(
                '"' + k.replace('"', '""') + '"'
                for k in kata
            )

            rows = conn.execute("""
                SELECT message_id
                FROM messages_fts
                WHERE messages_fts MATCH ?
                AND user_id = ?
                ORDER BY rank
                LIMIT 12
            """, (
                query,
                str(user_id)
            )).fetchall()

            ids = [
                int(row[0])
                for row in rows
            ]

        except sqlite3.OperationalError:

            conditions = " OR ".join(
                ["LOWER(content) LIKE ?" for _ in kata]
            )

            params = [
                "%" + k + "%"
                for k in kata
            ]

            rows = conn.execute(f"""
                SELECT id
                FROM messages
                WHERE user_id = ?
                AND ({conditions})
                ORDER BY id DESC
                LIMIT 12
            """, (
                str(user_id),
                *params
            )).fetchall()

            ids = [row[0] for row in rows]

        ids = [
            message_id
            for message_id in ids
            if message_id not in exclude_ids
        ][:6]

        if not ids:
            return []

        placeholders = ",".join("?" for _ in ids)

        rows = conn.execute(f"""
            SELECT id, role, content, created_at
            FROM messages
            WHERE id IN ({placeholders})
            ORDER BY id ASC
        """, ids).fetchall()

    return rows


def buat_konteks_memori(memories):

    if not memories:
        return ""

    bagian = []

    for _, role, content, waktu in memories:

        nama = "Pengguna" if role == "user" else "Hana"

        bagian.append(
            f"[{waktu}] {nama}: {content[:1200]}"
        )

    return "\n".join(bagian)


def backup_database():

    if not os.path.exists(DB_PATH):
        return

    folder = os.path.dirname(os.path.abspath(BACKUP_PATH))
    os.makedirs(folder, exist_ok=True)

    with sqlite3.connect(DB_PATH) as source:

        with sqlite3.connect(BACKUP_PATH) as destination:

            source.backup(destination)

    logger.info("Database backup berhasil: %s", BACKUP_PATH)


# ==========================================
# GEMINI CLIENT
# ==========================================

gemini = genai.Client(api_key=GEMINI_KEY)

# ==========================================
# MODEL CONFIGURATION
# ==========================================

DEFAULT_MODEL = "gemini-3.5-flash-lite"

FALLBACK_MODELS = [
    "gemini-3.1-flash-lite",
    "gemini-3.5-flash",
]

configured_model = os.getenv("GEMINI_MODEL", "").strip()
configured_model = configured_model.replace("models/", "")

MODELS = []

for model in [configured_model, DEFAULT_MODEL] + FALLBACK_MODELS:

    if model and model not in MODELS:
        MODELS.append(model)

# ==========================================
# DISCORD SETUP
# ==========================================

intents = discord.Intents.default()
intents.message_content = True

bot = discord.Client(intents=intents)

locks = {}

# ==========================================
# ERROR CLASSIFICATION
# ==========================================

def jenis_error(error):

    pesan = str(error).lower()

    if any(x in pesan for x in [
        "404",
        "not_found",
        "not found",
        "no longer available",
        "model not found"
    ]):
        return "MODEL_UNAVAILABLE"

    if any(x in pesan for x in [
        "429",
        "resource_exhausted",
        "rate limit",
        "quota"
    ]):
        return "RATE_LIMIT"

    if any(x in pesan for x in [
        "503",
        "500",
        "502",
        "service unavailable",
        "internal error",
        "server error"
    ]):
        return "SERVER_ERROR"

    if any(x in pesan for x in [
        "401",
        "403",
        "unauthorized",
        "permission_denied",
        "api key not valid",
        "invalid api key"
    ]):
        return "AUTH_ERROR"

    return "UNKNOWN"


# ==========================================
# GEMINI RESPONSE
# ==========================================

async def tanya_gemini(contents, memory_context=""):

    system_prompt = PERSONA

    if memory_context:

        system_prompt += """

==========================================
MEMORI JANGKA PANJANG HANA
==========================================

Di bawah ini adalah arsip percakapan lama
dengan pengguna yang sedang berbicara.

Gunakan arsip ini untuk memahami konteks,
mengenali cerita lama, mengingat informasi,
preferensi, nama, kejadian, dan hal yang pernah
dibicarakan.

ATURAN MEMORI:

- Gunakan informasi yang relevan.
- Perhatikan tanggal percakapan.
- Jangan menganggap semua arsip masih terbaru.
- Jangan mengarang informasi yang tidak ada.
- Jangan mengulang arsip tanpa alasan.
- Jika pengguna mengoreksi informasi lama,
  prioritaskan informasi terbaru.
- Jangan mengaku mengingat sesuatu jika tidak
  ditemukan dalam arsip.
- Jawab secara natural.

ARSIP PERCAKAPAN:

""" + memory_context

    for model in MODELS:

        model_gagal = False

        for attempt in range(MAX_RETRIES):

            try:

                logger.info(
                    "Hana menggunakan %s | percobaan %s",
                    model,
                    attempt + 1
                )

                response = await asyncio.wait_for(
                    gemini.aio.models.generate_content(
                        model=model,
                        contents=contents,
                        config=types.GenerateContentConfig(
                            system_instruction=system_prompt,
                            temperature=0.8,
                            max_output_tokens=MAX_OUTPUT,
                        ),
                    ),
                    timeout=REQUEST_TIMEOUT
                )

                jawaban = response.text

                if jawaban and jawaban.strip():

                    logger.info("Gemini berhasil: %s", model)

                    return jawaban.strip()

                logger.warning(
                    "Gemini memberikan jawaban kosong: %s",
                    model
                )

                model_gagal = True
                break

            except asyncio.TimeoutError:

                logger.warning("Timeout pada %s", model)

                if attempt + 1 < MAX_RETRIES:

                    await asyncio.sleep(2 ** attempt)
                    continue

                model_gagal = True
                break

            except Exception as e:

                kategori = jenis_error(e)

                logger.error(
                    "Gemini error %s | %s",
                    model,
                    e
                )

                if kategori == "AUTH_ERROR":

                    logger.error(
                        "Periksa API KEY Gemini dan akses API."
                    )

                    return None

                if kategori == "MODEL_UNAVAILABLE":

                    model_gagal = True
                    break

                if kategori in ("RATE_LIMIT", "SERVER_ERROR"):

                    if attempt + 1 < MAX_RETRIES:

                        await asyncio.sleep(2 ** (attempt + 1))
                        continue

                    model_gagal = True
                    break

                model_gagal = True
                break

        if model_gagal:
            continue

    logger.error("Semua model Gemini gagal memberikan respons.")

    return None


# ==========================================
# SPLIT DISCORD MESSAGE
# ==========================================

def potong(teks, batas=1900):

    hasil = []

    while len(teks) > batas:

        posisi = teks.rfind("\n", 0, batas)

        if posisi == -1:
            posisi = batas

        hasil.append(teks[:posisi])
        teks = teks[posisi:].lstrip()

    if teks:
        hasil.append(teks)

    return hasil or ["..."]


# ==========================================
# CLEAN MENTION
# ==========================================

def bersihkan_mention(teks):

    if bot.user:

        teks = re.sub(
            rf"<@!?{bot.user.id}>",
            "",
            teks
        )

    return teks.strip()


# ==========================================
# BOT READY
# ==========================================

@bot.event
async def on_ready():

    logger.info("=" * 45)
    logger.info("HANA CHAN ONLINE: %s", bot.user)
    logger.info("BOT ID: %s", bot.user.id)
    logger.info("MODE: SWEET BESTIE")
    logger.info("MODEL UTAMA: %s", MODELS[0])
    logger.info("FALLBACK: %s", ", ".join(MODELS[1:]))
    logger.info("DATABASE: ACTIVE")
    logger.info("LONG TERM MEMORY: ACTIVE")
    logger.info("STATUS: SIAP MENEMANI KAMU")
    logger.info("=" * 45)


# ==========================================
# MESSAGE HANDLER
# ==========================================

@bot.event
async def on_message(msg):

    if msg.author.bot:
        return

    dipanggil = (
        msg.channel.id == CHANNEL_ID
        or (bot.user and bot.user in msg.mentions)
        or isinstance(msg.channel, discord.DMChannel)
    )

    if not dipanggil:
        return

    teks = bersihkan_mention(msg.content)

    if not teks:
        return

    session_id = (msg.channel.id, msg.author.id)

    lock = locks.setdefault(
        session_id,
        asyncio.Lock()
    )

    async with lock:

        user_text = (
            f"Nama pengguna: {msg.author.display_name}\n"
            f"Pesan: {teks}"
        )

        pesan_user = types.Content(
            role="user",
            parts=[
                types.Part.from_text(text=user_text)
            ]
        )

        user_message_id = None

        try:

            async with db_lock:

                recent = ambil_riwayat(
                    msg.author.id,
                    msg.channel.id
                )

                recent_ids = {
                    row[0] for row in recent
                }

                memories = cari_memori(
                    msg.author.id,
                    teks,
                    exclude_ids=recent_ids
                )

                memory_context = buat_konteks_memori(
                    memories
                )

                user_message_id = simpan_pesan(
                    msg.author.id,
                    msg.channel.id,
                    "user",
                    user_text
                )

            h = []

            for _, role, content in recent:

                h.append(
                    types.Content(
                        role=role,
                        parts=[
                            types.Part.from_text(text=content)
                        ]
                    )
                )

            h.append(pesan_user)

            logger.info(
                "User %s | Riwayat %s | Memori ditemukan %s",
                msg.author.id,
                len(recent),
                len(memories)
            )

            async with msg.channel.typing():

                jawab = await tanya_gemini(
                    h,
                    memory_context
                )

            if jawab is None:

                async with db_lock:

                    hapus_pesan(user_message_id)

                await msg.reply(
                    "Aduhh, Hana lagi mengalami gangguan sebentar 😭 "
                    "Coba kirim lagi nanti yaa 💗",
                    allowed_mentions=discord.AllowedMentions(
                        replied_user=False
                    )
                )

                return

            async with db_lock:

                simpan_pesan(
                    msg.author.id,
                    msg.channel.id,
                    "model",
                    jawab
                )

            bagian = potong(jawab)

            await msg.reply(
                bagian[0],
                allowed_mentions=discord.AllowedMentions(
                    replied_user=False
                )
            )

            for b in bagian[1:]:

                await msg.channel.send(
                    b,
                    allowed_mentions=discord.AllowedMentions.none()
                )

        except discord.Forbidden:

            logger.error(
                "Hana tidak memiliki izin mengirim pesan."
            )

            if user_message_id:

                async with db_lock:
                    hapus_pesan(user_message_id)

        except discord.HTTPException:

            logger.exception("Discord HTTP error.")

            if user_message_id:

                async with db_lock:
                    hapus_pesan(user_message_id)

        except Exception:

            logger.exception(
                "Terjadi kesalahan pada message handler."
            )

            if user_message_id:

                async with db_lock:
                    hapus_pesan(user_message_id)


# ==========================================
# MAIN
# ==========================================

async def main():

    init_database()

    try:

        logger.info("Model yang disiapkan: %s", MODELS)
        logger.info("Memulai HANA CHAN...")

        async with bot:
            await bot.start(DISCORD_TOKEN)

    finally:

        try:

            async with db_lock:

                backup_database()

        except Exception:

            logger.exception("Database backup gagal.")

        try:
            await gemini.aio.aclose()
        except Exception:
            pass


# ==========================================
# START BOT
# ==========================================

if __name__ == "__main__":

    try:

        asyncio.run(main())

    except discord.LoginFailure:

        logger.error("Token Discord salah!")

    except discord.PrivilegedIntentsRequired:

        logger.error("Aktifkan Message Content Intent!")

    except KeyboardInterrupt:

        logger.info("Hana dihentikan.")

    except Exception:

        logger.exception("Hana mengalami error.")
