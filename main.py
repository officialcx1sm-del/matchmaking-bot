import discord
from discord import app_commands
from discord.ui import View, Button
import sqlite3, json, re, string

TOKEN = "MTQ1NTEyMDY0Njg0MDUxNjc1Nw.G0zlSB.ThaIvIAitFnceF1onuWQyEYGOK_GBIlyvYmrrE"

CUPID_ROLE_ID = 1453742312621609031
INTRO_CHANNEL_ID = 1453651167010750504

intents = discord.Intents.default()
intents.message_content = True
intents.guilds = True
intents.members = True

# ================= DATABASE =================
conn = sqlite3.connect("profiles.db")
c = conn.cursor()

c.execute("""
CREATE TABLE IF NOT EXISTS profiles (
    ticket_id INTEGER PRIMARY KEY,
    user_id INTEGER,
    username TEXT,
    data TEXT
)
""")

c.execute("""
CREATE TABLE IF NOT EXISTS matches (
    user1 INTEGER,
    user2 INTEGER,
    approved_by INTEGER,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
)
""")

conn.commit()

# ================= EMBEDS =================
def make_embed(title, desc, color=0xff69b4):
    e = discord.Embed(title=title, description=desc, color=color)
    e.set_footer(text="Matchmaking System 💖")
    return e

# ================= PARSING =================
def parse_intro(text):
    about, pref = {}, {}
    section = "about"

    for line in text.splitlines():
        if "my type" in line.lower():
            section = "type"
            continue

        m = re.match(r"[➤•\-]?\s*(.+?)\s*::\s*(.+)", line)
        if m:
            (about if section == "about" else pref)[
                m.group(1).lower().strip()
            ] = m.group(2).strip()

    return {"about": about, "type": pref}

def extract_age_range(val):
    nums = list(map(int, re.findall(r"\d+", val or "")))
    if not nums:
        return None
    return min(nums), max(nums)

def valid_age(a, b):
    return 13 <= a <= 18 and 13 <= b <= 18

# ================= NORMALIZATION =================
def normalize_words(text):
    text = re.sub(r"[^\w\s]", " ", text.lower())
    return set(text.split())

def allows(user_val, pref_val):
    if not pref_val:
        return True
    p = pref_val.lower()
    if any(x in p for x in ["any", "all", "doesnt matter", "doesn't matter"]):
        return True
    return user_val.lower() in p

# ================= SCORING =================
def age_overlap_bonus(a, b):
    a_age = extract_age_range(a["about"].get("age", ""))
    b_age = extract_age_range(b["about"].get("age", ""))
    if not a_age or not b_age:
        return 0
    return 5 if min(a_age[1], b_age[1]) - max(a_age[0], b_age[0]) >= 0 else -5

def preference_bonus(user, other):
    bonus = 0
    if allows(other["about"].get("gender", ""), user["type"].get("gender", "")):
        bonus += 4
    if allows(other["about"].get("sexuality", ""), user["type"].get("sexuality", "")):
        bonus += 4
    return bonus

def similarity_score(a, b):
    score = 10
    for f in ["hobbies", "likes", "personality", "green flags", "extras"]:
        score += len(
            normalize_words(a["about"].get(f, "")) &
            normalize_words(b["about"].get(f, ""))
        ) * 3

    score += age_overlap_bonus(a, b)
    score += preference_bonus(a, b)
    score += preference_bonus(b, a)
    return score

def compatible(a, b):
    return True

# ================= HELPERS =================
def gender_code(val):
    v = val.lower()
    if "female" in v:
        return "f"
    if "male" in v:
        return "m"
    return "x"

def next_letter(guild, base):
    used = [c.name for c in guild.text_channels if c.name.startswith(base)]
    for l in string.ascii_lowercase:
        if f"{base}-{l}" not in used:
            return l
    return "z"

def is_paired(uid):
    c.execute("SELECT 1 FROM matches WHERE user1=? OR user2=?", (uid, uid))
    return c.fetchone() is not None

def get_partner(uid):
    c.execute("SELECT user1, user2 FROM matches WHERE user1=? OR user2=?", (uid, uid))
    r = c.fetchone()
    if not r:
        return None
    return r[1] if r[0] == uid else r[0]

def get_ticket(uid, guild):
    c.execute("SELECT ticket_id FROM profiles WHERE user_id=?", (uid,))
    r = c.fetchone()
    return guild.get_channel(r[0]) if r else None
# ================= BOT =================
class Bot(discord.Client):
    def __init__(self):
        super().__init__(intents=intents)
        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self):
        await self.tree.sync()

    async def on_ready(self):
        print("✅ Matchmaking Bot Online")

    # ================= GREETING (VERBATIM) =================
    async def on_guild_channel_create(self, channel):
        if isinstance(channel, discord.TextChannel) and channel.name.startswith("ticket-"):
            await channel.send(
                content=f"<@&{CUPID_ROLE_ID}>",
                embed=discord.Embed(
                    title="💖 Welcome to Matchmaking!",
                    description=(
                        "Greetings!\n\n"
                        "I am **Matchmaking Bot**, here to assist you 💖\n\n"
                        "Kindly send your **introduction** here.\n"
                        f"(Refer to the format in <#{INTRO_CHANNEL_ID}>)\n\n"
                        "⚠️ **Important Notice**\n"
                        "• Only **ONE introduction per ticket** is allowed\n"
                        "• Editing or resending is **not permitted**\n"
                        "• If you make a mistake, **close this ticket and open a new one**\n\n"
                        "Once saved:\n"
                        "• Channel will be renamed\n"
                        "• You may use `/matchmaking`\n\n"
                        "Should you have any inquiry or concern, simply send it here and "
                        "ping any **Cupid**, and they will assist you as soon as they can.\n\n"
                        "**Have a great day!** ✨"
                    ),
                    color=0xff69b4
                )
            )

    async def on_guild_channel_delete(self, channel):
        c.execute("DELETE FROM profiles WHERE ticket_id=?", (channel.id,))
        conn.commit()

    # ================= INTRO HANDLER =================
    async def on_message(self, msg):
        if msg.author.bot:
            return
        if not isinstance(msg.channel, discord.TextChannel):
            return
        if not msg.channel.name.startswith("ticket-"):
            return

        # block multiple intros per ticket
        c.execute("SELECT 1 FROM profiles WHERE ticket_id=?", (msg.channel.id,))
        if c.fetchone():
            return

        data = parse_intro(msg.content)
        if not data["about"]:
            return

        age_range = extract_age_range(data["about"].get("age", ""))
        if not age_range or not valid_age(*age_range):
            await msg.channel.send(
                embed=make_embed(
                    "⚠️ Invalid Age",
                    "This server is strictly for **ages 13–18 only**.\n"
                    "Please close this ticket if this was a mistake."
                )
            )
            return

        c.execute(
            "INSERT INTO profiles VALUES (?, ?, ?, ?)",
            (msg.channel.id, msg.author.id, msg.author.name, json.dumps(data))
        )
        conn.commit()

        age = age_range[0]
        base = f"{gender_code(data['about'].get('gender','x'))}-{age}"
        await msg.channel.edit(name=f"{base}-{next_letter(msg.guild, base)}")

        await msg.channel.send(
            embed=make_embed(
                "✅ Introduction Saved",
                "You may now use `/matchmaking` 💖"
            )
        )


bot = Bot()
# ================= MATCHMAKING =================
@bot.tree.command(name="matchmaking")
async def matchmaking(interaction: discord.Interaction):
    # intro check
    c.execute("SELECT data FROM profiles WHERE user_id=?", (interaction.user.id,))
    row = c.fetchone()
    if not row:
        await interaction.response.send_message(
            embed=make_embed(
                "⚠️ Introduction Required",
                "You must send your **introduction** before using `/matchmaking`."
            )
        )
        return

    # already paired
    if is_paired(interaction.user.id):
        partner = get_partner(interaction.user.id)
        await interaction.response.send_message(
            embed=make_embed(
                "💍 Already Paired",
                f"You are currently matched with <@{partner}> 💖"
            )
        )
        return

    me = json.loads(row[0])
    await interaction.response.defer()

    c.execute("SELECT user_id, data FROM profiles WHERE user_id != ?", (interaction.user.id,))
    candidates = []

    for uid, pdata in c.fetchall():
        if is_paired(uid):
            continue
        other = json.loads(pdata)
        score = similarity_score(me, other)
        candidates.append((score, uid))

    candidates.sort(reverse=True, key=lambda x: x[0])

    if not candidates:
        await interaction.followup.send(
            embed=make_embed(
                "🔍 Still Looking…",
                "No compatible users right now. Try again later 💖"
            )
        )
        return

    for score, uid in candidates:
        view = View(timeout=None)
        btn = Button(label=f"Pick ❤️ ({score})", style=discord.ButtonStyle.success)

        async def pick_cb(i: discord.Interaction, target=uid):
            if i.user.id != interaction.user.id:
                return

            ticket = get_ticket(target, i.guild)
            if ticket:
                await ticket.send(
                    content=f"<@{target}>",
                    embed=make_embed(
                        "💌 Someone Is Interested!",
                        f"<@{interaction.user.id}> is interested in you 💖"
                    ),
                    view=AcceptDeclineView(interaction.user.id, target)
                )

            await i.response.send_message("💖 Interest sent!")

        btn.callback = pick_cb
        view.add_item(btn)

        await interaction.followup.send(
            embed=make_embed(
                "💖 Potential Match",
                f"<@{uid}> • Score: **{score}**"
            ),
            view=view
        )


# ================= ACCEPT / DECLINE =================
class AcceptDeclineView(View):
    def __init__(self, picker, target):
        super().__init__(timeout=None)
        self.picker = picker
        self.target = target

    @discord.ui.button(label="Accept ❤️", style=discord.ButtonStyle.success)
    async def accept(self, interaction: discord.Interaction, _):
        if interaction.user.id != self.target:
            return

        # notify picker ticket
        picker_ticket = get_ticket(self.picker, interaction.guild)
        if picker_ticket:
            await picker_ticket.send(
                embed=make_embed(
                    "💖 Accepted!",
                    f"<@{self.target}> accepted your interest.\nWaiting for Cupid approval 💘"
                )
            )

        await interaction.channel.send(
            content=f"<@&{CUPID_ROLE_ID}>",
            embed=make_embed(
                "💘 Mutual Interest",
                f"<@{self.picker}> and <@{self.target}> want to be matched."
            ),
            view=CupidApproveView(self.picker, self.target)
        )

    @discord.ui.button(label="Decline ❌", style=discord.ButtonStyle.danger)
    async def decline(self, interaction: discord.Interaction, _):
        if interaction.user.id != self.target:
            return

        picker_ticket = get_ticket(self.picker, interaction.guild)
        if picker_ticket:
            await picker_ticket.send(
                embed=make_embed(
                    "💔 Declined",
                    f"<@{self.target}> declined your interest."
                )
            )


# ================= CUPID APPROVAL =================
class CupidApproveView(View):
    def __init__(self, u1, u2):
        super().__init__(timeout=None)
        self.u1 = u1
        self.u2 = u2

    @discord.ui.button(label="Approve Match 💘", style=discord.ButtonStyle.success)
    async def approve(self, interaction: discord.Interaction, _):
        if CUPID_ROLE_ID not in [r.id for r in interaction.user.roles]:
            return

        c.execute(
            "INSERT INTO matches VALUES (?, ?, ?, CURRENT_TIMESTAMP)",
            (self.u1, self.u2, interaction.user.id)
        )
        conn.commit()

        embed = make_embed(
            "💘 Match Approved!",
            f"<@{self.u1}> and <@{self.u2}> are now officially matched 💖"
        )

        await interaction.channel.send(embed=embed)

        # send to both tickets
        for uid in (self.u1, self.u2):
            ticket = get_ticket(uid, interaction.guild)
            if ticket:
                await ticket.send(embed=embed)


# ================= PARTNER (PUBLIC) =================
@bot.tree.command(name="partner")
async def partner(interaction: discord.Interaction):
    partner = get_partner(interaction.user.id)
    if not partner:
        await interaction.response.send_message(
            embed=make_embed("💔 No Partner", "This user is not currently matched.")
        )
        return

    await interaction.response.send_message(
        embed=make_embed(
            "💖 Partner",
            f"<@{interaction.user.id}> is matched with <@{partner}> 💘"
        )
    )


# ================= UNPAIR =================
@bot.tree.command(name="unpair")
async def unpair(interaction: discord.Interaction):
    partner = get_partner(interaction.user.id)
    if not partner:
        await interaction.response.send_message(
            embed=make_embed("❌ Not Paired", "You are not currently matched.")
        )
        return

    await interaction.response.send_message(
        embed=make_embed(
            "⚠️ Unpair Request",
            f"<@{interaction.user.id}> wants to unpair with <@{partner}>."
        ),
        view=UnpairConfirmView(interaction.user.id, partner)
    )


class UnpairConfirmView(View):
    def __init__(self, u1, u2):
        super().__init__(timeout=None)
        self.u1 = u1
        self.u2 = u2

    @discord.ui.button(label="Confirm Unpair 💔", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, _):
        await interaction.channel.send(
            content=f"<@&{CUPID_ROLE_ID}>",
            embed=make_embed(
                "💔 Unpair Approval Needed",
                f"<@{self.u1}> and <@{self.u2}> requested to unpair."
            ),
            view=CupidUnpairApproveView(self.u1, self.u2)
        )


class CupidUnpairApproveView(View):
    def __init__(self, u1, u2):
        super().__init__(timeout=None)
        self.u1 = u1
        self.u2 = u2

    @discord.ui.button(label="Approve Unpair 💔", style=discord.ButtonStyle.success)
    async def approve(self, interaction: discord.Interaction, _):
        if CUPID_ROLE_ID not in [r.id for r in interaction.user.roles]:
            return

        c.execute(
            "DELETE FROM matches WHERE (user1=? AND user2=?) OR (user1=? AND user2=?)",
            (self.u1, self.u2, self.u2, self.u1)
        )
        conn.commit()

        embed = make_embed(
            "💔 Unpaired",
            f"<@{self.u1}> and <@{self.u2}> are no longer matched."
        )

        await interaction.channel.send(embed=embed)

        # DM both users
        for uid in (self.u1, self.u2):
            user = interaction.guild.get_member(uid)
            if user:
                try:
                    await user.send(embed=embed)
                except:
                    pass


# ================= RUN =================
bot.run(TOKEN)

