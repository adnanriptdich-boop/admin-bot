# Admin Discord Bot

Simple admin bot using discord.py with commands: kick, ban, unban, mute, unmute, clear (purge).

Setup

1. Create a virtualenv and install dependencies:

   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt

2. Copy `.env.example` to `.env` and add your `DISCORD_TOKEN`.

3. Run:

   python bot.py

Commands

- !kick @member [reason]
- !ban @member [reason]
- !unban username#discriminator or username
- !mute @member [reason]
- !unmute @member
- !clear [amount] (1-100)

Timed mute

- You can specify a duration with `mute` by adding it at the end of the reason. Examples:
   - `!mute @user 10m` — mute for 10 minutes
   - `!mute @user spam 2h` — mute for 2 hours with reason "spam"
   - Supported units: s (seconds), m (minutes), h (hours), d (days), w (weeks)

Note: Timed mutes are scheduled in-memory. If the bot restarts before the timer ends, the scheduled unmute will not run.

Notes

- The bot requires the following intents: Server Members and Message Content. Enable them in the Discord Developer Portal and in the code (already enabled in `bot.py`).
- Muting uses a `Muted` role created automatically with send_messages and speak disabled. If you already have a Muted role with channel overrides, the bot will use it.
