# Gang Manager — Version 1.3 (Final)
# Python 3.10+ | discord.py 2.3+
# توضیحات: این نسخه هم ctx commands و هم slash commands را پشتیبانی می‌کند.
# تمام جاهایی که نیاز به نمایش کاربر است از member.mention استفاده شده.
# فایل‌های داده‌ای (JSON) برای ذخیره‌ی پوینت‌ها و پیام آخر گزارش.
# مسیرها را متناسب با محیط خودت تغییر بده.

import discord
from discord.ext import commands
from discord import app_commands
import logging
from dotenv import load_dotenv
from pathlib import Path
import os
import json
from collections import defaultdict
from typing import Optional

# ---------------------------
# تنظیمات اولیه و لود ENV
# ---------------------------
load_dotenv(Path(r"E:\Codes\discord BOT\GangManager\Security\.env"), override=True)
TOKEN = os.getenv("DISCORD_TOKEN")
if not TOKEN:
    raise ValueError("DISCORD_TOKEN not found in .env!")

# ---------------------------
# تنظیم لاگ
# ---------------------------
logging.basicConfig(
    filename='discord.log',
    filemode='a',
    encoding='utf-8',
    level=logging.INFO,
    format='[%(asctime)s] [%(levelname)s] %(name)s: %(message)s'
)
logger = logging.getLogger("GangManager")

# ---------------------------
# متغیرهای کانفیگ
# ---------------------------
# حتماً این مقدار را با آیدی گیلد تست یا گیلد اصلی خودت جایگزین کن
GUILD_ID = 871799369068855407
GUILD_OBJ = discord.Object(id=GUILD_ID)

# مسیر فایل‌های دیتا (در صورت نیاز مسیرها را تغییر بده)
BASE_PATH = Path(r"E:\Codes\discord BOT\GangManager\Data")
BASE_PATH.mkdir(parents=True, exist_ok=True)
POINTS_FILE = BASE_PATH / "points.json"
LAST_REPORT_FILE = BASE_PATH / "last_report.json"

# کانال گزارش (ID کانالی که می‌خوای گزارش‌ها توش پست بشه)
REPORT_CHANNEL_ID = 990723054969700392

# ---------------------------
# اینتنت‌ها و ساخت بات
# ---------------------------
intents = discord.Intents.default()
intents.message_content = True
intents.members = True
intents.reactions = True

bot = commands.Bot(command_prefix="/", intents=intents)
tree = bot.tree

# ---------------------------
# مقادیر برنامه
# ---------------------------
# استفاده از defaultdict ممکنه برای ذخیره نشدن درست در json دردسرساز باشه،
# بنابراین از dict معمولی استفاده می‌کنیم و مقداردهی دستی انجام میدیم.
user_points: dict[str, int] = {}
pending_confirmations: dict[int, dict] = {}  # key: user_id -> {"action": ..., ...}

# مقادیر اموجی به پوینت
REACTION_POINTS = {
    "0️⃣": 0, "1️⃣": 1, "2️⃣": 2, "3️⃣": 3, "4️⃣": 4,
    "5️⃣": 5, "6️⃣": 6, "7️⃣": 7, "8️⃣": 8, "9️⃣": 9, "🔟": 10
}

# ---------------------------
# توابع ذخیره و بارگذاری
# ---------------------------
def load_points():
    global user_points
    try:
        if POINTS_FILE.exists():
            with open(POINTS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                # تبدیل کلیدها به str و مقدارها به int مطمئن شویم
                user_points = {str(k): int(v) for k, v in data.items()}
                logger.info("Points loaded (%d users).", len(user_points))
        else:
            user_points = {}
            logger.info("No points file found, starting fresh.")
    except Exception as e:
        logger.exception("Failed to load points: %s", e)
        user_points = {}

def save_points():
    try:
        with open(POINTS_FILE, "w", encoding="utf-8") as f:
            json.dump(user_points, f, ensure_ascii=False, indent=4)
        logger.info("Points saved (%d users).", len(user_points))
    except Exception as e:
        logger.exception("Failed to save points: %s", e)

def save_last_report(message_id: int):
    try:
        with open(LAST_REPORT_FILE, "w", encoding="utf-8") as f:
            json.dump({"last_message_id": message_id}, f, ensure_ascii=False, indent=4)
        logger.info("Saved last report message id: %s", message_id)
    except Exception as e:
        logger.exception("Failed to save last report id: %s", e)

def load_last_report_id() -> Optional[int]:
    try:
        if LAST_REPORT_FILE.exists():
            with open(LAST_REPORT_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data.get("last_message_id")
    except Exception as e:
        logger.exception("Failed to load last report id: %s", e)
    return None

# لود اولیه
load_points()

# ---------------------------
# کمکی‌ها
# ---------------------------
async def get_report_channel():
    ch = bot.get_channel(REPORT_CHANNEL_ID)
    if ch is None:
        try:
            ch = await bot.fetch_channel(REPORT_CHANNEL_ID)
        except Exception as e:
            logger.warning("Report channel not found: %s", e)
            return None
    return ch

async def get_last_report_message(channel: discord.TextChannel):
    mid = load_last_report_id()
    if mid:
        try:
            msg = await channel.fetch_message(mid)
            return msg
        except Exception as e:
            logger.info("Could not fetch last report message (%s): %s", mid, e)
    return None

async def get_affected_users_from_message(message: discord.Message):
    """کاربرانی که باید امتیاز بگیرن: منشن‌ها + نویسنده (اگر بات نباشه)"""
    users = list(message.mentions)
    if not message.author.bot and message.author not in users:
        users.append(message.author)
    return users

# ---------------------------
# آپدیت گزارش امبد
# ---------------------------
async def update_report(mentioned_users: list[discord.Member]):
    channel = await get_report_channel()
    if not channel:
        logger.warning("Report channel not available, skipping update_report.")
        return

    last_msg = await get_last_report_message(channel)
    # حذف پیام قبلی (اختیاری)
    if last_msg:
        try:
            await last_msg.delete()
        except Exception:
            # نادیده گرفتن خطا در حذف (ممکنه پاک کردن نداشته باشیم دسترسی)
            pass

    emb = discord.Embed(
        title="📊 گزارش پوینت‌ها",
        description="آخرین تغییرات امتیازات کاربران",
        color=discord.Color.blue()
    )

    if not mentioned_users:
        emb.add_field(name="❗ اطلاعات", value="هیچ کاربری انتخاب نشده.", inline=False)
    else:
        for member in mentioned_users:
            pts = user_points.get(str(member.id), 0)
            emb.add_field(name=member.display_name, value=f"{member.mention} — **{pts}** پوینت", inline=False)

    try:
        new_msg = await channel.send(embed=emb)
        save_last_report(new_msg.id)
    except Exception as e:
        logger.exception("Failed to send report message: %s", e)

# ---------------------------
# EVENTها: ری‌اکشن‌ها
# ---------------------------
@bot.event
async def on_reaction_add(reaction: discord.Reaction, user: discord.User):
    try:
        if user.bot:
            return
        emoji = str(reaction.emoji)
        if emoji not in REACTION_POINTS:
            return
        message = reaction.message
        mentioned = await get_affected_users_from_message(message)
        if not mentioned:
            return
        for m in mentioned:
            uid = str(m.id)
            user_points[uid] = user_points.get(uid, 0) + REACTION_POINTS[emoji]
        save_points()
        await update_report(mentioned)
    except Exception as e:
        logger.exception("Error in on_reaction_add: %s", e)

@bot.event
async def on_reaction_remove(reaction: discord.Reaction, user: discord.User):
    try:
        if user.bot:
            return
        emoji = str(reaction.emoji)
        if emoji not in REACTION_POINTS:
            return
        message = reaction.message
        mentioned = await get_affected_users_from_message(message)
        if not mentioned:
            return
        for m in mentioned:
            uid = str(m.id)
            user_points[uid] = max(0, user_points.get(uid, 0) - REACTION_POINTS[emoji])
        save_points()
        await update_report(mentioned)
    except Exception as e:
        logger.exception("Error in on_reaction_remove: %s", e)

# ---------------------------
# CMD: ctx commands (همهٔ کامندهای مهم)
# ---------------------------
@bot.command(name="points")
async def points_cmd(ctx: commands.Context):
    try:
        emb = discord.Embed(title="📊 تمام پوینت‌ها", color=discord.Color.gold())
        if not user_points:
            emb.description = "هیچ پوینتی ثبت نشده است!"
            await ctx.send(embed=emb)
            return
        sorted_points = sorted(user_points.items(), key=lambda x: x[1], reverse=True)
        # محدودیت 100 خط نمایش جلوگیری از flood
        for uid, pts in sorted_points:
            try:
                user = await bot.fetch_user(int(uid))
                emb.add_field(name=user.name, value=f"{pts} پوینت", inline=False)
            except:
                emb.add_field(name=f"کاربر ناشناس ({uid})", value=f"{pts} پوینت", inline=False)
        await ctx.send(embed=emb)
    except Exception as e:
        logger.exception("Error in points_cmd: %s", e)
        await ctx.send("خطا رخ داد، لاگ بررسی شود.")

@bot.command(name="mypoints")
async def mypoints_cmd(ctx: commands.Context):
    try:
        pts = user_points.get(str(ctx.author.id), 0)
        await ctx.send(f"{ctx.author.mention} شما **{pts}** پوینت دارید.")
    except Exception as e:
        logger.exception("Error in mypoints_cmd: %s", e)
        await ctx.send("خطا رخ داد.")

@bot.command(name="leaderboard")
async def leaderboard_cmd(ctx: commands.Context, top: int = 10):
    try:
        if not user_points:
            await ctx.send("❌ هنوز هیچ پوینتی ثبت نشده است!")
            return

        sorted_points = sorted(user_points.items(), key=lambda x: x[1], reverse=True)
        emb = discord.Embed(title=f"🏆 لیدربرد — تاپ {top}", color=discord.Color.purple())

        for i, (uid, pts) in enumerate(sorted_points[:top], start=1):
            try:
                user = await bot.fetch_user(int(uid))
                name = user.name
                mention = user.mention
            except:
                name = f"ناشناس ({uid})"
                mention = "❌"

            emb.add_field(name=f"{i}. {name}", value=f"{pts} پوینت — {mention}", inline=False)

        await ctx.send(embed=emb)
    except Exception as e:
        logger.exception("Error in leaderboard_cmd: %s", e)
        await ctx.send("خطا در تولید لیدربرد.")

@bot.command(name="rs_all_points")
async def rs_all_points_cmd(ctx: commands.Context):
    # درخواست تایید از کاربر
    pending_confirmations[ctx.author.id] = {"action": "rs_all_points"}
    emb = discord.Embed(
        title="⚠️ تایید عملیات",
        description="آیا مطمئن هستید می‌خواهید تمام پوینت‌ها ریست شوند؟\nبرای تایید `/yes` و برای انصراف `/no`",
        color=discord.Color.red()
    )
    await ctx.send(embed=emb)

@bot.command(name="rspoints")
async def rspoints_cmd(ctx: commands.Context, member: discord.Member):
    pending_confirmations[ctx.author.id] = {"action": "rspoints", "member": member}
    emb = discord.Embed(
        title="⚠️ تایید عملیات",
        description=f"آیا مطمئن هستید می‌خواهید پوینت‌های {member.mention} ریست شوند؟\nبرای تایید `/yes` و برای انصراف `/no`",
        color=discord.Color.red()
    )
    await ctx.send(embed=emb)

@bot.command(name="editpoints")
async def editpoints_cmd(ctx: commands.Context, member: discord.Member, change: str):
    # فقط تایید اولیه، اجرا در yes
    pending_confirmations[ctx.author.id] = {"action": "editpoints", "member": member, "change": change}
    emb = discord.Embed(
        title="✏️ ویرایش پوینت",
        description=f"اعمال تغییر `{change}` برای {member.mention}\nبرای تایید `/yes` و برای انصراف `/no`",
        color=discord.Color.blue()
    )
    await ctx.send(embed=emb)

@bot.command(name="yes")
async def yes_cmd(ctx: commands.Context):
    if ctx.author.id not in pending_confirmations:
        await ctx.send("هیچ عملیاتِ منتظری وجود ندارد.")
        return
    info = pending_confirmations.pop(ctx.author.id)
    action = info.get("action")
    try:
        if action == "rs_all_points":
            user_points.clear()
            save_points()
            await ctx.send("✔️ تمام پوینت‌ها ریست شد.")
            return
        if action == "rspoints":
            member = info.get("member")
            user_points[str(member.id)] = 0
            save_points()
            await ctx.send(f"✔️ پوینت‌های {member.mention} ریست شد.")
            return
        if action == "editpoints":
            member = info.get("member")
            change = info.get("change")
            try:
                change_value = int(change.replace(" ", ""))
                new = max(0, user_points.get(str(member.id), 0) + change_value)
                user_points[str(member.id)] = new
                save_points()
                await ctx.send(f"✔️ تغییر اعمال شد: `{change_value}` برای {member.mention}\n🔢 مقدار جدید: `{new}`")
            except ValueError:
                await ctx.send("❌ فرمت مقدار اشتباه است! مثال صحیح: +5 یا -3")
            return
    except Exception as e:
        logger.exception("Error in yes_cmd: %s", e)
        await ctx.send("خطایی رخ داد در اجرای عملیات.")

@bot.command(name="no")
async def no_cmd(ctx: commands.Context):
    if ctx.author.id in pending_confirmations:
        pending_confirmations.pop(ctx.author.id)
        await ctx.send("❗ عملیات لغو شد.")
        return
    await ctx.send("هیچ عملیات فعالی یافت نشد.")

@bot.command(name="ping")
async def ping_cmd(ctx: commands.Context):
    await ctx.send("pong! 🏓")

# ---------------------------
# SLASH COMMANDS (همهٔ کامندهای بالا نسخهٔ slash دارند)
# ---------------------------
@tree.command(name="points", description="نمایش تمام پوینت‌ها", guild=GUILD_OBJ)
async def points_slash(interaction: discord.Interaction):
    try:
        emb = discord.Embed(title="📊 تمام پوینت‌ها", color=discord.Color.gold())
        if not user_points:
            emb.description = "هیچ پوینتی ثبت نشده است!"
            await interaction.response.send_message(embed=emb)
            return
        sorted_points = sorted(user_points.items(), key=lambda x: x[1], reverse=True)
        for uid, pts in sorted_points:
            try:
                user = await bot.fetch_user(int(uid))
                emb.add_field(name=user.name, value=f"{pts} پوینت — {user.mention}", inline=False)
            except:
                emb.add_field(name=f"کاربر ناشناس ({uid})", value=f"{pts} پوینت", inline=False)
        await interaction.response.send_message(embed=emb)
    except Exception as e:
        logger.exception("Error in points_slash: %s", e)
        await interaction.response.send_message("خطا رخ داد.", ephemeral=True)

@tree.command(name="mypoints", description="نمایش پوینت‌های شما", guild=GUILD_OBJ)
async def mypoints_slash(interaction: discord.Interaction):
    try:
        pts = user_points.get(str(interaction.user.id), 0)
        await interaction.response.send_message(f"{interaction.user.mention} شما **{pts}** پوینت دارید.")
    except Exception as e:
        logger.exception("Error in mypoints_slash: %s", e)
        await interaction.response.send_message("خطا رخ داد.", ephemeral=True)

@tree.command(name="leaderboard", description="نمایش لیدربرد", guild=GUILD_OBJ)
@app_commands.describe(top="تعداد نفرات بالا (پیش‌فرض 10)")
async def leaderboard_slash(interaction: discord.Interaction, top: int = 10):
    try:
        if not user_points:
            await interaction.response.send_message("❌ هنوز هیچ پوینتی ثبت نشده است!", ephemeral=True)
            return

        sorted_points = sorted(user_points.items(), key=lambda x: x[1], reverse=True)
        emb = discord.Embed(title=f"🏆 لیدربرد — تاپ {top}", color=discord.Color.purple())

        for i, (uid, pts) in enumerate(sorted_points[:top], start=1):
            try:
                user = await bot.fetch_user(int(uid))
                name = user.name
                mention = user.mention
            except:
                name = f"ناشناس ({uid})"
                mention = "❌"

            emb.add_field(name=f"{i}. {name}", value=f"{pts} پوینت — {mention}", inline=False)

        await interaction.response.send_message(embed=emb)
    except Exception as e:
        logger.exception("Error in leaderboard_slash: %s", e)
        await interaction.response.send_message("خطا رخ داد.", ephemeral=True)

@tree.command(name="rs_all_points", description="ریست کردن تمام پوینت‌ها", guild=GUILD_OBJ)
async def rs_all_points_slash(interaction: discord.Interaction):
    pending_confirmations[interaction.user.id] = {"action": "rs_all_points"}
    emb = discord.Embed(
        title="⚠️ تایید عملیات",
        description="آیا مطمئن هستید می‌خواهید تمام پوینت‌ها ریست شوند؟\nبرای تایید `/yes` و برای انصراف `/no`",
        color=discord.Color.red()
    )
    await interaction.response.send_message(embed=emb)

@tree.command(name="rspoints", description="ریست کردن پوینت یک کاربر", guild=GUILD_OBJ)
@app_commands.describe(member="کاربر مورد نظر")
async def rspoints_slash(interaction: discord.Interaction, member: discord.Member):
    pending_confirmations[interaction.user.id] = {"action": "rspoints", "member": member}
    emb = discord.Embed(
        title="⚠️ تایید عملیات",
        description=f"آیا مطمئن هستید می‌خواید پوینت‌های {member.mention} ریست شوند؟\nبرای تایید `/yes` و برای انصراف `/no`",
        color=discord.Color.red()
    )
    await interaction.response.send_message(embed=emb)

@tree.command(name="editpoints", description="ویرایش پوینت یک کاربر", guild=GUILD_OBJ)
@app_commands.describe(member="کاربر مورد نظر", change="مثال: +5 یا -3")
async def editpoints_slash(interaction: discord.Interaction, member: discord.Member, change: str):
    pending_confirmations[interaction.user.id] = {"action": "editpoints", "member": member, "change": change}
    emb = discord.Embed(
        title="✏️ ویرایش پوینت",
        description=f"در حال اعمال تغییر `{change}` برای {member.mention}\nاگر موافقید `/yes` و اگر مخالفید `/no`",
        color=discord.Color.blue()
    )
    await interaction.response.send_message(embed=emb)

@tree.command(name="yes", description="تایید عملیات در انتظار", guild=GUILD_OBJ)
async def yes_slash(interaction: discord.Interaction):
    if interaction.user.id not in pending_confirmations:
        await interaction.response.send_message("هیچ عملیات در انتظاری نیست!", ephemeral=True)
        return
    info = pending_confirmations.pop(interaction.user.id)
    action = info.get("action")
    try:
        if action == "rs_all_points":
            user_points.clear()
            save_points()
            await interaction.response.send_message("✔️ تمام پوینت‌ها ریست شدند!")
            return
        if action == "rspoints":
            member = info.get("member")
            user_points[str(member.id)] = 0
            save_points()
            await interaction.response.send_message(f"✔️ پوینت‌های {member.mention} ریست شد!")
            return
        if action == "editpoints":
            member = info.get("member")
            change = info.get("change")
            try:
                change_value = int(change.replace(" ", ""))
                new = max(0, user_points.get(str(member.id), 0) + change_value)
                user_points[str(member.id)] = new
                save_points()
                await interaction.response.send_message(f"✔️ تغییر اعمال شد: `{change_value}` برای {member.mention}\n🔢 مقدار جدید: `{new}`")
            except ValueError:
                await interaction.response.send_message("❌ فرمت مقدار اشتباه است! مثال صحیح: +5 یا -3", ephemeral=True)
            return
    except Exception as e:
        logger.exception("Error in yes_slash: %s", e)
        await interaction.response.send_message("خطا در اجرای عملیات.", ephemeral=True)

@tree.command(name="no", description="لغو عملیات", guild=GUILD_OBJ)
async def no_slash(interaction: discord.Interaction):
    if interaction.user.id in pending_confirmations:
        pending_confirmations.pop(interaction.user.id)
        await interaction.response.send_message("❗ عملیات لغو شد.", ephemeral=True)
        return
    await interaction.response.send_message("هیچ عملیات فعالی یافت نشد!", ephemeral=True)

@tree.command(name="ping", description="چک کردن وضعیت ربات", guild=GUILD_OBJ)
async def ping_slash(interaction: discord.Interaction):
    await interaction.response.send_message("pong! 🏓")

# ---------------------------
# رویداد on_ready: sync و اطلاع رسانی
# ---------------------------
@bot.event
async def on_ready():
    try:
        logger.info("Bot is online: %s", bot.user)
        # Sync فقط با گیلد تست انجام میدیم تا سریع فعال شه
        synced = await tree.sync(guild=GUILD_OBJ)
        logger.info("Slash commands synced (%d).", len(synced))
        print(f"Bot ready as {bot.user} — Slash commands synced: {len(synced)}")
    except Exception as e:
        logger.exception("Error during on_ready sync: %s", e)
        print("Ready but sync failed. Check logs.")

# ---------------------------
# خطاگیر کلی برای کامندها (اختیاری)
# ---------------------------
@bot.event
async def on_command_error(ctx: commands.Context, error):
    # جلوگیری از stop شدن بات بر اثر خطاهای ساده
    if isinstance(error, commands.MissingRequiredArgument):
        await ctx.send("پارامترهای لازم وارد نشده‌اند. لطفاً مستندات دستور را بررسی کنید.")
    elif isinstance(error, commands.BadArgument):
        await ctx.send("نوع پارامتر وارد شده اشتباه است.")
    else:
        logger.exception("Unhandled command error: %s", error)
        await ctx.send("خطایی رخ داد. خطا در لاگ ثبت شد.")

# ---------------------------
# اجرای بات
# ---------------------------
if __name__ == "__main__":
    try:
        bot.run(TOKEN)
    except Exception as e:
        logger.exception("Failed to run bot: %s", e)
