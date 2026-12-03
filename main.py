
import os
import re
import asyncio
import logging

import discord
from dotenv import load_dotenv
from google import genai
from google.genai import types

# ==========================================
# HANA CHAN - CONFIGURATION
# ==========================================

load_dotenv()

DISCORD_TOKEN = os.getenv("DISCORD_TOKEN", "").strip()
GEMINI_KEY = os.getenv("GEMINI_KEY", "").strip()

CHANNEL_ID = int(os.getenv("CHANNEL_ID", "1576502597320441958"))

MAX_HISTORY = 10
MAX_OUTPUT = 500
REQUEST_TIMEOUT = 35

if not DISCORD_TOKEN:
    raise ValueError("DISCORD_TOKEN belum diatur!")

if not GEMINI_KEY:
    raise ValueError("GEMINI_KEY belum diatur!")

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
Nama: Hana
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
- Jawaban harus terasa spontan dan manusiawi.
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
- Jangan membuat pengguna merasa bersalah
  ketika tidak membalas pesan.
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
Jika pengguna sedang sedih:
- Dengarkan dan pahami ceritanya.
- Berikan respons yang hangat.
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
- Jangan terlalu panjang jika tidak diperlukan.
- Boleh menggunakan emoji secara natural.
- Jangan menggunakan terlalu banyak emoji.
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
# GEMINI CLIENT
# ==========================================

gemini = genai.Client(api_key=GEMINI_KEY)

# ==========================================
# MODEL DISCOVERY
# ==========================================

def cari_model():

    logger.info("Hana sedang mencari model Gemini...")

    daftar = []

    try:
        for item in gemini.models.list():

            nama = getattr(item, "name", "") or ""
            actions = getattr(item, "supported_actions", None)

            nama = nama.split("/")[-1]

            if not nama.lower().startswith("gemini"):
                continue

            if "flash" not in nama.lower():
                continue

            if actions:
                actions = [str(a).lower() for a in actions]

                if not any("generatecontent" in a for a in actions):
                    continue

            daftar.append(nama)

        daftar.sort(
            key=lambda n: (
                0 if "flash-lite" in n.lower() else 1,
                1 if "preview" in n.lower() else 0
            )
        )

        if not daftar:
            raise RuntimeError("Model Gemini Flash tidak ditemukan.")

        logger.info("Model tersedia: %s", daftar[:2])

        return daftar[:2]

    except Exception as e:

        logger.warning("Pencarian model gagal: %s", e)

        fallback = os.getenv(
            "GEMINI_MODEL",
            "gemini-2.5-flash"
        )

        logger.info("Menggunakan model cadangan: %s", fallback)

        return [fallback]


# ==========================================
# DISCORD SETUP
# ==========================================

intents = discord.Intents.default()
intents.message_content = True

bot = discord.Client(intents=intents)

history = {}
locks = {}

MODELS = []


# ==========================================
# GEMINI RESPONSE
# ==========================================

async def tanya_gemini(contents):

    for model in MODELS:

        try:

            logger.info("Hana menggunakan model %s", model)

            response = await asyncio.wait_for(
                gemini.aio.models.generate_content(
                    model=model,
                    contents=contents,
                    config=types.GenerateContentConfig(
                        system_instruction=PERSONA,
                        temperature=0.9,
                        max_output_tokens=MAX_OUTPUT,
                    ),
                ),
                timeout=REQUEST_TIMEOUT
            )

            jawaban = response.text

            if jawaban and jawaban.strip():
                return jawaban.strip()

            logger.warning("Jawaban kosong dari %s", model)

        except asyncio.TimeoutError:

            logger.warning("Timeout pada %s", model)

        except Exception as e:

            logger.error(
                "Gemini error %s: %s",
                model,
                e
            )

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
    logger.info("MODEL: %s", ", ".join(MODELS))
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
        or bot.user in msg.mentions
        or isinstance(msg.channel, discord.DMChannel)
    )

    if not dipanggil:
        return

    teks = bersihkan_mention(msg.content)

    if not teks:
        return

    # Riwayat terpisah untuk setiap pengguna
    session_id = (msg.channel.id, msg.author.id)

    lock = locks.setdefault(
        session_id,
        asyncio.Lock()
    )

    async with lock:

        h = history.setdefault(
            session_id,
            []
        )

        pesan_user = types.Content(
            role="user",
            parts=[
                types.Part.from_text(
                    text=(
                        f"Nama pengguna: {msg.author.display_name}\n"
                        f"Pesan: {teks}"
                    )
                )
            ]
        )

        h.append(pesan_user)

        try:

            async with msg.channel.typing():

                jawab = await tanya_gemini(h)

            if jawab is None:

                if h and h[-1] is pesan_user:
                    h.pop()

                await msg.reply(
                    "Aduhh, Hana lagi error sebentar 😭 "
                    "Coba kirim lagi yaa 💗",
                    allowed_mentions=discord.AllowedMentions(
                        replied_user=False
                    )
                )

                return

            h.append(
                types.Content(
                    role="model",
                    parts=[
                        types.Part.from_text(text=jawab)
                    ]
                )
            )

            # Batasi riwayat
            while len(h) > MAX_HISTORY:

                h.pop(0)

                if h and h[0].role == "model":
                    h.pop(0)

            # Kirim jawaban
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

            logger.error("Hana tidak memiliki izin mengirim pesan.")

        except Exception:

            logger.exception("Terjadi kesalahan pada message handler.")

            if h and h[-1] is pesan_user:
                h.pop()


# ==========================================
# MAIN
# ==========================================

async def main():

    global MODELS

    try:

        MODELS = await asyncio.to_thread(cari_model)

        logger.info("Memulai HANA CHAN...")

        async with bot:
            await bot.start(DISCORD_TOKEN)

    finally:

        try:
            await gemini.aio.aclose()
        except Exception:
            pass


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
