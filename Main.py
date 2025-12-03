import discord
from discord.ext import commands
import logging
from dotenv import load_dotenv
from pathlib import Path
import os
from collections import defaultdict
import json

# بارگذاری .env
load_dotenv(Path(r"E:\Codes\discord BOT\BOT\.env"), override=True)
TOKEN = os.getenv("DISCORD_TOKEN")
if TOKEN is None:
    raise ValueError("DISCORD_TOKEN not found in .env!")

logging.basicConfig(
    filename='discord.log',
    filemode='w',
    encoding='utf-8',
    level=logging.DEBUG
)

intents = discord.Intents.default()
intents.message_content = True
intents.members = True
intents.reactions = True

bot = commands.Bot(command_prefix="/", intents=intents)

# Guild ID برای پیشنهاد فوری کامندها
GUILD_ID = 871799369068855407
guild = discord.Object(id=GUILD_ID)

# فایل‌ها و دیتای پوینت‌ها
POINTS_FILE = Path(r"E:\Codes\discord BOT\BOT\points.json")
LAST_REPORT_FILE = Path(r"E:\Codes\discord BOT\BOT\last_report.json")

user_points = defaultdict(int)
if POINTS_FILE.exists():
    with open(POINTS_FILE, "r", encoding="utf-8") as f:
        user_points.update(json.load(f))

REPORT_CHANNEL_ID = 990723054969700392
REACTION_POINTS = {
    "0️⃣": 0, "1️⃣": 1, "2️⃣": 2, "3️⃣": 3, "4️⃣": 4,
    "5️⃣": 5, "6️⃣": 6, "7️⃣": 7, "8️⃣": 8, "9️⃣": 9, "🔟": 10
}

pending_confirmations = {}

def save_points():
    with open(POINTS_FILE, "w", encoding="utf-8") as f:
        json.dump(user_points, f, ensure_ascii=False, indent=4)

def save_last_report(message_id):
    with open(LAST_REPORT_FILE, "w", encoding="utf-8") as f:
        json.dump({"last_message_id": message_id}, f)

async def get_last_report_channel_and_message():
    if LAST_REPORT_FILE.exists():
        with open(LAST_REPORT_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            message_id = data.get("last_message_id")
            channel = bot.get_channel(REPORT_CHANNEL_ID)
            if channel and message_id:
                try:
                    message = await channel.fetch_message(message_id)
                    return channel, message
                except:
                    return channel, None
    return bot.get_channel(REPORT_CHANNEL_ID), None

async def get_affected_users(message):
    users = list(message.mentions)
    if message.author.bot is False and message.author not in users:
        users.append(message.author)
    return users

async def update_report(mentioned_users):
    report_channel, last_message = await get_last_report_channel_and_message()
    if report_channel is None:
        return
    if last_message:
        try:
            await last_message.delete()
        except:
            pass
    report_message = "📊 پوینت‌ها به روز شدند:\n"
    for member in mentioned_users:
        report_message += f"{member.display_name}: {user_points[str(member.id)]} پوینت\n"
    new_message = await report_channel.send(report_message)
    save_last_report(new_message.id)

# =====================
# Event ریکشن‌ها
# =====================
@bot.event
async def on_reaction_add(reaction, user):
    if user.bot: return
    emoji = str(reaction.emoji)
    if emoji in REACTION_POINTS:
        mentioned_users = await get_affected_users(reaction.message)
        if not mentioned_users: return
        for member in mentioned_users:
            user_points[str(member.id)] = user_points.get(str(member.id), 0) + REACTION_POINTS[emoji]
        save_points()
        await update_report(mentioned_users)

@bot.event
async def on_reaction_remove(reaction, user):
    if user.bot: return
    emoji = str(reaction.emoji)
    if emoji in REACTION_POINTS:
        mentioned_users = await get_affected_users(reaction.message)
        if not mentioned_users: return
        for member in mentioned_users:
            user_points[str(member.id)] = max(user_points.get(str(member.id), 0) - REACTION_POINTS[emoji], 0)
        save_points()
        await update_report(mentioned_users)

# =====================
# COMMANDS CTX
# =====================
# نمایش تمام پوینت‌ها
@bot.command()
async def points(ctx):
    if not user_points:
        await ctx.send("هیچ پوینتی ثبت نشده است!")
        return
    report_message = "📊 گزارش پوینت‌ها:\n"
    sorted_points = sorted(user_points.items(), key=lambda x: x[1], reverse=True)
    for user_id, point in sorted_points:
        try:
            user = await bot.fetch_user(int(user_id))
            report_message += f"{user.name}: {point} پوینت\n"
        except:
            report_message += f"کاربر ناشناس ({user_id}): {point} پوینت\n"
    await ctx.send(report_message)

async def create_confirmation_ctx(ctx, action_type, **kwargs):
    pending_confirmations[ctx.author.id] = {"action": action_type, **kwargs}
    await ctx.send(f"⚠️ آیا مطمئن هستید که می‌خواهید این تغییرات را انجام دهید؟\nبرای تایید `/yes` و برای انصراف `/no`")

# ریست تمام پوینت‌ها
@bot.command()
async def rs_all_points(ctx):
    await create_confirmation_ctx(ctx, "rs_all_points")

# ریست پوینت یک کاربر
@bot.command()
async def rspoints(ctx, member: discord.Member):
    await create_confirmation_ctx(ctx, "rspoints", member=member)

# تغییر دستی پوینت یک کاربر
@bot.command()
async def editpoints(ctx, member: discord.Member, points_change: str):
    await create_confirmation_ctx(ctx, "editpoints", member=member, points_change=points_change)

# تاییدیه
@bot.command()
async def yes(ctx):
    if ctx.author.id not in pending_confirmations:
        await ctx.send("هیچ عملی برای تایید وجود ندارد!")
        return
    info = pending_confirmations.pop(ctx.author.id)
    action = info["action"]
    if action == "rs_all_points":
        user_points.clear()
        save_points()
        await ctx.send("تمام پوینت‌ها ریست شدند!")
        await update_report([])
    elif action == "rspoints":
        member = info["member"]
        user_points[str(member.id)] = 0
        save_points()
        await ctx.send(f"پوینت‌های {member.display_name} ریست شد!")
        await update_report([member])
    elif action == "editpoints":
        member = info["member"]
        points_change = info["points_change"]
        if points_change.startswith(("+", "-")) and points_change[1:].isdigit():
            change = int(points_change)
            user_points[str(member.id)] = max(user_points.get(str(member.id), 0) + change, 0)
            save_points()
            await ctx.send(f"پوینت {member.display_name} تغییر کرد: {points_change}")
            await update_report([member])
        else:
            await ctx.send("فرمت درست نیست! مثال: `/editpoints @User +5` یا `/editpoints @User -3`")

# انصراف
@bot.command()
async def no(ctx):
    if ctx.author.id in pending_confirmations:
        pending_confirmations.pop(ctx.author.id)
        await ctx.send("تغییرات لغو شد.")
    else:
        await ctx.send("هیچ عملی برای لغو وجود ندارد!")

# کامند تستی
@bot.command()
async def ping(ctx):
    await ctx.send("pong!")

# =====================
# SLASH COMMANDS
# =====================
# /points
@bot.tree.command(name="points", description="📊 نمایش تمام پوینت‌های کاربران", guild=guild)
async def points_slash(interaction: discord.Interaction):
    if not user_points:
        await interaction.response.send_message("هیچ پوینتی ثبت نشده است!", ephemeral=True)
        return
    report_message = "📊 گزارش پوینت‌ها:\n"
    sorted_points = sorted(user_points.items(), key=lambda x: x[1], reverse=True)
    for user_id, point in sorted_points:
        try:
            user = await bot.fetch_user(int(user_id))
            report_message += f"{user.name}: {point} پوینت\n"
        except:
            report_message += f"کاربر ناشناس ({user_id}): {point} پوینت\n"
    await interaction.response.send_message(report_message)

# /rs_all_points
@bot.tree.command(name="rs_all_points", description="🔄 ریست کردن تمام پوینت‌ها", guild=guild)
async def rs_all_points_slash(interaction: discord.Interaction):
    await interaction.response.defer(ephemeral=True)
    pending_confirmations[interaction.user.id] = {"action": "rs_all_points"}
    await interaction.followup.send("⚠️ آیا مطمئن هستید که می‌خواهید تمام پوینت‌ها را ریست کنید؟\nبرای تایید `/yes` و برای انصراف `/no`", ephemeral=True)

# /rspoints
@bot.tree.command(name="rspoints", description="♻️ ریست پوینت یک کاربر", guild=guild)
async def rspoints_slash(interaction: discord.Interaction, member: discord.Member):
    await interaction.response.defer(ephemeral=True)
    pending_confirmations[interaction.user.id] = {"action": "rspoints", "member": member}
    await interaction.followup.send(f"⚠️ آیا مطمئن هستید که می‌خواهید پوینت‌های {member.display_name} را ریست کنید؟\nبرای تایید `/yes` و برای انصراف `/no`", ephemeral=True)

# /editpoints
@bot.tree.command(name="editpoints", description="✏️ تغییر دستی پوینت یک کاربر", guild=guild)
async def editpoints_slash(interaction: discord.Interaction, member: discord.Member, points_change: str):
    await interaction.response.defer(ephemeral=True)
    pending_confirmations[interaction.user.id] = {
        "action": "editpoints",
        "member": member,
        "points_change": points_change
    }
    await interaction.followup.send(f"⚠️ آیا مطمئن هستید که می‌خواهید تغییر پوینت {member.display_name} را انجام دهید؟\nبرای تایید `/yes` و برای انصراف `/no`", ephemeral=True)

# /ping
@bot.tree.command(name="ping", description="تست پاسخ‌دهی روبات", guild=guild)
async def ping_slash(interaction: discord.Interaction):
    await interaction.response.send_message("pong!", ephemeral=True)

# =====================
# ON READY
# =====================
@bot.event
async def on_ready():
    print(f"Bot is ready! Logged in as {bot.user}")
    try:
        synced = await bot.tree.sync(guild=guild)
        print(f"Synced {len(synced)} slash commands to guild {GUILD_ID}.")
    except Exception as e:
        print(f"Error syncing slash commands: {e}")

bot.run(TOKEN)
