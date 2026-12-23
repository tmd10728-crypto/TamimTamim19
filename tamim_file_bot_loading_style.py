# -*- coding: utf-8 -*-
"""
TAMIM FILE BOT - Python 3.10+
Install: pip install -U python-telegram-bot
Run: python tamim_file_bot.py

Add the bot as ADMIN in every force-join channel.
Put your BotFather token in BOT_TOKEN.
"""
import logging
import os
import sqlite3
import asyncio
from datetime import datetime, timezone

from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup,
    ReplyKeyboardMarkup, KeyboardButton
)
from telegram.constants import ChatMemberStatus
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler, MessageHandler,
    ContextTypes, filters
)

BOT_TOKEN = os.getenv("9030626445:AAEKHvE1IEpeDQ-7FRSWah3qNcDRHM4LtlA", "").strip()
ADMIN_IDS = {7517326894, 8732464294}
DB_NAME = "tamim_file_bot.db"

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    level=logging.INFO
)
log = logging.getLogger(__name__)


# ---------------- DATABASE ----------------
def connect():
    return sqlite3.connect(DB_NAME)


def init_db():
    with connect() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS users(
            user_id INTEGER PRIMARY KEY, first_name TEXT, joined_at TEXT)""")
        con.execute("""CREATE TABLE IF NOT EXISTS files(
            file_code TEXT PRIMARY KEY, file_id TEXT NOT NULL,
            file_type TEXT NOT NULL, file_name TEXT, added_by INTEGER,
            added_at TEXT)""")
        con.execute("""CREATE TABLE IF NOT EXISTS channels(
            chat_id TEXT PRIMARY KEY, join_url TEXT NOT NULL, title TEXT)""")


def is_admin(uid):
    return uid in ADMIN_IDS


def save_user(user):
    with connect() as con:
        con.execute(
            "INSERT OR IGNORE INTO users VALUES(?,?,?)",
            (user.id, user.first_name or "User",
             datetime.now(timezone.utc).isoformat())
        )


def add_channel(chat_id, join_url, title):
    with connect() as con:
        con.execute(
            "INSERT OR REPLACE INTO channels VALUES(?,?,?)",
            (str(chat_id), join_url, title or str(chat_id))
        )


def get_channels():
    with connect() as con:
        return con.execute(
            "SELECT chat_id,join_url,title FROM channels ORDER BY title"
        ).fetchall()


def get_channel(chat_id):
    with connect() as con:
        return con.execute(
            "SELECT chat_id,join_url,title FROM channels WHERE chat_id=?",
            (str(chat_id),)
        ).fetchone()


def remove_channel(chat_id):
    with connect() as con:
        cur = con.execute("DELETE FROM channels WHERE chat_id=?", (str(chat_id),))
        return cur.rowcount > 0


def save_file(code, file_id, file_type, name, admin_id):
    with connect() as con:
        con.execute(
            "INSERT OR REPLACE INTO files VALUES(?,?,?,?,?,?)",
            (code, file_id, file_type, name, admin_id,
             datetime.now(timezone.utc).isoformat())
        )


def get_file(code):
    with connect() as con:
        return con.execute(
            "SELECT file_id,file_type,file_name FROM files WHERE file_code=?",
            (code,)
        ).fetchone()


def all_files():
    with connect() as con:
        return con.execute(
            "SELECT file_code,file_name,file_type FROM files ORDER BY added_at DESC"
        ).fetchall()


def delete_file(code):
    with connect() as con:
        cur = con.execute("DELETE FROM files WHERE file_code=?", (code,))
        return cur.rowcount > 0


def get_user_ids():
    with connect() as con:
        return [x[0] for x in con.execute("SELECT user_id FROM users")]


def get_stats():
    with connect() as con:
        users = con.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        files = con.execute("SELECT COUNT(*) FROM files").fetchone()[0]
    return users, files


# ---------------- KEYBOARDS ----------------
def admin_keyboard():
    return ReplyKeyboardMarkup([
        [KeyboardButton("📤 UPLOAD FILE"), KeyboardButton("📁 MY FILE")],
        [KeyboardButton("🗑️ DELETE FILE"), KeyboardButton("📢 BROADCAST")],
        [KeyboardButton("👥 TOTAL USER"), KeyboardButton("🔗 CHANNEL SETTINGS")],
        [KeyboardButton("🔄 RE-VERIFY")]
    ], resize_keyboard=True)


def channel_settings_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("➕ ADD CHANNEL", callback_data="ch_add")],
        [InlineKeyboardButton("✏️ EDIT CHANNEL", callback_data="ch_edit_list")],
        [InlineKeyboardButton("🗑 REMOVE CHANNEL", callback_data="ch_remove_list")],
        [InlineKeyboardButton("👁 VIEW CHANNELS", callback_data="ch_view")],
        [InlineKeyboardButton("⬅️ BACK", callback_data="admin_back")]
    ])


def user_join_keyboard(channels):
    rows = []
    for i, (_, url, title) in enumerate(channels, start=1):
        rows.append([InlineKeyboardButton(f"📢 {title or f'Channel {i}'}", url=url)])
    rows.append([InlineKeyboardButton("✅ VERIFY", callback_data="verify")])
    return InlineKeyboardMarkup(rows)


async def joined_all(uid, context):
    for chat_id, _, _ in get_channels():
        try:
            member = await context.bot.get_chat_member(chat_id, uid)
            if member.status in (ChatMemberStatus.LEFT, ChatMemberStatus.BANNED):
                return False
        except Exception:
            log.exception("Membership check failed for %s", chat_id)
            return False
    return True


# ---------------- FILE DELIVERY ----------------
async def send_file(chat_id, row, context):
    file_id, file_type, file_name = row
    caption = f"✅ {file_name or 'Your file'}"
    methods = {
        "document": context.bot.send_document,
        "video": context.bot.send_video,
        "audio": context.bot.send_audio,
        "photo": context.bot.send_photo,
        "animation": context.bot.send_animation,
        "voice": context.bot.send_voice,
    }
    method = methods.get(file_type)
    if method:
        await method(chat_id, file_id, caption=caption)
    else:
        await context.bot.send_message(chat_id, "এই ফাইল টাইপটি সাপোর্ট করা হয় না।")


async def loading_and_send(chat_id, row, context):
    # Visual loading animation only; percentages are not actual Telegram transfer metrics.
    stages = [
        ("◓ 📡 ᴄᴏɴɴᴇᴄᴛɪɴɢ ᴛᴏ ꜱᴇᴄᴜʀᴇ ᴠᴀᴜʟᴛ…", 19, "🟥"),
        ("◒ 📦 ꜰᴇᴛᴄʜɪɴɢ ʏᴏᴜʀ ꜰɪʟᴇ…", 38, "🟧"),
        ("◑ 🔐 ᴠᴇʀɪꜰʏɪɴɢ ꜰɪʟᴇ…", 57, "🟨"),
        ("◕ 📤 ᴘʀᴇᴘᴀʀɪɴɢ ᴅᴏᴡɴʟᴏᴀᴅ…", 76, "🟩"),
        ("● ✅ ꜰɪʟᴇ ʀᴇᴀᴅʏ!", 100, "🟦"),
    ]

    def make_bar(percent, color):
        filled = max(1, min(10, round(percent / 10)))
        return color * filled + "⬜" * (10 - filled) + f" {percent}%"

    def make_text(label, percent, color):
        return (
            "✦ ʟᴏᴀᴅɪɴɢ ʏᴏᴜʀ ꜰɪʟᴇ ✦\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            "🟠🟡🟢🔵🟣🔴\n\n"
            f"{label}\n"
            f"{make_bar(percent, color)}"
        )

    first_label, first_percent, first_color = stages[0]
    msg = await context.bot.send_message(
        chat_id, make_text(first_label, first_percent, first_color)
    )
    for label, percent, color in stages[1:]:
        await asyncio.sleep(0.75)
        await msg.edit_text(make_text(label, percent, color))

    await asyncio.sleep(0.35)
    await send_file(chat_id, row, context)
    try:
        await msg.delete()
    except Exception:
        pass


# ---------------- USER COMMANDS ----------------
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    save_user(user)

    if context.args:
        code = context.args[0]
        row = get_file(code)
        if not row:
            await update.message.reply_text("❌ ফাইলটি পাওয়া যায়নি।")
            return
        if not await joined_all(user.id, context):
            context.user_data["pending_file"] = code
            await update.message.reply_text(
                "👋 স্বাগতম!\n\nবটটি ব্যবহার করতে নিচের সব চ্যানেলে জয়েন করে Verify করুন।",
                reply_markup=user_join_keyboard(get_channels())
            )
            return
        await loading_and_send(update.effective_chat.id, row, context)
        return

    welcome = (
        "✨━━━━━━━━━━━━━━━━━━━━✨\n"
        f"🎉 স্বাগতম, {user.first_name or 'User'} 🎉\n"
        "✨━━━━━━━━━━━━━━━━━━━━✨\n\n"
        "🤖 TAMIM FILE BOT 📁-এ আপনাকে স্বাগতম।\n\n"
        "📂 আপনার কাঙ্ক্ষিত ফাইল, অ্যাপ ও ডকুমেন্ট পেতে আমাদের সাথেই থাকুন।\n"
        "🔗 ফাইল পেতে আপনার কাছে থাকা নির্দিষ্ট লিংকে ক্লিক করুন।\n\n"
        "🚀 আমাদের সাথে থাকার জন্য ধন্যবাদ!"
    )
    await update.message.reply_text(welcome)


async def admin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    await update.message.reply_text("👑 ADMIN PANEL", reply_markup=admin_keyboard())


# ---------------- CHANNEL SETTINGS ----------------
async def show_channel_settings(message):
    await message.reply_text(
        "⚙️ CHANNEL SETTINGS\n\nএখান থেকে Force Join চ্যানেল যোগ, পরিবর্তন, মুছে ফেলা ও দেখা যাবে।",
        reply_markup=channel_settings_keyboard()
    )


async def begin_add_channel(message, context):
    context.user_data["channel_state"] = "add_id"
    await message.reply_text(
        "➕ Channel-এর @username অথবা numeric Chat ID পাঠান।\n\n"
        "উদাহরণ: @mychannel\nPrivate channel হলে Bot-কে Admin করে -100 দিয়ে শুরু Chat ID দিন।"
    )


async def channel_callbacks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = q.from_user.id
    action = q.data

    if action == "verify":
        if await joined_all(uid, context):
            code = context.user_data.pop("pending_file", None)
            await q.message.reply_text("✅ Verification Successful!")
            if code:
                row = get_file(code)
                if row:
                    await loading_and_send(q.message.chat_id, row, context)
        else:
            await q.message.reply_text(
                "❌ সব চ্যানেলে জয়েন হয়নি। Join করে আবার Verify করুন।",
                reply_markup=user_join_keyboard(get_channels())
            )
        return

    if not is_admin(uid):
        await q.answer("শুধু Admin ব্যবহার করতে পারবেন।", show_alert=True)
        return

    if action == "admin_back":
        await q.message.reply_text("👑 ADMIN PANEL", reply_markup=admin_keyboard())
    elif action == "ch_add":
        await begin_add_channel(q.message, context)
    elif action == "ch_view":
        channels = get_channels()
        if not channels:
            await q.message.reply_text("এখনো কোনো Channel যোগ করা হয়নি।")
        else:
            lines = [f"{i}. {title}\nID: {chat_id}\nLink: {url}"
                     for i, (chat_id, url, title) in enumerate(channels, 1)]
            await q.message.reply_text("📋 SAVED CHANNELS\n\n" + "\n\n".join(lines))
        await show_channel_settings(q.message)
    elif action in ("ch_edit_list", "ch_remove_list"):
        channels = get_channels()
        if not channels:
            await q.message.reply_text("আগে একটি Channel যোগ করুন।")
            return
        buttons = []
        for chat_id, _, title in channels:
            prefix = "edit:" if action == "ch_edit_list" else "remove:"
            buttons.append([InlineKeyboardButton(title, callback_data=prefix + chat_id)])
        buttons.append([InlineKeyboardButton("⬅️ Back", callback_data="ch_back")])
        await q.message.reply_text("যে Channel-টি বেছে নেবেন:", reply_markup=InlineKeyboardMarkup(buttons))
    elif action == "ch_back":
        await show_channel_settings(q.message)
    elif action.startswith("edit:"):
        chat_id = action.split(":", 1)[1]
        context.user_data["edit_channel_id"] = chat_id
        context.user_data["channel_state"] = "edit_url"
        await q.message.reply_text("নতুন Join Link পাঠান (https://t.me/...)")
    elif action.startswith("remove:"):
        chat_id = action.split(":", 1)[1]
        ok = remove_channel(chat_id)
        await q.message.reply_text("✅ Channel মুছে ফেলা হয়েছে।" if ok else "❌ Channel পাওয়া যায়নি।")
        await show_channel_settings(q.message)


# ---------------- ADMIN TEXT / MEDIA ----------------
async def admin_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    uid = update.effective_user.id
    text = (msg.text or "").strip()

    if not is_admin(uid):
        return

    state = context.user_data.get("channel_state")
    if state == "add_id":
        context.user_data["new_channel_id"] = text
        context.user_data["channel_state"] = "add_url"
        await msg.reply_text("এখন চ্যানেলের Join Link পাঠান (https://t.me/...)")
        return

    if state == "add_url":
        chat_id = context.user_data.pop("new_channel_id", "")
        context.user_data.pop("channel_state", None)
        if not text.startswith("https://t.me/"):
            await msg.reply_text("❌ সঠিক https://t.me/ Join Link দিন।")
            return
        try:
            chat = await context.bot.get_chat(chat_id)
            # Check bot can access the channel; membership check needs bot admin.
            bot_member = await context.bot.get_chat_member(chat.id, context.bot.id)
            if bot_member.status not in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.OWNER):
                await msg.reply_text("❌ আগে Bot-কে ওই Channel-এর Admin করুন, তারপর আবার Add করুন।")
                return
            add_channel(str(chat.id), text, chat.title or str(chat.id))
            await msg.reply_text(f"✅ Channel Added: {chat.title}")
        except Exception:
            log.exception("Could not add channel")
            await msg.reply_text(
                "❌ Channel যোগ হয়নি। @username/Chat ID ঠিক আছে কি না দেখুন এবং Bot-কে Channel Admin করুন।"
            )
        await show_channel_settings(msg)
        return

    if state == "edit_url":
        chat_id = context.user_data.pop("edit_channel_id", None)
        context.user_data.pop("channel_state", None)
        if not text.startswith("https://t.me/"):
            await msg.reply_text("❌ সঠিক https://t.me/ Link দিন।")
            return
        old = get_channel(chat_id)
        if old:
            add_channel(old[0], text, old[2])
            await msg.reply_text("✅ Channel Link আপডেট হয়েছে।")
        else:
            await msg.reply_text("❌ Channel পাওয়া যায়নি।")
        await show_channel_settings(msg)
        return

    if text == "🔗 CHANNEL SETTINGS":
        await show_channel_settings(msg)
    elif text == "📤 UPLOAD FILE":
        context.user_data["admin_action"] = "upload"
        await msg.reply_text("যে ফাইলটি যোগ করতে চান সেটি পাঠান।")
    elif text == "📁 MY FILE":
        rows = all_files()
        if not rows:
            await msg.reply_text("এখনো কোনো ফাইল যোগ করা হয়নি।")
        else:
            await msg.reply_text("📁 MY FILES\n\n" + "\n".join(
                f"• {c} — {name or kind}" for c, name, kind in rows[:50]
            ))
    elif text == "🗑️ DELETE FILE":
        context.user_data["admin_action"] = "delete"
        await msg.reply_text("যে File Code মুছবেন সেটি পাঠান।")
    elif text == "👥 TOTAL USER":
        users, files = get_stats()
        await msg.reply_text(f"👥 মোট User: {users}\n📁 মোট File: {files}")
    elif text == "📢 BROADCAST":
        context.user_data["admin_action"] = "broadcast"
        await msg.reply_text("Broadcast message পাঠান।")
    elif text == "🔄 RE-VERIFY":
        await msg.reply_text("✅ এখন থেকে File Link খোলার সময় সব Channel আবার যাচাই হবে।")

    action = context.user_data.get("admin_action")
    if action == "delete" and text != "🗑️ DELETE FILE":
        context.user_data.pop("admin_action", None)
        await msg.reply_text("✅ File মুছে ফেলা হয়েছে।" if delete_file(text) else "❌ File Code পাওয়া যায়নি।")
    elif action == "broadcast" and text != "📢 BROADCAST":
        context.user_data.pop("admin_action", None)
        sent = failed = 0
        for user_id in get_user_ids():
            try:
                await context.bot.send_message(user_id, text)
                sent += 1
            except Exception:
                failed += 1
        await msg.reply_text(f"📢 Broadcast শেষ\n✅ Sent: {sent}\n❌ Failed: {failed}")


async def admin_media(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not is_admin(uid) or context.user_data.get("admin_action") != "upload":
        return
    msg = update.effective_message
    file_id = file_type = file_name = None

    if msg.document:
        file_id, file_type, file_name = msg.document.file_id, "document", msg.document.file_name
    elif msg.video:
        file_id, file_type, file_name = msg.video.file_id, "video", msg.video.file_name or "Video"
    elif msg.audio:
        file_id, file_type, file_name = msg.audio.file_id, "audio", msg.audio.file_name or "Audio"
    elif msg.photo:
        file_id, file_type, file_name = msg.photo[-1].file_id, "photo", "Photo"
    elif msg.animation:
        file_id, file_type, file_name = msg.animation.file_id, "animation", "Animation"
    elif msg.voice:
        file_id, file_type, file_name = msg.voice.file_id, "voice", "Voice"

    if not file_id:
        await msg.reply_text("Document/Video/Audio/Photo পাঠান।")
        return

    code = str(int(datetime.now(timezone.utc).timestamp()))[-8:]
    save_file(code, file_id, file_type, file_name, uid)
    context.user_data.pop("admin_action", None)
    me = await context.bot.get_me()
    link = f"https://t.me/{me.username}?start={code}"
    await msg.reply_text(
        f"✅ FILE UPLOADED\n\nName: {file_name}\nFile Code: {code}\n\nLink:\n{link}"
    )


async def unknown_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_message:
        await update.effective_message.reply_text("কমান্ড বুঝতে পারিনি। /start লিখুন।")


def main():
    if not BOT_TOKEN:
        raise SystemExit("GitHub Secrets-এ BOT_TOKEN নামে BotFather token সেট করুন।")
    init_db()
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin_command))
    app.add_handler(CallbackQueryHandler(channel_callbacks))
    app.add_handler(MessageHandler(
        filters.Document.ALL | filters.VIDEO | filters.AUDIO |
        filters.PHOTO | filters.ANIMATION | filters.VOICE,
        admin_media
    ))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, admin_text))
    app.add_handler(MessageHandler(filters.COMMAND, unknown_command))
    print("TAMIM FILE BOT is running...")
    app.run_polling()


if __name__ == "__main__":
    main()
