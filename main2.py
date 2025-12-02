import discord
from discord.ext import commands
import asyncio
import random
from collections import defaultdict
import cv2
import os
from config import *

intents = discord.Intents.default()
intents.members = True 
intents.message_content = True
bot = commands.Bot(command_prefix=".", intents=intents)

# Global olarak oyun verilerini saklamak için
ACTIVE_GAMES = {}

# ------------------------------------------------
# MODAL: Oyuncunun cevapları yazdığı pencere
# ------------------------------------------------
class OyunModal(discord.ui.Modal):
    def __init__(self, harf: str, message_id: int):
        super().__init__(title=f"İsim Şehir Hayvan ({harf})")
        self.message_id = message_id
        
        self.isim = discord.ui.TextInput(label=f"{harf} ile başlayan İsim")
        self.sehir = discord.ui.TextInput(label=f"{harf} ile başlayan Şehir")
        self.hayvan = discord.ui.TextInput(label=f"{harf} ile başlayan Hayvan")
        self.bitki = discord.ui.TextInput(label=f"{harf} ile başlayan Bitki")
        self.esya = discord.ui.TextInput(label=f"{harf} ile başlayan Eşya")

        self.add_item(self.isim)
        self.add_item(self.sehir)
        self.add_item(self.hayvan)
        self.add_item(self.bitki)
        self.add_item(self.esya)

    async def on_submit(self, interaction: discord.Interaction):
        game_data = ACTIVE_GAMES.get(self.message_id)
        if not game_data:
            await interaction.response.send_message("❌ Bu oyun verisi bulunamadı!", ephemeral=True)
            return

        # Cevapları kaydet
        user_id = interaction.user.id
        # Cevapları temizle ve kaydet
        game_data['answers'][user_id] = {
            'isim': self.isim.value.strip(),
            'sehir': self.sehir.value.strip(),
            'hayvan': self.hayvan.value.strip(),
            'bitki': self.bitki.value.strip(),
            'esya': self.esya.value.strip(),
        }

        cevaplar = (
            f"**İsim:** {self.isim.value}\n"
            f"**Şehir:** {self.sehir.value}\n"
            f"**Hayvan:** {self.hayvan.value}\n"
            f"**Bitki:** {self.bitki.value}\n"
            f"**Eşya:** {self.esya.value}"
        )

        await interaction.response.send_message(
            f"✅ **{interaction.user.display_name}**, cevapların kaydedildi!\n\n{cevaplar}",
            ephemeral=True
        )


# ------------------------------------------------
# KATILIM VIEW
# ------------------------------------------------
class JoinGameView(discord.ui.View):
    def __init__(self, message_id: int, channel_id: int, harf: str):
        super().__init__(timeout=None)
        self.message_id = message_id
        self.channel_id = channel_id
        
        # Oyun verisini başlat
        ACTIVE_GAMES[message_id] = {
            'harf': harf,
            'participants': set(),
            'answers': {},
            'channel_id': channel_id
        }

    async def get_message(self, bot):
        channel = bot.get_channel(self.channel_id)
        if channel:
            try:
                return await channel.fetch_message(self.message_id)
            except discord.NotFound:
                return None
        return None

    @discord.ui.button(label="Oyuna Gir", style=discord.ButtonStyle.green)
    async def join_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        user = interaction.user
        game_data = ACTIVE_GAMES.get(self.message_id)

        if not game_data:
            await interaction.response.send_message("❌ Oyun verisi bulunamadı!", ephemeral=True)
            return

        if user.id in game_data['participants']:
            await interaction.response.send_message("❌ Zaten oyuna katıldın!", ephemeral=True)
            return

        game_data['participants'].add(user.id) # Katılımcı setine ekle

        msg = await self.get_message(interaction.client)
        if not msg or not msg.embeds:
            await interaction.response.send_message("❌ Oyun mesajı bulunamadı/Embed yok!", ephemeral=True)
            return

        embed = msg.embeds[0]
        
        participant_list = "\n".join(f"<@{i}>" for i in game_data['participants'])
        
        embed.set_field_at(
            1,
            name=f"👥 Katılanlar ({len(game_data['participants'])})",
            value=participant_list or "Henüz kimse yok",
            inline=False
        )

        await interaction.response.send_message("✅ Oyuna katıldın!", ephemeral=True)

        await msg.edit(embed=embed)


# ------------------------------------------------
# CEVAPLAMA VIEW
# ------------------------------------------------
class AnswerGameView(discord.ui.View):
    def __init__(self, message_id: int):
        super().__init__(timeout=None)
        self.message_id = message_id
        
    @discord.ui.button(label="Cevapla", style=discord.ButtonStyle.blurple)
    async def answer(self, interaction: discord.Interaction, button: discord.ui.Button):
        user = interaction.user
        game_data = ACTIVE_GAMES.get(self.message_id)

        if not game_data:
            await interaction.response.send_message("❌ Oyun verisi bulunamadı!", ephemeral=True)
            return
        
        katılanlar = game_data['participants']
        cevaplananlar = game_data['answers'].keys()
        
        if user.id not in katılanlar:
            await interaction.response.send_message("❌ Oyuna katılmadın!", ephemeral=True)
            return

        if user.id in cevaplananlar:
            await interaction.response.send_message("❌ Zaten cevap gönderdin! Yeniden gönderirseniz önceki cevabınızın üzerine yazılır.", ephemeral=True)
            # return # Kullanıcının cevabını düzenlemesine izin vermek için 'return' kaldırıldı.

        harf = game_data['harf']
        await interaction.response.send_modal(OyunModal(harf, self.message_id))


# ------------------------------------------------
# PUANLAMA FONKSİYONU
# ------------------------------------------------
def calculate_scores(game_data, bot):
    harf = game_data['harf']
    answers = game_data['answers']
    
    # Kategori bazında tüm cevapları topla
    all_category_answers = defaultdict(list)
    for user_id, user_answers in answers.items():
        for category, answer in user_answers.items():
            if answer: # Boş olmayan cevapları al
                all_category_answers[category].append((user_id, answer))

    # Puanları hesapla
    player_scores = defaultdict(lambda: {'answers': {}, 'total_score': 0})

    for category, submissions in all_category_answers.items():
        # Cevapları normalleştir: Küçük harf, boşlukları kaldır (karşılaştırma için)
        normalized_submissions = [
            (user_id, answer.lower().replace(" ", ""), answer)
            for user_id, answer in submissions
        ]

        # Tekrarlanan cevapları bul
        counts = defaultdict(int)
        for _, normalized_answer, _ in normalized_submissions:
            counts[normalized_answer] += 1
            
        # Puanlama
        for user_id, normalized_answer, original_answer in normalized_submissions:
            score = 0
            
            # Harf kontrolü: İlk karakterin harf ile başlayıp başlamadığı
            is_valid_letter = original_answer.strip().upper().startswith(harf)

            if not is_valid_letter:
                score = 0 # Harf uymuyorsa 0 puan
            elif counts[normalized_answer] == 1:
                score = 10 # Benzersiz cevap
            else:
                score = 5 # Tekrarlanan cevap

            # Kaydet
            player_scores[user_id]['answers'][category] = (original_answer, score)
            player_scores[user_id]['total_score'] += score
            
    return player_scores

# ------------------------------------------------
# SONUÇ TABLOSU OLUŞTURMA FONKSİYONU
# ------------------------------------------------
def create_results_embed(player_scores, harf, bot):
    # Toplam puanlara göre sırala (yüksekten düşüğe)
    sorted_scores = sorted(player_scores.items(), key=lambda item: item[1]['total_score'], reverse=True)
    
    embed = discord.Embed(
        title=f"🏆 İsim Şehir Hayvan - SONUÇLAR ({harf})",
        description="Puanlama: **10 Puan** (Benzersiz Cevap) | **5 Puan** (Tekrarlanan Cevap) | **0 Puan** (Harfe Uymayan)",
        color=0xf1c40f # Altın rengi
    )
    
    if not sorted_scores:
        embed.description += "\n\nHiç kimse cevap göndermedi."
        return embed

    # Her oyuncu için bir alan ekle
    for user_id, score_data in sorted_scores:
        user = bot.get_user(user_id)
        display_name = user.display_name if user else f"Kullanıcı ({user_id})"
        total_score = score_data['total_score']
        answers = score_data['answers']
        
        # Cevap detaylarını oluştur
        details = []
        categories = ['isim', 'sehir', 'hayvan', 'bitki', 'esya']
        for category in categories:
            # Eğer cevap yoksa boş göster
            if category not in answers:
                details.append(f"*{category.capitalize()}:* **-** (0)")
                continue
                
            answer, score = answers[category]
            # Hata varsa (0 puan) belirtmek için
            prefix = "❌" if score == 0 and not answer.strip().upper().startswith(harf) else ""

            details.append(f"*{category.capitalize()}:* {prefix} **{answer}** ({score} Puan)")
            
        field_value = "\n".join(details)
        
        # Kullanıcı adına toplam puanı ekle
        embed.add_field(
            name=f"🥇 {display_name} - TOPLAM: {total_score} Puan",
            value=field_value,
            inline=False
        )

    return embed

# ------------------------------------------------
# /oyna KOMUTU
# ------------------------------------------------
@bot.tree.command(name="oyna", description="İsim Şehir Hayvan oyunu başlat")
async def oyna(interaction: discord.Interaction):
    
    # Kanalda aktif oyun kontrolü
    if interaction.channel.id in [game.get('channel_id') for game in ACTIVE_GAMES.values() if game.get('channel_id')]:
        await interaction.response.send_message("❌ Bu kanalda zaten aktif bir oyun var. Lütfen bitmesini bekleyin.", ephemeral=True)
        return

    katılım_süre = 15
    cevaplama_süre = 90

    harfler = "ABCÇDEFGĞHIİJKLMNOÖPRSŞTUÜVYZ"
    seçilen_harf = random.choice(harfler)

    # --- 1. KATILIM AŞAMASI ---
    katılım_embed = discord.Embed(
        title="🎮 İsim Şehir Hayvan - KATILIM BAŞLADI!",
        description="Aşağıdaki butona basarak oyuna katıl.",
        color=0x2ecc71
    )

    katılım_embed.add_field(name="⏳ Kalan Süre", value=f"{katılım_süre} saniye", inline=False)
    katılım_embed.add_field(name="👥 Katılanlar", value="Henüz kimse yok", inline=False)

    await interaction.response.send_message(embed=katılım_embed)
    msg = await interaction.original_response()

    join_view = JoinGameView(msg.id, msg.channel.id, seçilen_harf)
    await msg.edit(view=join_view)

    # GERİ SAYIM (KATILIM)
    süre = katılım_süre
    while süre > 0:
        await asyncio.sleep(1)
        süre -= 1

        try:
            cur_msg = await interaction.channel.fetch_message(msg.id)
            emb = cur_msg.embeds[0]
            emb.set_field_at(0, name="⏳ Kalan Süre", value=f"{süre} saniye", inline=False)
            await cur_msg.edit(embed=emb, view=join_view)
        except:
            break

    # --- 2. CEVAP AŞAMASI ---
    game_data = ACTIVE_GAMES.get(msg.id)
    if not game_data or not game_data['participants']:
        # Katılımcı yoksa oyunu bitir
        if msg.id in ACTIVE_GAMES:
            del ACTIVE_GAMES[msg.id]
        await interaction.followup.send("❌ Katılım süresi doldu. Yeterli oyuncu katılımı olmadığı için oyun iptal edildi.")
        return

    try:
        final_msg = await interaction.channel.fetch_message(msg.id)
    except:
        if msg.id in ACTIVE_GAMES:
            del ACTIVE_GAMES[msg.id]
        return

    # Cevaplama Embed'i
    cevap_embed = discord.Embed(
        title="📝 İsim Şehir Hayvan - CEVAPLAMA BAŞLADI!",
        description=f"Harf: **{seçilen_harf}**\nYukarıdaki **Cevapla** butonuna basarak cevaplarını gönder.",
        color=0x3498db # Mavi
    )
    cevap_embed.add_field(name="⏳ Kalan Süre", value=f"{cevaplama_süre} saniye", inline=False)
    cevap_embed.add_field(
        name="👥 Katılanlar", 
        value="\n".join(f"<@{i}>" for i in game_data['participants']), 
        inline=False
    )
    
    answer_view = AnswerGameView(msg.id)

    # Katılım mesajını Cevaplama mesajına dönüştür
    await final_msg.edit(embed=cevap_embed, view=answer_view)

    # GERİ SAYIM (CEVAPLAMA)
    süre = cevaplama_süre
    while süre > 0:
        await asyncio.sleep(1)
        süre -= 1
        
        try:
            # Her saniye mesajı güncelle
            cur_msg = await interaction.channel.fetch_message(msg.id)
            emb = cur_msg.embeds[0]
            emb.set_field_at(0, name="⏳ Kalan Süre", value=f"{süre} saniye", inline=False)
            await cur_msg.edit(embed=emb, view=answer_view)
        except:
            break
    
    # --- 3. PUANLAMA VE SONUÇ AŞAMASI ---
    
    # Cevaplama süresi bittiğinde, eski butonu devre dışı bırak.
    await final_msg.edit(content="🚨 Süre doldu! Cevaplar kabul edilmiyor.", view=None)

    # Puanlamayı yap
    player_scores = calculate_scores(game_data, bot)

    # Sonuç embed'ini oluştur
    results_embed = create_results_embed(player_scores, seçilen_harf, bot)

    # Sonuçları YENİ BİR MESAJ olarak gönder (2. isteğiniz)
    await interaction.followup.send(embed=results_embed)
    
    # Oyunu global listeden sil
    if msg.id in ACTIVE_GAMES:
        del ACTIVE_GAMES[msg.id]

# ------------------------------------------------
# BOT AÇILIŞI
# ------------------------------------------------
@bot.event
async def on_ready():
    print("Bot hazır! Slash komutları senkronize ediliyor...")
    try:
        await bot.tree.sync()
    except Exception as e:
        print(f"Hata oluştu: {e}")
    print("Slash komutları yüklendi:", bot.user)

oyunlar = {}

def blur_image(img, level):
    amount = {4: 75,3: 55, 2: 35, 1: 15}[level]
    return cv2.GaussianBlur(img, (amount, amount), 0)

def save_temp(img, name):
    yol = f"temp/{name}"
    cv2.imwrite(yol, img)
    return yol

@bot.command()
async def basla(ctx):
    klasor = "images"
    dosyalar = os.listdir(klasor)
    secilen = random.choice(dosyalar)
    temiz_yol = os.path.join(klasor, secilen)

    img = cv2.imread(temiz_yol)

    oyunlar[ctx.author.id] = {
        "dosya": secilen,
        "cevap": os.path.splitext(secilen)[0].lower(),
        "hak": 2,
        "img": img
    }

    blur = blur_image(img, 4)
    yol = save_temp(blur, f"{ctx.author.id}.jpg")

    await ctx.send("fotoğrafın bu (level4):", file=discord.File(yol))

@bot.command()
async def tahmin(ctx, *, cevap):
    uid = ctx.author.id

    if not cevap:
        return await ctx.send(".oyna .... yazarak tahminde bulun")
    
    oyun = oyunlar[uid]
    dogru = cevap.lower().strip()

    if dogru == oyun["cevap"]:
        temiz_yol = os.path.join("images", oyun["dosya"])
        await ctx.send(f"aferin doğru yaptın gurur duyulası bir insansın \nCevap: {oyun['cevap']}",
                       file=discord.File(temiz_yol))
        del oyunlar[uid]
        return

    oyun["hak"] -= 1

    if oyun["hak"] == 0:
        temiz_yol = os.path.join("images", oyun["dosya"])
        await ctx.send(" körsün galiba kaybettin")
        await ctx.send(f"Fotoğraf: {oyun['cevap']}", file=discord.File(temiz_yol))
        del oyunlar[uid]
        return

    blur_level = oyun["hak"]  
    blur = blur_image(oyun["img"], blur_level)
    yol = save_temp(blur, f"{uid}.jpg")

    await ctx.send(f"Yanlıştı kalan hak: {oyun['hak']}):",
                   file=discord.File(yol))

bot.run(TOKEN)