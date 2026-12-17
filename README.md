# Rockstar Tag Bot

A Python Discord bot for managing a Roblox group tag. The tag change log uses a dark Discord embed with the title `TAG` and the fields `Group`, `User`, and `New Tag`, matching the supplied reference.

## Commands

| Command | Purpose |
|---|---|
| `/adminwl user` | Whitelist a Discord user |
| `/adminunwl user` | Remove a Discord user's whitelist |
| `/blacklist username reason` | Block a Roblox user from receiving the Rockstar tag |
| `/unblacklist username` | Remove a Roblox user from the blacklist |
| `/group` | Show the configured Roblox group |
| `/list` | List current members with the Rockstar role |
| `/rockstarassign username` | Assign the Rockstar role |
| `/rockstarassignall` | Assign Rockstar to all members currently on the default member role |
| `/remove username` | Move a user back to the default member role |
| `/removeall` | Move all Rockstar role members back to the default member role |
| `/wl-users` | Show the bot whitelist |
| `/changetag username tag` | Set any group role by its exact role name |

## Setup on Windows

1. Install Python 3.11 or newer from https://www.python.org/downloads/. During setup, enable **Add Python to PATH**.
2. Extract this ZIP to a normal folder.
3. Open Command Prompt in that folder.
4. Install dependencies:

   ```bat
   py -m pip install -r requirements.txt
   ```

5. Copy `.env.example` and rename the copy to `.env`.
6. Fill in `DISCORD_TOKEN`, `OWNER_IDS`, and `ROBLOX_COOKIE`. Set `ROBLOX_GROUP_ID` and the Rockstar role settings.
7. In the Discord Developer Portal, enable the bot and invite it with the `bot` and `applications.commands` scopes. It needs permission to send messages and embed links.
8. Start the bot:

   ```bat
   py bot.py
   ```

The bot syncs slash commands when it starts. Discord may take a short time to display newly registered global commands.

## Roblox configuration

The Roblox cookie must belong to an account that can manage roles in the group. Never share the cookie or commit `.env` to GitHub. If the cookie is exposed, log out of other sessions or reset it from Roblox security settings.

Set `ROCKSTAR_ROLE_ID` to the exact group role ID for the Rockstar tag. This is more reliable than matching a role name. If it is `0`, the bot looks for a role named `Rockstar`.

`DEFAULT_MEMBER_ROLE_ID` is optional. When set, it is used as the destination role for `/remove`, `/removeall`, and the source role for `/rockstarassignall`. When left as `0`, the bot detects the group role with rank 1.

## Access control

The Discord IDs in `OWNER_IDS` are the bot owners. Owners can use every command and are the only users who can run `/adminwl` and `/adminunwl`. Owners can whitelist other users. Whitelisted users can run the group and Roblox tag commands.

The whitelist and blacklist are stored in `bot.sqlite3` and persist when the bot is stopped.

## Important notes

- `/rockstarassignall` and `/removeall` make real Roblox group role changes. They can affect many members and should only be used when intended.
- Roblox may rate-limit bulk changes. The bot adds a delay between requests and reports the result.
- The bot cannot bypass Roblox group permissions, account restrictions, or Roblox security checks.
- The Roblox group API can change. If Roblox changes its endpoints or response format, the integration may need updating.
- No Discord or Roblox credentials are included in this project.
