import os
import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv
import asyncio
import re
from typing import Optional

load_dotenv()
TOKEN = os.getenv('DISCORD_TOKEN')

intents = discord.Intents.default()
intents.members = True
intents.message_content = True

# Anti-spam settings
SPAM_THRESHOLD = 5  # messages
SPAM_INTERVAL = 3   # seconds
SPAM_MUTE_DURATION = 300  # 5 minutes

# Store message counts for anti-spam
message_counts = {}
user_bans = {}

class AdminBot(commands.Bot):
    def __init__(self):
        super().__init__(
            command_prefix='/',  # We'll use slash commands, but keep a prefix for sync command
            intents=intents,
            help_command=None  # Disable default help as we'll use slash commands
        )
        
    async def setup_hook(self):
        # This will sync the commands with Discord
        print("Syncing commands with Discord...")
        await self.tree.sync()
        print("Commands synced!")

bot = AdminBot()

ADMIN_PERMS = "manage_guild"

# Anti-spam settings
SPAM_THRESHOLD = 5  # messages
SPAM_INTERVAL = 3   # seconds
SPAM_MUTE_DURATION = 300  # 5 minutes

# Store message counts for anti-spam
message_counts = {}
user_bans = {}

@bot.event
async def on_command_error(ctx, error):
    if isinstance(error, commands.MissingPermissions):
        await ctx.send("You don't have permission to use this command!")
    elif isinstance(error, commands.MissingRequiredArgument):
        await ctx.send(f"Missing required argument: {error.param.name}")
    elif isinstance(error, commands.BadArgument):
        await ctx.send("Bad argument! Make sure you're using the command correctly.")
    elif isinstance(error, commands.CommandNotFound):
        await ctx.send("Command not found! Use !help to see available commands.")
    else:
        print(f'Error in {ctx.command}: {error}')

# in-memory scheduled unmute tasks: key is (guild_id, user_id) -> asyncio.Task
_scheduled_unmutes = {}


async def schedule_unmute(guild_id: int, user_id: int, delay: int):
    await asyncio.sleep(delay)
    guild = bot.get_guild(guild_id)
    if guild is None:
        return
    member = guild.get_member(user_id)
    if member is None:
        return
    role = discord.utils.get(guild.roles, name='Muted')
    if role is None:
        return
    try:
        await member.remove_roles(role, reason='Timed unmute')
        channel = None
        # try to find a system channel or a text channel to report
        if guild.system_channel:
            channel = guild.system_channel
        else:
            for ch in guild.text_channels:
                channel = ch
                break
        if channel:
            await channel.send(f'Automatically unmuted {member.mention} (timed mute ended)')
    except Exception:
        pass


def is_admin():
    async def predicate(ctx):
        return ctx.author.guild_permissions.administrator
    return commands.check(predicate)


@bot.event
async def on_ready():
    print(f'Logged in as {bot.user} (ID: {bot.user.id})')
    print('------')

@bot.tree.command(name="help", description="Show all available commands")
async def help(interaction: discord.Interaction):
    embed = discord.Embed(
        title="Bot Commands",
        description="All available slash commands:",
        color=discord.Color.blue()
    )
    
    admin_cmds = """
    `/ban @user [reason]` - Ban a user permanently
    `/tempban @user duration reason` - Ban temporarily (e.g. 2h, 1d)
    `/unban username` - Unban a user
    `/kick @user [reason]` - Kick a user
    `/mute @user [duration] [reason]` - Mute user (e.g. 10m)
    `/unmute @user` - Unmute a user
    `/clear amount [@user]` - Delete messages
    """
    
    embed.add_field(name="Admin Commands", value=admin_cmds, inline=False)
    embed.set_footer(text="All commands require admin permissions")
    
    await interaction.response.send_message(embed=embed, ephemeral=True)

@bot.event
async def on_message(message):
    if message.author.bot:
        return

    # Anti-spam check
    user_id = message.author.id
    current_time = message.created_at.timestamp()

    # Initialize or update message count
    if user_id not in message_counts:
        message_counts[user_id] = []
    
    # Add current message timestamp
    message_counts[user_id].append(current_time)
    
    # Remove old messages outside the interval
    message_counts[user_id] = [
        t for t in message_counts[user_id]
        if current_time - t <= SPAM_INTERVAL
    ]
    
    # Check for spam
    if len(message_counts[user_id]) >= SPAM_THRESHOLD:
        try:
            # Mute the user
            role = await ensure_muted_role(message.guild)
            await message.author.add_roles(role, reason="Anti-spam: Message spam detected")
            
            # Schedule unmute
            task = asyncio.create_task(
                schedule_unmute(message.guild.id, message.author.id, SPAM_MUTE_DURATION)
            )
            _scheduled_unmutes[(message.guild.id, message.author.id)] = task
            
            await message.channel.send(
                f"{message.author.mention} has been muted for {SPAM_MUTE_DURATION//60} minutes due to spamming."
            )
            
            # Clear their recent messages
            def is_user(m):
                return m.author == message.author
            await message.channel.purge(limit=SPAM_THRESHOLD, check=is_user)
            
            # Reset their message count
            message_counts[user_id] = []
            
        except Exception as e:
            print(f"Failed to handle spam from {message.author}: {e}")

    await bot.process_commands(message)


@bot.tree.command(name="kick", description="Kick a user from the server")
@app_commands.describe(
    user="The user to kick",
    reason="Reason for kicking the user"
)
async def kick(interaction: discord.Interaction, user: discord.Member, reason: Optional[str] = None):
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("You need administrator permissions to use this command!", ephemeral=True)
        return

    try:
        await user.kick(reason=reason)
        await interaction.response.send_message(
            f'Kicked {user.mention} {"for: "+reason if reason else ""}',
            ephemeral=True
        )
    except Exception as e:
        await interaction.response.send_message(
            f'Failed to kick {user.mention}: {e}',
            ephemeral=True
        )


@bot.tree.command(name="ban", description="Ban a user permanently")
@app_commands.describe(
    user="The user to ban",
    reason="Reason for banning the user"
)
async def ban(interaction: discord.Interaction, user: discord.Member, reason: Optional[str] = None):
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("You need administrator permissions to use this command!", ephemeral=True)
        return

    try:
        await user.ban(reason=reason)
        await interaction.response.send_message(
            f'Banned {user.mention} {"for: "+reason if reason else ""}',
            ephemeral=True
        )
    except Exception as e:
        await interaction.response.send_message(
            f'Failed to ban {user.mention}: {e}',
            ephemeral=True
        )

@bot.tree.command(name="tempban", description="Temporarily ban a user (e.g., /tempban @user 2h)")
@app_commands.describe(
    user="The user to ban",
    duration="Duration (e.g., 30s, 5m, 2h, 1d)",
    reason="Reason for the temporary ban"
)
async def tempban(interaction: discord.Interaction, user: discord.Member, duration: str, reason: Optional[str] = None):
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("You need administrator permissions to use this command!", ephemeral=True)
        return

    try:
        # Parse duration
        amount = int(''.join(filter(str.isdigit, duration)))
        unit = duration.strip('0123456789')
        
        if unit == 's':
            seconds = amount
        elif unit == 'm':
            seconds = amount * 60
        elif unit == 'h':
            seconds = amount * 60 * 60
        elif unit == 'd':
            seconds = amount * 60 * 60 * 24
        else:
            await interaction.response.send_message('Invalid duration format! Use s/m/h/d (e.g., 30s, 5m, 2h, 1d)', ephemeral=True)
            return

        # Ban the user
        await user.ban(reason=f"Temporary ban for {duration}: {reason}" if reason else f"Temporary ban for {duration}")
        user_bans[user.id] = {
            'guild_id': interaction.guild_id,
            'unban_time': interaction.created_at.timestamp() + seconds
        }
        
        # Schedule unban
        async def schedule_unban():
            await asyncio.sleep(seconds)
            if user.id in user_bans:
                try:
                    await interaction.guild.unban(user)
                    del user_bans[user.id]
                    channel = interaction.channel
                    await channel.send(f'{user} has been unbanned (temporary ban expired).')
                except:
                    await interaction.channel.send(f'Failed to unban {user} (temporary ban expired).')
        
        asyncio.create_task(schedule_unban())
        await interaction.response.send_message(
            f'Temporarily banned {user.mention} for {duration} {"for: "+reason if reason else ""}',
            ephemeral=True
        )
        
    except ValueError:
        await interaction.response.send_message('Invalid duration format! Use numbers + s/m/h/d (e.g., 30s, 5m, 2h, 1d)', ephemeral=True)
    except Exception as e:
        await interaction.response.send_message(f'Failed to temp-ban {user.mention}: {e}', ephemeral=True)


@bot.tree.command(name="unban", description="Unban a user from the server")
@app_commands.describe(
    member_name="The username of the banned user to unban"
)
async def unban(interaction: discord.Interaction, member_name: str):
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("You need administrator permissions to use this command!", ephemeral=True)
        return

    bans = await interaction.guild.bans()
    member_name_lower = member_name.lower()
    for ban_entry in bans:
        user = ban_entry.user
        if user.name.lower() == member_name_lower or f'{user.name}#{user.discriminator}'.lower() == member_name_lower:
            try:
                await interaction.guild.unban(user)
                await interaction.response.send_message(f'Unbanned {user.mention}', ephemeral=True)
                return
            except Exception as e:
                await interaction.response.send_message(f'Failed to unban {user}: {e}', ephemeral=True)
                return
    await interaction.response.send_message(f'User not found in ban list: {member_name}', ephemeral=True)


async def ensure_muted_role(guild: discord.Guild):
    role = discord.utils.get(guild.roles, name='Muted')
    if role is None:
        perms = discord.Permissions(send_messages=False, speak=False)
        role = await guild.create_role(name='Muted', permissions=perms)
        for ch in guild.channels:
            try:
                await ch.set_permissions(role, send_messages=False, speak=False)
            except Exception:
                pass
    return role


@bot.tree.command(name="mute", description="Mute a user")
@app_commands.describe(
    user="The user to mute",
    duration="Duration (e.g., 30s, 5m, 2h, 1d)",
    reason="Reason for the mute"
)
async def mute(interaction: discord.Interaction, user: discord.Member, duration: Optional[str] = None, reason: Optional[str] = None):
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("You need administrator permissions to use this command!", ephemeral=True)
        return

    # Parse duration if provided
    seconds = None
    if duration:
        try:
            amount = int(''.join(filter(str.isdigit, duration)))
            unit = duration.strip('0123456789')
            
            if unit == 's':
                seconds = amount
            elif unit == 'm':
                seconds = amount * 60
            elif unit == 'h':
                seconds = amount * 60 * 60
            elif unit == 'd':
                seconds = amount * 60 * 60 * 24
            else:
                await interaction.response.send_message('Invalid duration format! Use s/m/h/d (e.g., 30s, 5m, 2h, 1d)', ephemeral=True)
                return
        except ValueError:
            await interaction.response.send_message('Invalid duration format! Use numbers + s/m/h/d (e.g., 30s, 5m, 2h, 1d)', ephemeral=True)
            return

    role = await ensure_muted_role(interaction.guild)
    try:
        await user.add_roles(role, reason=reason)
        if seconds:
            # schedule unmute
            task = asyncio.create_task(schedule_unmute(interaction.guild.id, user.id, seconds))
            _scheduled_unmutes[(interaction.guild.id, user.id)] = task
            await interaction.response.send_message(
                f'Muted {user.mention} for {duration} {"(reason: "+reason+")" if reason else ""}',
                ephemeral=True
            )
        else:
            await interaction.response.send_message(
                f'Muted {user.mention} {"for: "+reason if reason else ""}',
                ephemeral=True
            )
    except Exception as e:
        await interaction.response.send_message(f'Failed to mute {user.mention}: {e}', ephemeral=True)
    except Exception as e:
        await ctx.send(f'Failed to mute {member.mention}: {e}')


@bot.tree.command(name="unmute", description="Unmute a user")
@app_commands.describe(
    user="The user to unmute"
)
async def unmute(interaction: discord.Interaction, user: discord.Member):
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("You need administrator permissions to use this command!", ephemeral=True)
        return

    role = discord.utils.get(interaction.guild.roles, name='Muted')
    if role is None:
        await interaction.response.send_message('No Muted role found', ephemeral=True)
        return
    try:
        await user.remove_roles(role)
        await interaction.response.send_message(f'Unmuted {user.mention}', ephemeral=True)
    except Exception as e:
        await interaction.response.send_message(f'Failed to unmute {user.mention}: {e}', ephemeral=True)

    # cancel any scheduled unmute
    key = (interaction.guild.id, user.id)
    task = _scheduled_unmutes.pop(key, None)
    if task and not task.done():
        task.cancel()


@bot.tree.command(name="clear", description="Clear messages in the channel")
@app_commands.describe(
    amount="Number of messages to delete (1-500)",
    user="Optional: Only delete messages from this user"
)
async def clear(interaction: discord.Interaction, amount: int, user: Optional[discord.Member] = None):
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("You need administrator permissions to use this command!", ephemeral=True)
        return

    if amount < 1 or amount > 500:
        await interaction.response.send_message('Amount must be between 1 and 500', ephemeral=True)
        return
    
    # Defer the response since purging messages might take some time
    await interaction.response.defer(ephemeral=True)
    
    def check_msg(msg):
        return user is None or msg.author == user

    try:
        deleted = await interaction.channel.purge(limit=amount, check=check_msg)
        await interaction.followup.send(
            f'Deleted {len(deleted)} messages' + (f' from {user.mention}' if user else '.'),
            ephemeral=True
        )
    except discord.Forbidden:
        await interaction.followup.send("I don't have permission to delete messages in this channel.", ephemeral=True)
    except Exception as e:
        await interaction.followup.send(f'Failed to delete messages: {str(e)}', ephemeral=True)


if __name__ == '__main__':
    if TOKEN is None:
        print('DISCORD_TOKEN not set in environment (see .env.example)')
    else:
        bot.run(TOKEN)
