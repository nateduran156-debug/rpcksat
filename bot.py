import os
import asyncio
import logging
from typing import Optional

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

from database import Database

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("rockstar_tag_bot")

TOKEN = os.getenv("DISCORD_TOKEN", "").strip()
GROUP_ID = int(os.getenv("ROBLOX_GROUP_ID", "575770529"))
ROBLOX_COOKIE = os.getenv("ROBLOX_COOKIE", "").strip()
ROCKSTAR_ROLE_ID = int(os.getenv("ROCKSTAR_ROLE_ID", "0") or 0)
ROCKSTAR_ROLE_NAME = os.getenv("ROCKSTAR_ROLE_NAME", "Rockstar").strip()
DEFAULT_MEMBER_ROLE_ID = int(os.getenv("DEFAULT_MEMBER_ROLE_ID", "0") or 0)
OWNER_IDS = {
    int(value.strip())
    for value in os.getenv("OWNER_IDS", "").split(",")
    if value.strip().isdigit()
}

if not TOKEN:
    raise RuntimeError("DISCORD_TOKEN is missing. Add it to your .env file.")
if not OWNER_IDS:
    raise RuntimeError("OWNER_IDS is missing. Add at least one Discord user ID to your .env file.")
if not ROBLOX_COOKIE:
    raise RuntimeError("ROBLOX_COOKIE is missing. Add your Roblox .ROBLOSECURITY cookie to .env.")

intents = discord.Intents.default()
bot = commands.Bot(command_prefix="!", intents=intents)
db = Database("bot.sqlite3")
roblox: Optional["RobloxClient"] = None


class RobloxAPIError(Exception):
    pass


class RobloxClient:
    BASE = "https://groups.roblox.com"
    USERS = "https://users.roblox.com"

    def __init__(self, cookie: str):
        self.cookie = cookie
        self.session: Optional[aiohttp.ClientSession] = None
        self.csrf_token: Optional[str] = None

    async def start(self):
        timeout = aiohttp.ClientTimeout(total=25)
        self.session = aiohttp.ClientSession(
            timeout=timeout,
            headers={
                "Cookie": f".ROBLOSECURITY={self.cookie}",
                "User-Agent": "RockstarTagBot/1.0",
                "Accept": "application/json",
            },
        )

    async def close(self):
        if self.session and not self.session.closed:
            await self.session.close()

    async def request(self, method: str, url: str, **kwargs):
        if not self.session:
            raise RobloxAPIError("Roblox session has not started.")
        headers = kwargs.pop("headers", {})
        if self.csrf_token:
            headers["x-csrf-token"] = self.csrf_token

        for attempt in range(4):
            async with self.session.request(method, url, headers=headers, **kwargs) as response:
                if response.status == 403 and response.headers.get("x-csrf-token"):
                    self.csrf_token = response.headers["x-csrf-token"]
                    headers["x-csrf-token"] = self.csrf_token
                    continue
                if response.status == 429:
                    await asyncio.sleep(2 ** attempt)
                    continue
                body = await response.text()
                if response.status >= 400:
                    raise RobloxAPIError(f"Roblox returned HTTP {response.status}: {body[:500]}")
                if not body:
                    return {}
                try:
                    import json
                    return json.loads(body)
                except ValueError:
                    raise RobloxAPIError("Roblox returned an unreadable response.")
        raise RobloxAPIError("Roblox rate limit or security check prevented the request.")

    async def user_id(self, username: str) -> tuple[int, str]:
        data = await self.request(
            "POST",
            f"{self.USERS}/v1/usernames/users",
            json={"usernames": [username], "excludeBannedUsers": False},
        )
        entries = data.get("data", [])
        if not entries:
            raise RobloxAPIError(f"Roblox user '{username}' was not found.")
        return int(entries[0]["id"]), entries[0]["name"]

    async def group_info(self):
        return await self.request("GET", f"{self.BASE}/v1/groups/{GROUP_ID}")

    async def group_roles(self):
        data = await self.request("GET", f"{self.BASE}/v1/groups/{GROUP_ID}/roles")
        return data.get("roles", [])

    async def find_role(self, role_name: str):
        roles = await self.group_roles()
        for role in roles:
            if role["name"].casefold() == role_name.casefold():
                return role
        raise RobloxAPIError(f"Group role '{role_name}' was not found.")

    async def change_role(self, user_id: int, role_id: int):
        return await self.request(
            "PATCH",
            f"{self.BASE}/v1/groups/{GROUP_ID}/users/{user_id}",
            json={"roleId": role_id},
        )

    async def members_with_role(self, role_id: int):
        cursor = None
        members = []
        while True:
            params = {"limit": 100, "sortOrder": "Asc", "roleId": role_id}
            if cursor:
                params["cursor"] = cursor
            data = await self.request(
                "GET", f"{self.BASE}/v1/groups/{GROUP_ID}/users", params=params
            )
            members.extend(data.get("data", []))
            cursor = data.get("nextPageCursor")
            if not cursor:
                break
            await asyncio.sleep(0.25)
        return members


def make_tag_embed(username: str, tag: str, action: str = "TAG"):
    embed = discord.Embed(
        title=action,
        color=discord.Color.from_rgb(35, 35, 38),
    )
    embed.add_field(name="Group", value=str(GROUP_ID), inline=False)
    embed.add_field(name="User", value=username, inline=False)
    embed.add_field(name="New Tag", value=tag, inline=False)
    return embed


def make_error(message: str):
    return discord.Embed(
        description=message,
        color=discord.Color.from_rgb(35, 35, 38),
    )


async def require_access(interaction: discord.Interaction) -> bool:
    if interaction.user.id in OWNER_IDS or db.is_whitelisted(interaction.user.id):
        return True
    await interaction.response.send_message(
        embed=make_error("You are not whitelisted to use this bot."),
        ephemeral=True,
    )
    return False


async def require_owner(interaction: discord.Interaction) -> bool:
    if interaction.user.id in OWNER_IDS:
        return True
    await interaction.response.send_message(
        embed=make_error("You do not have permission to manage the bot whitelist."),
        ephemeral=True,
    )
    return False


def rockstar_role_id(roles):
    if ROCKSTAR_ROLE_ID:
        for role in roles:
            if int(role["id"]) == ROCKSTAR_ROLE_ID:
                return int(role["id"]), role["name"]
        raise RobloxAPIError(f"ROCKSTAR_ROLE_ID {ROCKSTAR_ROLE_ID} is not a role in this group.")
    for role in roles:
        if role["name"].casefold() == ROCKSTAR_ROLE_NAME.casefold():
            return int(role["id"]), role["name"]
    raise RobloxAPIError(
        f"Could not find the '{ROCKSTAR_ROLE_NAME}' group role. Set ROCKSTAR_ROLE_ID or ROCKSTAR_ROLE_NAME in .env."
    )


async def safe_defer(interaction: discord.Interaction):
    await interaction.response.defer(thinking=True, ephemeral=False)


@bot.event
async def on_ready():
    global roblox
    if roblox is None:
        roblox = RobloxClient(ROBLOX_COOKIE)
        await roblox.start()
    try:
        synced = await bot.tree.sync()
        log.info("Logged in as %s. Synced %s slash commands.", bot.user, len(synced))
    except Exception:
        log.exception("Slash command sync failed.")
    log.info("Rockstar Tag Bot is ready.")


@bot.event
async def on_close():
    if roblox:
        await roblox.close()


@bot.tree.command(name="adminwl", description="Whitelist a Discord user to use this bot")
@app_commands.describe(user="The Discord user to whitelist")
async def adminwl(interaction: discord.Interaction, user: discord.Member):
    if not await require_owner(interaction):
        return
    db.add_whitelist(user.id)
    await interaction.response.send_message(
        embed=make_error(f"{user.mention} has been whitelisted."),
        ephemeral=True,
    )


@bot.tree.command(name="adminunwl", description="Remove a Discord user's bot whitelist")
@app_commands.describe(user="The Discord user to remove from the whitelist")
async def adminunwl(interaction: discord.Interaction, user: discord.Member):
    if not await require_owner(interaction):
        return
    db.remove_whitelist(user.id)
    await interaction.response.send_message(
        embed=make_error(f"{user.mention} has been removed from the whitelist."),
        ephemeral=True,
    )


@bot.tree.command(name="wl-users", description="Show everyone whitelisted to use this bot")
async def wl_users(interaction: discord.Interaction):
    if not await require_access(interaction):
        return
    ids = db.whitelisted_ids()
    names = []
    for uid in ids[:50]:
        user = bot.get_user(uid)
        names.append(f"<@{uid}>" if user else f"`{uid}`")
    embed = make_error("\n".join(names) if names else "No users are currently whitelisted.")
    embed.title = "Whitelisted Users"
    await interaction.response.send_message(embed=embed, ephemeral=True)


@bot.tree.command(name="group", description="Show information about the configured Roblox group")
async def group(interaction: discord.Interaction):
    if not await require_access(interaction):
        return
    await safe_defer(interaction)
    try:
        info = await roblox.group_info()
        roles = await roblox.group_roles()
        embed = discord.Embed(
            title=info.get("name", "Roblox Group"),
            url=f"https://www.roblox.com/communities/{GROUP_ID}",
            color=discord.Color.from_rgb(35, 35, 38),
        )
        embed.add_field(name="Group ID", value=str(GROUP_ID))
        embed.add_field(name="Members", value=f"{info.get('memberCount', 'Unknown'):,}" if isinstance(info.get("memberCount"), int) else "Unknown")
        embed.add_field(name="Roles", value=str(len(roles)))
        await interaction.followup.send(embed=embed)
    except Exception as exc:
        await interaction.followup.send(embed=make_error(str(exc)))


@bot.tree.command(name="blacklist", description="Block a Roblox user from receiving the Rockstar tag")
@app_commands.describe(username="Roblox username", reason="Optional reason for the blacklist")
async def blacklist(interaction: discord.Interaction, username: str, reason: str = "No reason provided"):
    if not await require_access(interaction):
        return
    await safe_defer(interaction)
    try:
        uid, canonical = await roblox.user_id(username)
        db.add_blacklist(uid, canonical, reason, interaction.user.id)
        await interaction.followup.send(embed=make_error(f"{canonical} has been added to the Rockstar blacklist."))
    except Exception as exc:
        await interaction.followup.send(embed=make_error(str(exc)))


@bot.tree.command(name="unblacklist", description="Remove a Roblox user from the Rockstar blacklist")
@app_commands.describe(username="Roblox username")
async def unblacklist(interaction: discord.Interaction, username: str):
    if not await require_access(interaction):
        return
    await safe_defer(interaction)
    try:
        uid, canonical = await roblox.user_id(username)
        if db.remove_blacklist(uid):
            msg = f"{canonical} has been removed from the Rockstar blacklist."
        else:
            msg = f"{canonical} was not on the Rockstar blacklist."
        await interaction.followup.send(embed=make_error(msg))
    except Exception as exc:
        await interaction.followup.send(embed=make_error(str(exc)))


@bot.tree.command(name="rockstarassign", description="Give a Roblox user the Rockstar tag")
@app_commands.describe(username="Roblox username")
async def rockstarassign(interaction: discord.Interaction, username: str):
    if not await require_access(interaction):
        return
    await safe_defer(interaction)
    try:
        uid, canonical = await roblox.user_id(username)
        if db.is_blacklisted(uid):
            raise RobloxAPIError(f"{canonical} is blacklisted and cannot receive the Rockstar tag.")
        role_id, role_name = rockstar_role_id(await roblox.group_roles())
        await roblox.change_role(uid, role_id)
        db.track_tag(uid, canonical, role_id, role_name, interaction.user.id)
        await interaction.followup.send(embed=make_tag_embed(canonical, role_name))
    except Exception as exc:
        await interaction.followup.send(embed=make_error(str(exc)))


@bot.tree.command(name="remove", description="Remove the Rockstar tag from a Roblox user")
@app_commands.describe(username="Roblox username")
async def remove(interaction: discord.Interaction, username: str):
    if not await require_access(interaction):
        return
    await safe_defer(interaction)
    try:
        uid, canonical = await roblox.user_id(username)
        roles = await roblox.group_roles()
        role_id, _ = rockstar_role_id(roles)
        member_role = next((r for r in roles if int(r["rank"]) == 1), None)
        if not member_role:
            raise RobloxAPIError("Could not find the group's default member role.")
        await roblox.change_role(uid, int(member_role["id"]))
        db.untrack_tag(uid)
        await interaction.followup.send(embed=make_tag_embed(canonical, member_role["name"]))
    except Exception as exc:
        await interaction.followup.send(embed=make_error(str(exc)))


@bot.tree.command(name="rockstarassignall", description="Give the Rockstar tag to everyone on the default member rank")
async def rockstarassignall(interaction: discord.Interaction):
    if not await require_access(interaction):
        return
    await safe_defer(interaction)
    try:
        roles = await roblox.group_roles()
        role_id, role_name = rockstar_role_id(roles)
        default_role = next((r for r in roles if int(r["rank"]) == 1), None)
        if DEFAULT_MEMBER_ROLE_ID:
            default_role = next((r for r in roles if int(r["id"]) == DEFAULT_MEMBER_ROLE_ID), None)
        if not default_role:
            raise RobloxAPIError("Could not identify the default member role. Set DEFAULT_MEMBER_ROLE_ID in .env.")
        members = await roblox.members_with_role(int(default_role["id"]))
        changed = 0
        skipped = 0
        for member in members:
            user = member.get("user", {})
            uid = int(user.get("userId") or user.get("id"))
            name = user.get("username") or user.get("name") or str(uid)
            if db.is_blacklisted(uid):
                skipped += 1
                continue
            try:
                await roblox.change_role(uid, role_id)
                db.track_tag(uid, name, role_id, role_name, interaction.user.id)
                changed += 1
                await asyncio.sleep(0.35)
            except RobloxAPIError:
                log.exception("Could not assign Rockstar role to %s (%s)", name, uid)
        await interaction.followup.send(
            embed=make_error(f"Completed.\nAssigned: {changed}\nSkipped (blacklisted): {skipped}")
        )
    except Exception as exc:
        await interaction.followup.send(embed=make_error(str(exc)))


@bot.tree.command(name="removeall", description="Remove the Rockstar tag from everyone in the group")
async def removeall(interaction: discord.Interaction):
    if not await require_access(interaction):
        return
    await safe_defer(interaction)
    try:
        roles = await roblox.group_roles()
        role_id, _ = rockstar_role_id(roles)
        default_role = next((r for r in roles if int(r["rank"]) == 1), None)
        if DEFAULT_MEMBER_ROLE_ID:
            default_role = next((r for r in roles if int(r["id"]) == DEFAULT_MEMBER_ROLE_ID), None)
        if not default_role:
            raise RobloxAPIError("Could not identify the default member role. Set DEFAULT_MEMBER_ROLE_ID in .env.")
        members = await roblox.members_with_role(role_id)
        changed = 0
        for member in members:
            user = member.get("user", {})
            uid = int(user.get("userId") or user.get("id"))
            await roblox.change_role(uid, int(default_role["id"]))
            db.untrack_tag(uid)
            changed += 1
            await asyncio.sleep(0.35)
        await interaction.followup.send(embed=make_error(f"Completed. Removed the Rockstar tag from {changed} users."))
    except Exception as exc:
        await interaction.followup.send(embed=make_error(str(exc)))


@bot.tree.command(name="list", description="Show everyone who has the Rockstar tag")
async def list_tagged(interaction: discord.Interaction):
    if not await require_access(interaction):
        return
    await safe_defer(interaction)
    try:
        role_id, _ = rockstar_role_id(await roblox.group_roles())
        members = await roblox.members_with_role(role_id)
        lines = [
            f"{m.get('user', {}).get('username', 'Unknown')} (`{m.get('user', {}).get('userId', m.get('user', {}).get('id', ''))}`)"
            for m in members
        ]
        description = "\n".join(lines[:90]) if lines else "No users currently have the Rockstar tag."
        embed = make_error(description)
        embed.title = f"Rockstar Tag Users ({len(members)})"
        await interaction.followup.send(embed=embed)
    except Exception as exc:
        await interaction.followup.send(embed=make_error(str(exc)))


@bot.tree.command(name="changetag", description="Change a Roblox user's group tag")
@app_commands.describe(username="Roblox username", tag="Exact name of the Roblox group role")
async def changetag(interaction: discord.Interaction, username: str, tag: str):
    if not await require_access(interaction):
        return
    await safe_defer(interaction)
    try:
        uid, canonical = await roblox.user_id(username)
        role = await roblox.find_role(tag)
        await roblox.change_role(uid, int(role["id"]))
        if int(role["id"]) == rockstar_role_id(await roblox.group_roles())[0]:
            db.track_tag(uid, canonical, int(role["id"]), role["name"], interaction.user.id)
        else:
            db.untrack_tag(uid)
        await interaction.followup.send(embed=make_tag_embed(canonical, role["name"]))
    except Exception as exc:
        await interaction.followup.send(embed=make_error(str(exc)))


def main():
    bot.run(TOKEN)


if __name__ == "__main__":
    main()
