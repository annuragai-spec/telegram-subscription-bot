import sqlite3
import random
import string
import time
import asyncio
from telegram import Update
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters
)

# ================= CONFIG =================

BOT_TOKEN =  "8308486223:AAG869uMu06Oy5-3iHeIQ2wvWEbU1FBXGR0"
ADMIN_ID = 5507710687
GROUP_ID = -1003551265743

ADMIN_CONTACT = "https://t.me/Bloodyego99"
BOT_LINK = "https://t.me/SiaSiaaa_bot"

CODE_EXPIRY_SECONDS = 2 * 24 * 60 * 60   # 2 days
INVITE_EXPIRY_SECONDS = 24 * 60 * 60     # 1 day

# =========================================


def init_db():
    conn = sqlite3.connect("bot.db")
    cursor = conn.cursor()

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS codes (
        code TEXT PRIMARY KEY,
        days INTEGER,
        used INTEGER,
        created_at INTEGER
    )
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS members (
        user_id INTEGER PRIMARY KEY,
        expires_at INTEGER,
        total_seconds INTEGER,
        active INTEGER,
        r15 INTEGER,
        r10 INTEGER,
        r5 INTEGER
    )
    """)

    conn.commit()
    conn.close()


def generate_code_text(length=6):
    return ''.join(random.choices(string.ascii_uppercase + string.digits, k=length))


# ================= BOT COMMANDS =================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "✅ Welcome!\n\nPlease enter your access code."
    )


async def generate(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return

    if not context.args:
        await update.message.reply_text("Usage: /generate <days>")
        return

    try:
        days = int(context.args[0])
    except ValueError:
        await update.message.reply_text("❌ Days must be a number.")
        return

    code = generate_code_text()
    now = int(time.time())

    conn = sqlite3.connect("bot.db")
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO codes VALUES (?, ?, 0, ?)",
        (code, days, now)
    )
    conn.commit()
    conn.close()

    await update.message.reply_text(
        f"✅ Code generated!\n\n"
        f"🔑 CODE: {code}\n"
        f"⏳ ACCESS DAYS: {days}\n"
        f"⚠️ Code expires automatically in 2 days if unused."
    )


async def handle_code(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    code_text = update.message.text.strip().upper()
    now = int(time.time())

    conn = sqlite3.connect("bot.db")
    cursor = conn.cursor()

    cursor.execute(
        "SELECT days, used, created_at FROM codes WHERE code = ?",
        (code_text,)
    )
    row = cursor.fetchone()

    if not row:
        await update.message.reply_text("❌ Invalid code.")
        conn.close()
        return

    days, used, created_at = row

    if used == 1 or now - created_at > CODE_EXPIRY_SECONDS:
        await update.message.reply_text("❌ Code expired or already used.")
        conn.close()
        return

    cursor.execute(
        "UPDATE codes SET used = 1 WHERE code = ?",
        (code_text,)
    )

    add_seconds = days * 86400

    cursor.execute(
        "SELECT expires_at FROM members WHERE user_id = ? AND active = 1",
        (user_id,)
    )
    member = cursor.fetchone()

    if member:
        new_expiry = member[0] + add_seconds
        cursor.execute(
            "UPDATE members SET expires_at=?, r15=0, r10=0, r5=0 WHERE user_id=?",
            (new_expiry, user_id)
        )
    else:
        new_expiry = now + add_seconds
        cursor.execute(
            "INSERT OR REPLACE INTO members VALUES (?, ?, ?, 1, 0, 0, 0)",
            (user_id, new_expiry, add_seconds)
        )

    conn.commit()
    conn.close()

    invite = await context.bot.create_chat_invite_link(
        chat_id=GROUP_ID,
        member_limit=1,
        expire_date=now + INVITE_EXPIRY_SECONDS
    )

    await update.message.reply_text(
        f"✅ Code accepted!\n"
        f"🎉 Access granted for {days} days.\n\n"
        f"⚠️ IMPORTANT:\n"
        f"• Invite link works for ONLY 1 user\n"
        f"• Invite link expires in 24 hours\n\n"
        f"👉 Join now:\n{invite.invite_link}"
    )


# ================= ADMIN CHECK COMMAND =================

async def check_user(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return

    if update.message.reply_to_message:
        target_id = update.message.reply_to_message.from_user.id
    elif context.args:
        try:
            target_id = int(context.args[0])
        except ValueError:
            await update.message.reply_text("❌ Invalid user ID.")
            return
    else:
        await update.message.reply_text("❌ Reply to a user or use /check <user_id>")
        return

    conn = sqlite3.connect("bot.db")
    cursor = conn.cursor()
    cursor.execute(
        "SELECT expires_at, active FROM members WHERE user_id = ?",
        (target_id,)
    )
    row = cursor.fetchone()
    conn.close()

    if not row:
        await update.message.reply_text("❌ User not found.")
        return

    expires_at, active = row
    now = int(time.time())

    if active == 0 or expires_at <= now:
        await update.message.reply_text(
            f"👤 User ID: {target_id}\n❌ Status: EXPIRED"
        )
        return

    remaining = expires_at - now
    days = remaining // 86400
    hours = (remaining % 86400) // 3600

    expiry_time = time.strftime(
        "%d %b %Y, %H:%M",
        time.localtime(expires_at)
    )

    await update.message.reply_text(
        f"👤 User ID: {target_id}\n"
        f"✅ Status: ACTIVE\n"
        f"⏳ Time left: {days} days {hours} hours\n"
        f"📅 Expires at: {expiry_time}"
    )


# ================= BACKGROUND WATCHER =================

async def member_watcher(app):
    while True:
        now = int(time.time())
        conn = sqlite3.connect("bot.db")
        cursor = conn.cursor()

        cursor.execute(
            "SELECT user_id, expires_at, total_seconds, r15, r10, r5 "
            "FROM members WHERE active = 1"
        )
        rows = cursor.fetchall()

        for user_id, expires_at, total, r15, r10, r5 in rows:
            remaining = expires_at - now
            percent = remaining / total if total > 0 else 0

            if percent <= 0:
                try:
                    await app.bot.ban_chat_member(GROUP_ID, user_id)
                except:
                    pass

                await app.bot.send_message(
                    user_id,
                    f"✅ Thank you for being with us 🙏\n\n"
                    f"⏳ Your access validity has expired.\n\n"
                    f"📩 For new code contact admin:\n{ADMIN_CONTACT}\n\n"
                    f"👉 Enter new code here:\n{BOT_LINK}"
                )

                cursor.execute(
                    "UPDATE members SET active = 0 WHERE user_id = ?",
                    (user_id,)
                )

            elif percent <= 0.05 and r5 == 0:
                await app.bot.send_message(
                    user_id,
                    f"🚨 Final reminder (5% left)\n\n"
                    f"🔁 Increase validity by entering new code.\n"
                    f"📩 Contact admin:\n{ADMIN_CONTACT}"
                )
                cursor.execute(
                    "UPDATE members SET r5 = 1 WHERE user_id = ?",
                    (user_id,)
                )

            elif percent <= 0.10 and r10 == 0:
                await app.bot.send_message(
                    user_id,
                    f"⚠️ Reminder (10% left)\n\n"
                    f"🔁 Increase validity by entering new code.\n"
                    f"📩 Contact admin:\n{ADMIN_CONTACT}"
                )
                cursor.execute(
                    "UPDATE members SET r10 = 1 WHERE user_id = ?",
                    (user_id,)
                )

            elif percent <= 0.15 and r15 == 0:
                await app.bot.send_message(
                    user_id,
                    f"⚠️ Reminder (15% left)\n\n"
                    f"🔁 Increase validity by entering new code.\n"
                    f"📩 Contact admin:\n{ADMIN_CONTACT}"
                )
                cursor.execute(
                    "UPDATE members SET r15 = 1 WHERE user_id = ?",
                    (user_id,)
                )

        conn.commit()
        conn.close()
        await asyncio.sleep(300)  # every 5 minutes


async def post_init(app):
    asyncio.create_task(member_watcher(app))


# ================= MAIN =================

def main():
    init_db()

    app = ApplicationBuilder().token(BOT_TOKEN).post_init(post_init).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("generate", generate))
    app.add_handler(CommandHandler("check", check_user))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_code))

    print("🤖 Bot is running...")
    app.run_polling()


if __name__ == "__main__":
    main()
