import json
import os
import re
import discord
from bs4 import BeautifulSoup
from discord.ext import commands, tasks
import requests
from flask import Flask
from threading import Thread

# --- MINI SERVEUR FLASK POUR OUVRIR UN PORT SUR RENDER ---
app = Flask('')

@app.route('/')
def home():
    return "Le bot WoWs est bien en ligne !"

def run():
    # Render fournit automatiquement un port via os.environ.get("PORT")
    port = int(os.environ.get("PORT", 8080))
    app.run(host='0.0.0.0', port=port)

def keep_alive():
    t = Thread(target=run)
    t.start()
# ---------------------------------------------------------

if __name__ == "__main__":
    # 1. Lance le serveur web en arrière-plan (ouvre le port pour Render)
    keep_alive()
    # 2. Lance le bot Discord
    bot.run(TOKEN)

# 🔐 TOKEN Railway
TOKEN = os.getenv("DISCORD_TOKEN")

if not TOKEN:
    raise ValueError("DISCORD_TOKEN manquant")

# 📌 Channel Discord
CHANNEL_ID = os.getenv("channel")

if not CHANNEL_ID:
    raise ValueError("CHANNEL_ID manquant")

DATA_FILE = "data.json"
ROLE_ID = 1566475790965809243
BLOG_URL = "https://www.wows-gamer-blog.com/2023/10/bonus-codes.html"

intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents)


def load_last_entry():
    if not os.path.exists(DATA_FILE):
        return None
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            return json.load(f).get("last_entry")
    except Exception:
        return None


def save_last_entry(entry_id):
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump({"last_entry": entry_id}, f, ensure_ascii=False, indent=2)


def detect_servers(header_line, block_text):
    text = (header_line + " " + block_text).lower()
    if "all regions" in text or "all servers" in text:
        return ["NA", "EU", "Asia"]
    servers = []
    if "na server" in text or "usa region" in text:
        servers.append("NA")
    if "eu server" in text or "eu region" in text:
        servers.append("EU")
    if "asia server" in text or "asia region" in text or "asia only" in text:
        servers.append("Asia")
    return servers if servers else ["NA", "EU", "Asia"]


def get_all_entries():
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

    try:
        r = requests.get(BLOG_URL, headers=headers, timeout=10)
        r.raise_for_status()
    except Exception as e:
        print(f"❌ Erreur HTTP Scraper: {e}")
        return []

    soup = BeautifulSoup(r.text, "html.parser")
    article = soup.find("div", class_="post-body") or soup
    lines = [line.strip() for line in article.get_text("\n").splitlines() if line.strip()]

    results = []
    blacklist = {
        "HOME", "SEARCH", "DISCORD", "TWITCH", "YOUTUBE", "CLICK", "HERE",
        "REWARD", "REWARDS", "EXPIRES", "SHARE", "TAGS", "TRANSLATE"
    }

    # Motif des en-têtes d'annonces sur ce blog (ex: "Festive Gift: All Regions (December 3, 2026)" ou "New Bonus Code: All Regions...")
    header_pattern = re.compile(
        r"^.+?:\s*(?:All Regions|EU Region Only|Asia Region Only|Asia Only|USA Region Only).*$",
        re.IGNORECASE
    )

    header_indices = [i for i, line in enumerate(lines) if header_pattern.match(line)]

    for idx, start_i in enumerate(header_indices):
        end_i = header_indices[idx + 1] if idx + 1 < len(header_indices) else min(start_i + 35, len(lines))
        header_line = lines[start_i]
        block_lines = lines[start_i + 1:end_i]
        block_text = "\n".join(block_lines)

        # 1. Recherche d'un éventuel code alphanumérique dans ce bloc
        found_code = None
        code_line_index = -1
        for offset, line in enumerate(block_lines):
            if re.match(r"^[A-Z0-9]{6,20}$", line) and line not in blacklist:
                found_code = line
                code_line_index = offset
                break

        # 2. Extraction des instructions (si ce n'est pas un simple code)
        instructions = None
        if not found_code:
            instr_lines = []
            for line in block_lines:
                if re.match(r"^Rewards?:", line, re.IGNORECASE):
                    break
                if line not in ["Follow the instructions", "Watch the Video", "CLICK THE LINK BELOW"]:
                    instr_lines.append(line)
            if instr_lines:
                # Limite à 600 caractères pour éviter de surcharger Discord sur les très longs guides
                raw_instr = "\n".join(instr_lines)
                instructions = raw_instr[:600] + ("..." if len(raw_instr) > 600 else "")

        # 3. Extraction de la récompense (Reward / Rewards)
        reward = "Non spécifiée"
        reward_match = re.search(
            r"Rewards?:\s*(.+?)(?=\n(?:Expires:|NA Server|EU Server|Asia Server|All Servers|Recent Bonus|$))",
            block_text,
            re.DOTALL | re.IGNORECASE
        )
        if reward_match:
            reward = reward_match.group(1).strip()

        # 4. Extraction de la date d'expiration
        expires = None
        exp_match = re.search(r"Expires:\s*(.+)", block_text, re.IGNORECASE)
        if exp_match:
            expires = exp_match.group(1).strip()

        servers = detect_servers(header_line, block_text)

        # Création d'un identifiant unique pour éviter de renvoyer la même alerte
        unique_id = found_code if found_code else header_line

        results.append({
            "id": unique_id,
            "title": header_line,
            "code": found_code,
            "instructions": instructions,
            "servers": servers,
            "reward": reward,
            "expires": expires
        })

    return results


def format_entry(entry):
    msg = [f"<@&{ROLE_ID}> 🚨 **{entry['title']}**"]

    if entry["code"]:
        msg.append(f"💥 **Code WoWs :** `{entry['code']}`")
    elif entry["instructions"]:
        msg.append(f"📋 **Instructions :**\n{entry['instructions']}")

    msg.append(f"🌐 **Serveurs :** {', '.join(entry['servers'])}")
    msg.append(f"🎁 **Reward :** {entry['reward']}")

    if entry["expires"]:
        msg.append(f"⏳ **Expire :** {entry['expires']}")

    msg.append(f"🔗 **Voir sur le site (images & liens) :** <{BLOG_URL}>")

    return "\n".join(msg)


@bot.event
async def on_ready():
    print(f"✅ Bot connecté : {bot.user}")

    channel = bot.get_channel(CHANNEL_ID)
    if not channel:
        try:
            channel = await bot.fetch_channel(CHANNEL_ID)
        except Exception as e:
            print(f"❌ Impossible de récupérer le salon : {e}")
            return

    entries = get_all_entries()
    if not entries:
        print("❌ Aucune entrée trouvée lors du scraping.")
        return

    newest = entries[0]
    last_id = load_last_entry()

    if last_id != newest["id"]:
        print(f"🚀 Nouveauté trouvée ({newest['id']}), envoi du message...")
        await channel.send("💾 **Démarrage du bot**\n" + format_entry(newest))
        save_last_entry(newest["id"])
    else:
        print("ℹ️ La dernière annonce est déjà à jour.")

    if not check_codes.is_running():
        check_codes.start()


@tasks.loop(minutes=10)
async def check_codes():
    channel = bot.get_channel(CHANNEL_ID)
    if not channel:
        return

    entries = get_all_entries()
    if entries:
        newest = entries[0]
        last_id = load_last_entry()

        if last_id != newest["id"]:
            await channel.send(format_entry(newest))
            save_last_entry(newest["id"])


if __name__ == "__main__":
    keep_alive()
    bot.run(TOKEN)
