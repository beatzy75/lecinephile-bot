import os
import json
import logging
from datetime import datetime, timedelta
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes
import requests
import stripe

# Configuration
TELEGRAM_TOKEN = os.getenv('TELEGRAM_TOKEN')
STRIPE_SECRET_KEY = os.getenv('STRIPE_SECRET_KEY')
TMDB_API_KEY = os.getenv('TMDB_API_KEY')
ADMIN_CHAT_ID = os.getenv('ADMIN_CHAT_ID')

stripe.api_key = STRIPE_SECRET_KEY

# Configuration logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Base de données simple (fichier JSON)
USERS_DB = 'users.json'
FILMS_DB = 'films.json'

# Textes multilingues
TEXTS = {
    'fr': {
        'welcome': "🎬 Bienvenue sur **Le Cinéphile** !\n\nDécouvrez des films classiques du domaine public.\n\n🆓 Gratuit : 1 film/semaine\n⭐ Premium (5€/mois) : catalogue complet de 500+ films\n\nCommandes :\n/film - Film de la semaine\n/catalogue - Voir le catalogue Premium\n/subscribe - S'abonner (5€/mois)\n/language - Changer la langue",
        'film_week': "🎬 Film de la semaine",
        'premium_only': "⭐ Ce contenu est réservé aux abonnés Premium.\n\n👉 /subscribe pour s'abonner (5€/mois)",
        'already_premium': "✅ Vous êtes déjà abonné Premium !",
        'subscribe_text': "⭐ Abonnement Premium - 5€/mois\n\n✨ Accès à 500+ films classiques\n✨ Nouveaux films chaque jour\n✨ Qualité HD quand disponible\n✨ Sans publicité\n\nCliquez ci-dessous pour vous abonner :",
        'payment_success': "✅ Paiement réussi ! Bienvenue parmi les membres Premium 🎉",
        'catalogue': "📚 Catalogue Premium\n\nChoisissez un genre :",
        'language_changed': "✅ Langue changée en Français"
    },
    'en': {
        'welcome': "🎬 Welcome to **Le Cinéphile**!\n\nDiscover classic public domain films.\n\n🆓 Free: 1 film/week\n⭐ Premium (€5/month): full catalog of 500+ films\n\nCommands:\n/film - Film of the week\n/catalogue - View Premium catalog\n/subscribe - Subscribe (€5/month)\n/language - Change language",
        'film_week': "🎬 Film of the week",
        'premium_only': "⭐ This content is for Premium subscribers only.\n\n👉 /subscribe to subscribe (€5/month)",
        'already_premium': "✅ You are already a Premium subscriber!",
        'subscribe_text': "⭐ Premium Subscription - €5/month\n\n✨ Access to 500+ classic films\n✨ New films every day\n✨ HD quality when available\n✨ Ad-free\n\nClick below to subscribe:",
        'payment_success': "✅ Payment successful! Welcome to Premium 🎉",
        'catalogue': "📚 Premium Catalog\n\nChoose a genre:",
        'language_changed': "✅ Language changed to English"
    }
}

# Films domaine public populaires (base de départ)
PUBLIC_DOMAIN_FILMS = [
    {"title": "Night of the Living Dead", "year": 1968, "director": "George Romero", "genre": "horror", "imdb": "tt0063350"},
    {"title": "Carnival of Souls", "year": 1962, "director": "Herk Harvey", "genre": "horror", "imdb": "tt0055830"},
    {"title": "Le Voyage dans la Lune", "year": 1902, "director": "Georges Méliès", "genre": "scifi", "imdb": "tt0000417"},
    {"title": "Nosferatu", "year": 1922, "director": "F.W. Murnau", "genre": "horror", "imdb": "tt0013442"},
    {"title": "Metropolis", "year": 1927, "director": "Fritz Lang", "genre": "scifi", "imdb": "tt0017136"},
    {"title": "The Cabinet of Dr. Caligari", "year": 1920, "director": "Robert Wiene", "genre": "horror", "imdb": "tt0010323"},
    {"title": "His Girl Friday", "year": 1940, "director": "Howard Hawks", "genre": "comedy", "imdb": "tt0032599"},
    {"title": "The Little Shop of Horrors", "year": 1960, "director": "Roger Corman", "genre": "comedy", "imdb": "tt0054033"},
    {"title": "Plan 9 from Outer Space", "year": 1959, "director": "Ed Wood", "genre": "scifi", "imdb": "tt0052077"},
    {"title": "Reefer Madness", "year": 1936, "director": "Louis J. Gasnier", "genre": "drama", "imdb": "tt0028346"}
]

# Utilitaires
def load_json(filename):
    try:
        with open(filename, 'r') as f:
            return json.load(f)
    except FileNotFoundError:
        return {}

def save_json(filename, data):
    with open(filename, 'w') as f:
        json.dump(data, f, indent=2)

def get_user_language(user_id):
    users = load_json(USERS_DB)
    return users.get(str(user_id), {}).get('language', 'fr')

def set_user_language(user_id, lang):
    users = load_json(USERS_DB)
    if str(user_id) not in users:
        users[str(user_id)] = {}
    users[str(user_id)]['language'] = lang
    save_json(USERS_DB, users)

def is_premium(user_id):
    users = load_json(USERS_DB)
    user = users.get(str(user_id), {})
    if not user.get('premium'):
        return False
    expiry = datetime.fromisoformat(user.get('premium_until', '2000-01-01'))
    return datetime.now() < expiry

def set_premium(user_id, months=1):
    users = load_json(USERS_DB)
    if str(user_id) not in users:
        users[str(user_id)] = {}
    expiry = datetime.now() + timedelta(days=30*months)
    users[str(user_id)]['premium'] = True
    users[str(user_id)]['premium_until'] = expiry.isoformat()
    save_json(USERS_DB, users)

def get_film_metadata(imdb_id, lang='fr'):
    """Récupère métadonnées TMDb"""
    try:
        url = f"https://api.themoviedb.org/3/find/{imdb_id}"
        params = {
            'api_key': TMDB_API_KEY,
            'external_source': 'imdb_id',
            'language': lang
        }
        response = requests.get(url, params=params)
        data = response.json()
        
        if data.get('movie_results'):
            movie = data['movie_results'][0]
            return {
                'title': movie.get('title'),
                'overview': movie.get('overview'),
                'poster': f"https://image.tmdb.org/t/p/w500{movie['poster_path']}" if movie.get('poster_path') else None,
                'rating': movie.get('vote_average')
            }
    except Exception as e:
        logger.error(f"Erreur TMDb: {e}")
    return None

def get_archive_link(title, year):
    """Génère lien Archive.org (recherche automatique)"""
    search_query = f"{title} {year}".replace(' ', '+')
    return f"https://archive.org/search.php?query={search_query}&and[]=mediatype%3A%22movies%22"

# Handlers
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    lang = get_user_language(user_id)
    
    await update.message.reply_text(
        TEXTS[lang]['welcome'],
        parse_mode='Markdown'
    )

async def film_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    lang = get_user_language(user_id)
    
    # Film de la semaine (gratuit)
    film = PUBLIC_DOMAIN_FILMS[0]
    metadata = get_film_metadata(film['imdb'], lang)
    archive_link = get_archive_link(film['title'], film['year'])
    
    text = f"🎬 **{TEXTS[lang]['film_week']}**\n\n"
    if metadata:
        text += f"**{metadata['title']}** ({film['year']})\n"
        text += f"🎬 {film['director']}\n"
        text += f"⭐ {metadata['rating']}/10\n\n"
        text += f"{metadata['overview']}\n\n"
    else:
        text += f"**{film['title']}** ({film['year']})\n"
        text += f"🎬 {film['director']}\n\n"
    
    text += f"🔗 [Regarder sur Archive.org]({archive_link})"
    
    keyboard = [[InlineKeyboardButton("⭐ Devenir Premium", callback_data="subscribe")]]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await update.message.reply_text(text, parse_mode='Markdown', reply_markup=reply_markup)

async def catalogue_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    lang = get_user_language(user_id)
    
    if not is_premium(user_id):
        keyboard = [[InlineKeyboardButton("⭐ S'abonner", callback_data="subscribe")]]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await update.message.reply_text(
            TEXTS[lang]['premium_only'],
            reply_markup=reply_markup
        )
        return
    
    # Catalogue par genre
    keyboard = [
        [InlineKeyboardButton("🧟 Horreur", callback_data="genre_horror")],
        [InlineKeyboardButton("🚀 Science-Fiction", callback_data="genre_scifi")],
        [InlineKeyboardButton("😂 Comédie", callback_data="genre_comedy")],
        [InlineKeyboardButton("🎭 Drame", callback_data="genre_drama")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await update.message.reply_text(
        TEXTS[lang]['catalogue'],
        reply_markup=reply_markup
    )

async def subscribe_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    lang = get_user_language(user_id)
    
    if is_premium(user_id):
        await update.message.reply_text(TEXTS[lang]['already_premium'])
        return
    
    # Créer lien paiement Stripe
    try:
        checkout_session = stripe.checkout.Session.create(
            payment_method_types=['card'],
            line_items=[{
                'price_data': {
                    'currency': 'eur',
                    'product_data': {
                        'name': 'Le Cinéphile Premium',
                        'description': 'Abonnement mensuel'
                    },
                    'unit_amount': 500,
                    'recurring': {
                        'interval': 'month'
                    }
                },
                'quantity': 1,
            }],
            mode='subscription',
            success_url=f'https://t.me/your_bot?start=success_{user_id}',
            cancel_url='https://t.me/your_bot?start=cancel',
            client_reference_id=str(user_id)
        )
        
        keyboard = [[InlineKeyboardButton("💳 Payer (5€/mois)", url=checkout_session.url)]]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await update.message.reply_text(
            TEXTS[lang]['subscribe_text'],
            reply_markup=reply_markup
        )
    except Exception as e:
        logger.error(f"Erreur Stripe: {e}")
        await update.message.reply_text("❌ Erreur lors de la création du paiement.")

async def language_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [
        [InlineKeyboardButton("🇫🇷 Français", callback_data="lang_fr")],
        [InlineKeyboardButton("🇬🇧 English", callback_data="lang_en")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text("Choose language / Choisir la langue:", reply_markup=reply_markup)

async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    user_id = query.from_user.id
    lang = get_user_language(user_id)
    data = query.data
    
    if data.startswith('lang_'):
        new_lang = data.split('_')[1]
        set_user_language(user_id, new_lang)
        await query.edit_message_text(TEXTS[new_lang]['language_changed'])
    
    elif data == 'subscribe':
        await subscribe_command(query, context)
    
    elif data.startswith('genre_'):
        genre = data.split('_')[1]
        films = [f for f in PUBLIC_DOMAIN_FILMS if f['genre'] == genre]
        
        text = f"🎬 Films {genre.upper()}\n\n"
        for film in films[:5]:
            metadata = get_film_metadata(film['imdb'], lang)
            title = metadata['title'] if metadata else film['title']
            text += f"• {title} ({film['year']})\n"
        
        await query.edit_message_text(text, parse_mode='Markdown')

def main():
    app = Application.builder().token(TELEGRAM_TOKEN).build()
    
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("film", film_command))
    app.add_handler(CommandHandler("catalogue", catalogue_command))
    app.add_handler(CommandHandler("subscribe", subscribe_command))
    app.add_handler(CommandHandler("language", language_command))
    app.add_handler(CallbackQueryHandler(button_callback))
    
    logger.info("Bot démarré")
    app.run_polling()

if __name__ == '__main__':
    main()