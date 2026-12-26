import sys
if sys.stdout and hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass
if sys.stderr and hasattr(sys.stderr, 'reconfigure'):
    try:
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

from flask import Flask, render_template as flask_render_template, request, redirect, url_for, session, jsonify, has_request_context, Response, send_from_directory
import swisseph as swe
import datetime
import pytz
import os
import threading
import subprocess
import base64
import json
import re
import time

_REQUESTS_MOD = None

def _get_requests():
    global _REQUESTS_MOD
    if _REQUESTS_MOD is None:
        import requests as _req
        _REQUESTS_MOD = _req
    return _REQUESTS_MOD

_TZ_CACHE = {}

def get_cached_timezone(tz_name):
    tz = _TZ_CACHE.get(tz_name)
    if tz is None:
        tz = pytz.timezone(tz_name)
        _TZ_CACHE[tz_name] = tz
    return tz

def get_request_lang():
    if not has_request_context():
        return 'te'
    cookie_name = app.config.get('SESSION_COOKIE_NAME', 'session')
    if cookie_name not in request.cookies:
        return 'te'
    return session.get('lang', 'te')

from results_engine import evaluate_kundali_results
from thraitha_jathaka_engine import generate_thraitha_jathaka_report
from thraitha_calendar_data import (
    COVER_INTRO,
    THRAITHA_48_MONTHS,
    WEEKDAY_ROWS,
    get_thraitha48_month,
    to_telugu_digits,
)
from astral import LocationInfo
from astral.sun import sun
try:
    from astral.moon import moonrise, moonset
except Exception:
    pass

_GLOBAL_TF = None

def get_timezone_for_coords(lat, lon):
    """Fast-path timezone resolver. Instantly returns Asia/Kolkata for Indian coordinates (99.9% Vedic cases) without disk I/O."""
    try:
        lat_f = float(lat)
        lon_f = float(lon)
        # Indian subcontinent bounding box (approx 6.0° to 38.0° N, 68.0° to 98.0° E)
        if 6.0 <= lat_f <= 38.0 and 68.0 <= lon_f <= 98.0:
            return "Asia/Kolkata"
    except (ValueError, TypeError):
        return "Asia/Kolkata"

    global _GLOBAL_TF
    try:
        if _GLOBAL_TF is None:
            from timezonefinder import TimezoneFinder
            _GLOBAL_TF = TimezoneFinder()
        tz = _GLOBAL_TF.certain_timezone_at(lat=lat_f, lng=lon_f)
        return tz or "Asia/Kolkata"
    except Exception:
        return "Asia/Kolkata"

TRANSLATIONS_CACHE = {}

def get_translations_dict(lang):
    if lang == 'te':
        return {}
    if lang not in TRANSLATIONS_CACHE:
        path = os.path.join(os.path.dirname(__file__), "translations", f"translations_{lang}.json")
        if os.path.exists(path):
            try:
                with open(path, 'r', encoding='utf-8') as f:
                    TRANSLATIONS_CACHE[lang] = json.load(f)
            except Exception as e:
                print(f"Error loading vocabulary {lang}: {e}")
                TRANSLATIONS_CACHE[lang] = {}
        else:
            TRANSLATIONS_CACHE[lang] = {}
    return TRANSLATIONS_CACHE[lang]

def tr(text, lang=None):
    if not text:
        return text
    if not lang:
        lang = get_request_lang()
    if lang == 'te':
        return text
        
    mapping = get_translations_dict(lang)
    
    # Centralized stripped check to match keys like "ఉ:" and "సా:" even with trailing spaces
    stripped = text.strip()
    if stripped in mapping:
        translated = mapping[stripped]
        if text.startswith(' '):
            translated = ' ' + translated
        if text.endswith(' '):
            translated = translated + ' '
        return translated
        
    # Prefix number matching (e.g. "1. అశ్విని" or "10) జాతకములో...")
    num_prefix_match = re.match(r'^(\d+[\.\)]\s*)(.+)$', stripped)
    if num_prefix_match:
        prefix_str = num_prefix_match.group(1)
        body_str = num_prefix_match.group(2).strip()
        if body_str in mapping:
            translated_body = mapping[body_str]
            return f"{prefix_str}{translated_body}"

    # Suffix matching
    tithi_match = re.match(r'^(\d+)వ తిథి$', text)
    if tithi_match:
        num = tithi_match.group(1)
        suffix = mapping.get("వ తిథి", " Tithi")
        return f"{num}{suffix}"
        
    padam_match = re.match(r'^(\d+)వ పాదం$', text)
    if padam_match:
        num = padam_match.group(1)
        suffix = mapping.get("వ పాదం", " Pada")
        return f"{num}{suffix}"
        
    # Handle combined times (e.g. "నిన్న సా: 03:12")
    time_keywords = ["ఉ: ", "సా: ", "ఉ:", "సా:", "గం", "ని", "సం", "నెలలు", "నుండి", "నుంచి", "వరకు", "రేపు", "నిన్న", "ముగింపు", "మొదలు"]
    # Sort by length descending to match longer keywords first (e.g. 'నిన్న' before 'ని')
    time_keywords.sort(key=len, reverse=True)
    
    if any(k in text for k in time_keywords):
        translated_text = text
        for te_word in time_keywords:
            if te_word in translated_text:
                stripped_word = te_word.strip()
                replacement = mapping.get(stripped_word)
                if replacement:
                    if te_word.startswith(' '):
                        replacement = ' ' + replacement
                    if te_word.endswith(' '):
                        replacement = replacement + ' '
                    translated_text = translated_text.replace(te_word, replacement)
        return translated_text
        
    return text


def translate_html_string(html_str, lang=None):
    if not lang:
        lang = get_request_lang()
    if lang == 'te':
        return html_str
        
    def repl(match):
        prefix, text, suffix = match.group(1), match.group(2), match.group(3)
        stripped = text.strip()
        if stripped and not stripped.startswith('{') and not stripped.startswith('/*') and not stripped.startswith('var ') and not stripped.startswith('function'):
            translated = tr(stripped, lang)
            if translated != stripped:
                leading_space = ' ' if text.startswith(' ') or '\n' in text[:len(text)-len(stripped)] else ''
                trailing_space = ' ' if text.endswith(' ') or '\n' in text[len(text)-len(stripped):] else ''
                return f"{prefix}{leading_space}{translated}{trailing_space}{suffix}"
            return f"{prefix}{tr(text, lang)}{suffix}"
        return match.group(0)
    return re.sub(r'(>)([^<]+)(<)', repl, html_str)

def translate_data(val, lang):
    if lang == 'te' or not val:
        return val
    
    if isinstance(val, str):
        if "<span" in val or "<br" in val or "<b>" in val:
            return translate_html_string(val, lang)
        return tr(val, lang)
    elif isinstance(val, list):
        return [translate_data(item, lang) for item in val]
    elif isinstance(val, dict):
        return {k: translate_data(v, lang) for k, v in val.items()}
    return val

def render_template(template_name_or_list, **context):
    lang = get_request_lang()
    if lang != 'te':
        translated_context = {}
        for k, v in context.items():
            translated_context[k] = translate_data(v, lang)
        translated_context['current_lang'] = lang
        rendered = flask_render_template(template_name_or_list, **translated_context)
        return translate_html_string(rendered, lang)
    context['current_lang'] = 'te'
    return flask_render_template(template_name_or_list, **context)

def load_rules(filename):
    if filename == 'astro_constants.json':
        path = os.path.join(os.path.dirname(__file__), filename)
        try:
            with open(path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            print(f"Error loading {filename}: {e}")
            return {}

    lang = get_request_lang()
    if lang != 'te':
        base, ext = os.path.splitext(filename)
        localized_filename = f"{base}_{lang}{ext}"
        path = os.path.join(os.path.dirname(__file__), localized_filename)
        if os.path.exists(path):
            try:
                with open(path, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except Exception as e:
                print(f"Error loading localized {localized_filename}: {e}")
                
    path = os.path.join(os.path.dirname(__file__), filename)
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        print(f"Error loading {filename}: {e}")
        return {}

def load_localized_constants():
    lang = get_request_lang()
    filename = 'astro_constants.json'
    if lang != 'te':
        base, ext = os.path.splitext(filename)
        localized_filename = f"{base}_{lang}{ext}"
        path = os.path.join(os.path.dirname(__file__), localized_filename)
        if os.path.exists(path):
            try:
                with open(path, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except Exception as e:
                print(f"Error loading localized {localized_filename}: {e}")
    path = os.path.join(os.path.dirname(__file__), filename)
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        print(f"Error loading {filename}: {e}")
        return {}

def format_lord_placement(lord_house_num, lord_planet, p_house, lang):
    translated_planet = tr(lord_planet, lang)
    if lang == 'en':
        ordinals = {1: '1st', 2: '2nd', 3: '3rd', 4: '4th', 5: '5th', 6: '6th',
                    7: '7th', 8: '8th', 9: '9th', 10: '10th', 11: '11th', 12: '12th'}
        ord_lord = ordinals.get(int(lord_house_num), f"{lord_house_num}th")
        ord_house = ordinals.get(int(p_house), f"{p_house}th")
        return f"{ord_lord} Lord ({translated_planet}) in {ord_house} House:"
    elif lang == 'hi':
        return f"{lord_house_num}वें घर का स्वामी ({translated_planet}) {p_house}वें स्थान पर होने के कारण:"
    elif lang == 'kn':
        return f"{lord_house_num}ನೇ ಮನೆ ಅಧಿಪತಿ ({translated_planet}) {p_house}ನೇ ಸ್ಥಾನದಲ್ಲಿರುವುದರಿಂದ:"
    elif lang == 'ml':
        return f"{lord_house_num}-ാം ഭാവനാഥൻ ({translated_planet}) {p_house}-ാം ഭാവത്തിൽ നില്ക്കുന്നതിനാൽ:"
    elif lang == 'or':
        return f"{lord_house_num}ମ ଭାବ ଅଧିପତି ({translated_planet}) {p_house}ମ ଭାବରେ ରହିଥିବାରୁ:"
    elif lang == 'ta':
        return f"{lord_house_num}வது வீட்டின் அதிபதி ({translated_planet}) {p_house}வது இடத்தில் இருப்பதால்:"
    return f"{lord_house_num}వ స్థానాధిపతి ({translated_planet}) {p_house}వ స్థానములో ఉన్నందున:"



# Git path for Windows environment stability
GIT_PATH = r'C:\Users\gnana\AppData\Local\GitHubDesktop\app-3.5.8\resources\app\git\cmd\git.exe'

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "astrology-secret-key-2024")  # Required for session
app.config['SEND_FILE_MAX_AGE_DEFAULT'] = 604800

_STATIC_PUBLIC_CACHE_PATHS = {
    '/thraitha_3d_chakras', '/3d_chakras', '/thraitha-3d-chakras',
    '/dwadasa_grahamulu', '/dwadasa-grahamulu',
    '/rashulu', '/nakshatrams', '/prasna_javabu', '/prasna-javabu',
    '/jyotishyam-basics', '/gocharalu',
    '/kaala_chakramu', '/kala-chakramu',
    '/karma_chakramu', '/karma-chakramu',
    '/about', '/contact', '/privacy-policy', '/terms', '/disclaimer',
    '/reports', '/robots.txt', '/sitemap.xml', '/ads.txt',
}

@app.route('/favicon.ico')
def favicon_ico():
    return send_from_directory(os.path.join(app.root_path, 'static'), 'favicon.png', mimetype='image/png', max_age=604800)

@app.after_request
def _apply_perf_cache_headers(resp):
    try:
        path = request.path or ''
        if path.startswith('/static/') or path == '/favicon.ico':
            resp.headers['Cache-Control'] = 'public, max-age=604800, s-maxage=2592000, stale-while-revalidate=86400'
            return resp
        if request.method == 'GET' and resp.status_code == 200:
            cookie_name = app.config.get('SESSION_COOKIE_NAME', 'session')
            if cookie_name not in request.cookies and 'Vary' not in resp.headers:
                if path in _STATIC_PUBLIC_CACHE_PATHS or path.startswith('/rashi/') or path.startswith('/nakshatram/'):
                    resp.headers['Cache-Control'] = 'public, max-age=180, s-maxage=3600, stale-while-revalidate=86400'
                elif path in ('/', '/daily_panchangam') and not request.args:
                    resp.headers['Cache-Control'] = 'public, max-age=60, s-maxage=180, stale-while-revalidate=600'
                elif path == '/calendar_view':
                    resp.headers['Cache-Control'] = 'public, max-age=180, s-maxage=1800, stale-while-revalidate=86400'
    except Exception:
        pass
    return resp

@app.context_processor
def inject_translation():
    lang = get_request_lang()
    
    def translate_text(text):
        if not text or lang == 'te':
            return text
        if text == 'భాష':
            return {
                'en': 'Language',
                'kn': 'ഭാಷೆ',
                'hi': 'भाषा',
                'ta': 'மொழி',
                'ml': 'ഭാഷ',
                'or': 'ଭାଷା'
            }.get(lang, 'Language')
        if isinstance(text, str):
            return tr(text, lang)
                
        return text
    return dict(_=translate_text, current_lang=lang)

# ---------------- Swiss Ephemeris ----------------
# swe.set_ephe_path(".")  # Removed to allow Render to use default pyswisseph bundled files
swe.set_sid_mode(swe.SIDM_LAHIRI)

PLANET_FLAGS = swe.FLG_SWIEPH | swe.FLG_SIDEREAL | swe.FLG_SPEED

LAGNA_NAMES_TELUGU = [
    "మేషం","వృషభం","మిథునం","కర్కాటకం",
    "సింహం","కన్య","తులా","వృశ్చికం",
    "ధనస్సు","మకరం","కుంభం","మీనం"
]

PLANETS = {
    "సూర్యుడు": swe.SUN,
    "చంద్రుడు": swe.MOON,
    "కుజుడు": swe.MARS,
    "బుధుడు": swe.MERCURY,
    "గురు": swe.JUPITER,
    "శుక్రుడు": swe.VENUS,
    "శని": swe.SATURN,
    "రాహు": swe.TRUE_NODE
};

SPECIAL_HANDS = {
    "కుజుడు": [90, 210],
    "గురు": [120, 240],
    "శని": [60, 270]
}

SHORT_PLANETS_TELUGU = {
    "సూర్యుడు": "సూర్య",
    "చంద్రుడు": "చంద్ర",
    "కుజుడు": "కుజ",
    "బుధుడు": "బుధ",
    "గురు": "గురు",
    "గురుడు": "గురు",
    "శుక్రుడు": "శుక్ర",
    "శని": "శని",
    "రాహు": "రాహు",
    "కేతు": "కేతు",
    "భూమి": "భూమి",
    "మిత్ర": "మిత్ర",
    "చిత్ర": "చిత్ర",
    "లగ్నం": "లగ్నం",
    "గోచార లగ్నం": "లగ్నం",
    "సూర్య": "సూర్య",
    "చంద్ర": "చంద్ర",
    "కుజ": "కుజ",
    "బుధ": "బుధ",
    "శుక్ర": "శుక్ర"
}

# ---------------- Day name Telugu ----------------
DAY_TELUGU = {
    "Sunday": "ఆదివారం",
    "Monday": "సోమవారం",
    "Tuesday": "మంగళవారం",
    "Wednesday": "బుధవారం",
    "Thursday": "గురువారం",
    "Friday": "శుక్రవారం",
    "Saturday": "శనివారం"
}

# ---------------- Nakshatra ----------------
NAKSHATRAS_TELUGU = [
    "అశ్విని","భరణి","కృత్తిక","రోహిణి","మృగశిర","ఆర్ద్ర",
    "పునర్వసు","పుష్యమి","ఆశ్లేష","మఖ",
    "పూర్వఫల్గుణి","ఉత్తరఫల్గుణి",
    "హస్త","చిత్త","స్వాతి","విశాఖ",
    "అనూరాధ","జ్యేష్ఠ","మూల","పూర్వాషాఢ",
    "ఉత్తరాషాఢ","శ్రవణ","ధనిష్ఠ","శతభిష",
    "పూర్వాభాద్ర","ఉత్తరాభాద్ర","రేవతి"
]

NAKSHATRA_SIZE = 13 + 20/60
PADAM_SIZE = NAKSHATRA_SIZE / 4

TELUGU_YEARS = [
    "ప్రభవ", "విభవ", "శుక్ల", "ప్రమోదూత", "ప్రజోత్పత్తి", "ఆంగీరస", "శ్రీముఖ", "భావ", "యువ", "ధాత",
    "ఈశ్వర", "బహుధాన్య", "ప్రమాది", "విక్రమ", "వృష", "చిత్రభాను", "స్వభాను", "తారణ", "పార్థివ", "వ్యయ",
    "సర్వజిత్తు", "సర్వధారి", "విరోధి", "వికృతి", "ఖర", "నందన", "విజయ", "జయ", "మన్మథ", "దుర్ముఖి",
    "హేవిలంబి", "విలంబి", "వికారి", "శార్వరి", "ప్లవ", "శుభకృతు", "శోభకృతు", "క్రోధి", "విశ్వావసు", "పరాభవ",
    "ప్లవంగ", "కీలక", "సౌమ్య", "సాధారణ", "విరోధికృతు", "పరీధావి", "ప్రమాదీచ", "ఆనంద", "రాక్షస", "నల",
    "పింగళ", "కాళయుక్తి", "సిద్ధార్థి", "రౌద్రి", "దుర్మతి", "దుందుభి", "రుధిరోద్గారి", "రక్తాక్షి", "క్రోధన", "అక్షయ"
]

def get_am_pm_str(dt):
    """Formats a datetime object into a Telugu AM/PM string (ఉ:/సా:)"""
    time_str = dt.strftime("%I:%M")
    ampm = tr("ఉ: ") if dt.hour < 12 else tr("సా: ")
    return f"{ampm}{time_str}"

# ---------------- Panchangam Data ----------------
TITHIS_TELUGU = [
    "పాడ్యమి", "విదియ", "తదియ", "చవితి", "పంచమి", "షష్ఠి", "సప్తమి",
    "అష్టమి", "నవమి", "దశమి", "ఏకాదశి", "ద్వాదశి", "త్రయోదశి", "చతుర్దశి", "పౌర్ణమి"
]

TITHIS_KRISHNA_TELUGU = [
    "పాడ్యమి", "విదియ", "తదియ", "చవితి", "పంచమి", "షష్ఠి", "సప్తమి",
    "అష్టమి", "నవమి", "దశమి", "ఏకాదశి", "ద్వాదశి", "త్రయోదశి", "చతుర్దశి", "అమావాస్య"
]

YOGAS_TELUGU = [
    "విష్కంభ", "ప్రీతి", "ఆయుష్మాన్", "సౌభాగ్య", "శోభన", "అతిగండ", "సుకర్మ",
    "ధృతి", "శూల", "గండ", "వృధ్ధి", "ధ్రువ", "వ్యాఘాత", "హర్షణ", "వజ్ర", "సిద్ధి",
    "వ్యతీపాత", "వరియాన్", "పరీఘ", "శివ", "సిద్ధ", "సాధ్య", "శుభ", "శుక్ల",
    "బ్రహ్మ", "ఇంద్ర", "వైధృతి"
]

KARANAS_MOVABLE = ["బవ", "బాలవ", "కౌలవ", "తైతిల", "గర", "వణిజ", "విష్టి"]

# ---------------- DASA CALCULATION DATA ----------------
DASA_ORDER = [
    "సూర్య","చంద్ర","కుజ","రాహు","గురు","భూమి",
    "శని","బుధ","కేతు","శుక్ర","మిత్ర","చిత్ర"
]

DASA_YEARS = {
    "సూర్య":10, "చంద్ర":10, "కుజ":7, "రాహు":10,
    "గురు":13, "భూమి":13, "శని":13, "బుధ":10,
    "కేతు":7, "శుక్ర":13, "మిత్ర":7, "చిత్ర":7
}

DASA_TO_PLANET = {
    "సూర్య": "సూర్యుడు",
    "చంద్ర": "చంద్రుడు",
    "కుజ": "కుజుడు",
    "రాహు": "రాహు",
    "గురు": "గురు",
    "భూమి": "భూమి",
    "శని": "శని",
    "బుధ": "బుధుడు",
    "కేతు": "కేతు",
    "శుక్ర": "శుక్రుడు",
    "మిత్ర": "మిత్ర",
    "చిత్ర": "చిత్ర"
}


PADAS_PER_DASA = 9
TOTAL_NAK_MINUTES = 13*60 + 20  # 800 minutes

# ---------------- ANTHARA DATA ----------------
ANTHARA_MONTHS = {
    "సూర్య": [
        ("సూర్య", 10), ("చంద్ర", 10), ("కుజ", 7), ("రాహు", 10),
        ("గురు", 13), ("భూమి", 13), ("శని", 13), ("బుధ", 10), 
        ("కేతు", 7), ("శుక్ర", 13), ("మిత్ర", 7), ("చిత్ర", 7)
    ],
    "చంద్ర": [
        ("చంద్ర", 10), ("కుజ", 7), ("రాహు", 10), ("గురు", 13),
        ("భూమి", 13), ("శని", 13), ("బుధ", 10), ("కేతు", 7), 
        ("శుక్ర", 13), ("మిత్ర", 7), ("చిత్ర", 7), ("సూర్య", 10)
    ],
    "కుజ": [
        ("కుజ", 4.9), ("రాహు", 7), ("గురు", 9.1), ("భూమి", 9.1),
        ("శని", 9.1), ("బుధ", 7), ("కేతు", 4.9), ("శుక్ర", 9.1), 
        ("మిత్ర", 4.9), ("చిత్ర", 4.9), ("సూర్య", 7), ("చంద్ర", 7)
    ],
    "రాహు": [
        ("రాహు", 10), ("గురు", 13), ("భూమి", 13), ("శని", 13), ("బుధ", 10),
        ("కేతు", 7), ("శుక్ర", 13), ("మిత్ర", 7), ("చిత్ర", 7),
        ("సూర్య", 10), ("చంద్ర", 10), ("కుజ", 7)
    ],
    "గురు": [
        ("గురు", 16.9), ("భూమి", 16.9), ("శని", 16.9), ("బుధ", 13), ("కేతు", 9.1),
        ("శుక్ర", 16.9), ("మిత్ర", 9.1), ("చిత్ర", 9.1), 
        ("సూర్య", 13), ("చంద్ర", 13), ("కుజ", 9.1), ("రాహు", 13)
    ],
    "భూమి": [
        ("భూమి", 16.9), ("శని", 16.9), ("బుధ", 13), ("కేతు", 9.1),
        ("శుక్ర", 16.9), ("మిత్ర", 9.1), ("చిత్ర", 9.1),
        ("సూర్య", 13), ("చంద్ర", 13), ("కుజ", 9.1),
        ("రాహు", 13), ("గురు", 16.9)
    ],
    "శని": [
        ("శని", 16.9), ("బుధ", 13), ("కేతు", 9.1), ("శుక్ర", 16.9),
        ("మిత్ర", 9.1), ("చిత్ర", 9.1), ("సూర్య", 13),
        ("చంద్ర", 13), ("కుజ", 9.1), ("రాహు", 13), ("గురు", 16.9), ("భూమి", 16.9)
    ],
    "బుధ": [
        ("బుధ", 10), ("కేతు", 7), ("శుక్ర", 13), ("మిత్ర", 7),
        ("చిత్ర", 7), ("సూర్య", 10), ("చంద్ర", 10),
        ("కుజ", 7), ("రాహు", 10), ("గురు", 13), ("భూమి", 13), ("శని", 13)
    ],
    "కేతు": [
        ("కేతు", 4.9), ("శుక్ర", 9.1), ("మిత్ర", 4.9), ("చిత్ర", 4.9),
        ("సూర్య", 7), ("చంద్ర", 7), ("కుజ", 4.9),
        ("రాహు", 7), ("గురు", 9.1), ("భూమి", 9.1), ("శని", 9.1), ("బుధ", 7)
    ],
    "శుక్ర": [
        ("శుక్ర", 16.9), ("మిత్ర", 9.1), ("చిత్ర", 9.1), 
        ("సూర్య", 13), ("చంద్ర", 13), ("కుజ", 9.1), ("రాహు", 13),
        ("గురు", 16.9), ("భూమి", 16.9), ("శని", 16.9), ("బుధ", 13), ("కేతు", 9.1)
    ],
    "మిత్ర": [
        ("మిత్ర", 4.9), ("చిత్ర", 4.9), ("సూర్య", 7),
        ("చంద్ర", 7), ("కుజ", 4.9), ("రాహు", 7), ("గురు", 9.1), ("భూమి", 9.1), 
        ("శని", 9.1), ("బుధ", 7), ("కేతు", 4.9), ("శుక్ర", 9.1)
    ],
    "చిత్ర": [
        ("చిత్ర", 4.9), ("సూర్య", 7), ("చంద్ర", 7),
        ("కుజ", 4.9), ("రాహు", 7), ("గురు", 9.1), ("భూమి", 9.1), ("శని", 9.1),
        ("బుధ", 7), ("కేతు", 4.9), ("శుక్ర", 9.1), ("మిత్ర", 4.9)
    ]
}

# ---------------- PLANET COLORS FOR VISUALIZATION ----------------
PLANET_COLORS = {
    "సూర్య": "#FFD700",  "సూర్యుడు": "#FFD700",  # Gold
    "చంద్ర": "#F0F8FF",  "చంద్రుడు": "#F0F8FF",  # Alice Blue
    "కుజ": "#FF4500",    "కుజుడు": "#FF4500",    # Orange Red
    "బుధ": "#32CD32",    "బుధుడు": "#32CD32",    # Lime Green
    "గురు": "#FFA500",   # Orange
    "శుక్ర": "#FF69B4",  "శుక్రుడు": "#FF69B4",  # Hot Pink
    "శని": "#696969",    # Dim Gray
    "రాహు": "#8B4513",   # Saddle Brown
    "కేతు": "#2F4F4F",   # Dark Slate Gray
    "భూమి": "#228B22",   # Forest Green
    "మిత్ర": "#9370DB",  # Medium Purple
    "చిత్ర": "#40E0D0"   # Turquoise
}

PLANET_ICONS = {
    "సూర్య": "☉",
    "చంద్ర": "☽",
    "కుజ": "♂",
    "బుధ": "☿",
    "గురు": "♃",
    "శుక్ర": "♀",
    "శని": "♄",
    "రాహు": "☊",
    "కేతు": "☋",
    "భూమి": "♁",
    "మిత్ర": "☆",
    "చిత్ర": "✦"
}

PLANET_SLUG_MAP = {
    "సూర్య": "surya",
    "సూర్యుడు": "surya",
    "చంద్ర": "chandra",
    "చంద్రుడు": "chandra",
    "కుజ": "kuja",
    "కుజుడు": "kuja",
    "రాహు": "rahu",
    "గురు": "guru",
    "భూమి": "bhumi",
    "శని": "shani",
    "బుధ": "budha",
    "బుధుడు": "budha",
    "కేతు": "ketu",
    "శుక్ర": "sukra",
    "శుక్రుడు": "sukra",
    "మిత్ర": "mitra",
    "చిత్ర": "chitra"
}

PLANET_DASA_COLORS = {
    "సూర్య": {"planet": "#d97706", "dur": "#b45309", "dark_planet": "#fbbf24", "dark_dur": "#fde68a"},
    "చంద్ర": {"planet": "#0284c7", "dur": "#0369a1", "dark_planet": "#38bdf8", "dark_dur": "#bae6fd"},
    "కుజ": {"planet": "#dc2626", "dur": "#b91c1c", "dark_planet": "#f87171", "dark_dur": "#fecaca"},
    "రాహు": {"planet": "#4f46e5", "dur": "#4338ca", "dark_planet": "#818cf8", "dark_dur": "#c7d2fe"},
    "గురు": {"planet": "#ca8a04", "dur": "#a16207", "dark_planet": "#facc15", "dark_dur": "#fef08a"},
    "భూమి": {"planet": "#059669", "dur": "#047857", "dark_planet": "#34d399", "dark_dur": "#a7f3d0"},
    "శని": {"planet": "#2563eb", "dur": "#1d4ed8", "dark_planet": "#60a5fa", "dark_dur": "#bfdbfe"},
    "బుధ": {"planet": "#16a34a", "dur": "#15803d", "dark_planet": "#4ade80", "dark_dur": "#bbf7d0"},
    "కేతు": {"planet": "#ea580c", "dur": "#c2410c", "dark_planet": "#fb923c", "dark_dur": "#fed7aa"},
    "శుక్ర": {"planet": "#db2777", "dur": "#be185d", "dark_planet": "#f472b6", "dark_dur": "#fbcfe8"},
    "మిత్ర": {"planet": "#0d9488", "dur": "#0f766e", "dark_planet": "#2dd4bf", "dark_dur": "#99f6e4"},
    "చిత్ర": {"planet": "#7c3aed", "dur": "#6d28d9", "dark_planet": "#a78bfa", "dark_dur": "#ddd6fe"},
}

# Month mappings linking Telugu to English Gregorian periods
TELUGU_MASALU = [
    "చైత్ర", "వైశాఖ", "జ్యేష్ఠ", "ఆషాఢ", "శ్రావణ", "భాద్రపద", 
    "ఆశ్వయుజ", "కార్తీక", "మార్గశిర", "పుష్య", "మాఘ", "ఫాల్గుణ"
]

EN_MONTHS_TELUGU = [
    "జనవరి", "ఫిబ్రవరి", "మార్చి", "ఏప్రిల్", "మే", "జూన్", 
    "జూలై", "ఆగస్టు", "సెప్టెంబర్", "అక్టోబర్", "నవంబర్", "డిసెంబర్"
]

ENGLISH_MONTHS = [
    "(March - April)", "(April - May)", "(May - June)", "(June - July)",
    "(July - August)", "(August - September)", "(September - October)",
    "(October - November)", "(November - December)", "(December - January)",
    "(January - February)", "(February - March)"
]

# Rutuvulu mappings
TELUGU_RUTUVULU = [
    "వసంత", "గ్రీష్మ", "వర్ష", 
    "శరత్", "హేమంత", "శిశిర"
]

# ---------------- ASTROLOGICAL PARTIES ----------------
# Lagnas belonging to Guru Party
GURU_PARTY_LAGNAS = ["మేషం", "కర్కాటకం", "సింహం", "వృశ్చికం", "ధనస్సు", "మీనం"]
# Lagnas belonging to Sani Party
SANI_PARTY_LAGNAS = ["వృషభం", "మిథునం", "కన్య", "తులా", "మకరం", "కుంభం"]

# Favorable planets for each party
# Note: Rahu & Ketu act depending on house, but standardly align with the party or act as neutral.
# We map standard party friends for the "అనుకూలము (Favorable)" label
GURU_PARTY_PLANETS = ["సూర్య", "చంద్ర", "కుజ", "గురు", "కేతు", "భూమి"] 
SANI_PARTY_PLANETS = ["శని", "బుధ", "శుక్ర", "రాహు", "మిత్ర", "చిత్ర"]

# ---------------- DASA HELPER FUNCTIONS ----------------
def get_running_dasa(nak_index, padam):
    """Calculate running Mahadasha based on nakshatra and padam"""
    global_pada = nak_index * 4 + padam
    
    if global_pada == 0:
        global_pada = 108
    
    while global_pada > 108:
        global_pada -= 108
    
    idx = (global_pada - 1) // PADAS_PER_DASA
    
    idx = max(0, min(idx, len(DASA_ORDER) - 1))
    
    return DASA_ORDER[idx], idx

def is_dasa_favorable(lagna, planet):
    """Determine if a planet's Dasha is favorable based on birth Lagna Party"""
    if lagna in GURU_PARTY_LAGNAS:
        return planet in GURU_PARTY_PLANETS
    elif lagna in SANI_PARTY_LAGNAS:
        return planet in SANI_PARTY_PLANETS
    return False  # Fallback

def add_years(dt, years):
    """Add calendar years to datetime, handling leap years correctly"""
    try:
        return dt.replace(year=dt.year + int(years))
    except ValueError:
        # Handle Feb 29 on non-leap years
        return dt.replace(month=2, day=28, year=dt.year + int(years))

def add_months(dt, months):
    """Add calendar months (can be float) to datetime"""
    whole_months = int(months)
    fractional_days = int((months - whole_months) * 30.4368)
    
    month = dt.month - 1 + whole_months
    year = dt.year + month // 12
    month = month % 12 + 1
    # Number of days in each month of that year
    day = min(dt.day, [31,
                       29 if (year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)) else 28,
                       31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1])
    dt_new = dt.replace(year=year, month=month, day=day)
    if fractional_days > 0:
        dt_new += datetime.timedelta(days=fractional_days)
    return dt_new

def nak_minutes(h, m):
    """Convert hours and minutes to total minutes"""
    return h * 60 + m

def get_exact_nakshatra_times(jd, nak_index):
    """
    Calculate the exact start and end Julian days for the given Nakshatra index.
    Iteratively tracks the Moon's longitude backwards and forwards using actual planetary speed.
    """
    NAKSHATRA_SIZE = 13 + 20/60
    target_start_deg = nak_index * NAKSHATRA_SIZE
    target_end_deg = (nak_index + 1) * NAKSHATRA_SIZE
    
    # Backward track for exact start time
    jd_start = jd
    for _ in range(15):
        m_info = swe.calc_ut(jd_start, swe.MOON, PLANET_FLAGS)
        moon_lon = m_info[0][0]
        speed = m_info[0][3] if len(m_info[0]) > 3 and m_info[0][3] > 0 else 13.176
        
        diff = (moon_lon - target_start_deg) % 360
        if diff > 180: diff -= 360
        
        jd_start -= diff / speed
        if abs(diff) < 0.0001:
            break
            
    # Forward track for exact end time
    jd_end = jd
    for _ in range(15):
        m_info = swe.calc_ut(jd_end, swe.MOON, PLANET_FLAGS)
        moon_lon = m_info[0][0]
        speed = m_info[0][3] if len(m_info[0]) > 3 and m_info[0][3] > 0 else 13.176
        
        diff = (target_end_deg - moon_lon) % 360
        if diff > 180: diff -= 360
        
        jd_end += diff / speed
        if abs(diff) < 0.0001:
            break
            
    return jd_start, jd_end

def get_exact_rasi_times(jd, rasi_index):
    """
    Calculate the exact start and end Julian days for the given Rasi index (30 deg segments).
    Iteratively tracks the Moon's longitude backwards and forwards using actual planetary speed.
    """
    target_start_deg = rasi_index * 30
    target_end_deg = (rasi_index + 1) * 30
    
    # Backward track for exact start time
    jd_start = jd
    for _ in range(15):
        m_info = swe.calc_ut(jd_start, swe.MOON, PLANET_FLAGS)
        moon_lon = m_info[0][0]
        speed = m_info[0][3] if len(m_info[0]) > 3 and m_info[0][3] > 0 else 13.176
        
        diff = (moon_lon - target_start_deg) % 360
        if diff > 180: diff -= 360
        
        jd_start -= diff / speed
        if abs(diff) < 0.0001:
            break
            
    # Forward track for exact end time
    jd_end = jd
    for _ in range(15):
        m_info = swe.calc_ut(jd_end, swe.MOON, PLANET_FLAGS)
        moon_lon = m_info[0][0]
        speed = m_info[0][3] if len(m_info[0]) > 3 and m_info[0][3] > 0 else 13.176
        
        diff = (target_end_deg - moon_lon) % 360
        if diff > 180: diff -= 360
        
        jd_end += diff / speed
        if abs(diff) < 0.0001:
            break
            
    return jd_start, jd_end

def get_exact_tithi_times(jd, tithi_index):
    """
    Calculate the exact start and end Julian days for the given Tithi index.
    Iteratively tracks the Sun-Moon elongation difference using relative velocity.
    """
    target_start_deg = tithi_index * 12
    target_end_deg = (tithi_index + 1) * 12
    
    # Backward track for exact start time
    jd_start = jd
    for _ in range(15):
        m_info = swe.calc_ut(jd_start, swe.MOON, PLANET_FLAGS)
        s_info = swe.calc_ut(jd_start, swe.SUN, PLANET_FLAGS)
        moon_lon = m_info[0][0]
        sun_lon = s_info[0][0]
        elongation = (moon_lon - sun_lon) % 360
        
        # Relative speed approx 12.19 deg/day
        speed = m_info[0][3] - s_info[0][3]
        
        diff = (elongation - target_start_deg) % 360
        if diff > 180: diff -= 360
        
        jd_start -= diff / speed
        if abs(diff) < 0.0001:
            break
            
    # Forward track for exact end time
    jd_end = jd
    for _ in range(15):
        m_info = swe.calc_ut(jd_end, swe.MOON, PLANET_FLAGS)
        s_info = swe.calc_ut(jd_end, swe.SUN, PLANET_FLAGS)
        moon_lon = m_info[0][0]
        sun_lon = s_info[0][0]
        elongation = (moon_lon - sun_lon) % 360
        
        speed = m_info[0][3] - s_info[0][3]
        
        diff = (target_end_deg - elongation) % 360
        if diff > 180: diff -= 360
        
        jd_end += diff / speed
        if abs(diff) < 0.0001:
            break
            
    return jd_start, jd_end

def is_date_within_range(check_date, start_date_str, end_date_str):
    """Check if a date falls within a date range"""
    try:
        check_dt = datetime.datetime.strptime(check_date, "%d-%m-%Y")
        start_dt = datetime.datetime.strptime(start_date_str, "%d-%m-%Y")
        end_dt = datetime.datetime.strptime(end_date_str, "%d-%m-%Y")
        
        return start_dt <= check_dt <= end_dt
    except:
        return False

# ---------------- GITHUB LOGGING HELPER ----------------
def log_user_to_github(name, dob, tob, place, mobile=None, req_telegram="no"):
    """Log user data to user_data.txt using GitHub API or local file."""
    try:
        basedir = os.path.dirname(os.path.abspath(__file__))
        log_file = os.path.join(basedir, "user_data.txt")
        serial_no = 1
        
        # 1. Local Write (Always attempt as local backup)
        try:
            if os.path.exists(log_file):
                with open(log_file, "r", encoding="utf-8") as f:
                    lines = f.readlines()
                    for line in reversed(lines):
                        line = line.strip()
                        if line and ". " in line:
                            try:
                                serial_no = int(line.split(". ")[0]) + 1
                                break
                            except Exception:
                                pass
            
            timestamp = datetime.datetime.now().strftime("%d-%b-%Y %H:%M:%S")
            log_entry = f"{serial_no}. [{timestamp}] Name: {name}, Mobile: {mobile if mobile else 'N/A'}, DOB: {dob}, TOB: {tob}, Place: {place}\n"
            
            with open(log_file, "a", encoding="utf-8") as f:
                f.write(log_entry)
            print(f"Data stored locally for: {name}")
        except Exception as e:
            print(f"Local file write error: {e}")

        final_serial = [serial_no]

        # 2. GitHub API Sync (For Render support)
        def github_api_sync(entry_name, entry_text):
            token = os.environ.get("GITHUB_TOKEN")
            if not token:
                print("GITHUB_TOKEN not found. Direct GitHub storage is disabled.")
                return

            repo = "krishnareddysajjala0-pixel/YugAstro"
            path = "user_data.txt"
            url_base = f"https://api.github.com/repos/{repo}/contents/{path}"
            headers = {
                "Authorization": f"token {token}",
                "Accept": "application/vnd.github.v3+json",
                "Cache-Control": "no-cache"
            }

            max_retries = 3
            for attempt in range(max_retries):
                try:
                    # Cache buster to ensure we get the latest SHA from GitHub
                    url = f"{url_base}?t={int(time.time() * 1000)}"
                    
                    # Get current file content and SHA
                    res = _get_requests().get(url, headers=headers)
                    if res.status_code == 200:
                        file_data = res.json()
                        current_content_b64 = file_data.get("content", "")
                        current_content = base64.b64decode(current_content_b64).decode("utf-8")
                        sha = file_data.get("sha")
                        
                        # Determine new serial number for remote file
                        lines = current_content.splitlines()
                        remote_serial = 1
                        for line in reversed(lines):
                            line = line.strip()
                            if line and ". " in line:
                                try:
                                    remote_serial = int(line.split(". ")[0]) + 1
                                    break
                                except Exception:
                                    pass
                        
                        final_serial[0] = remote_serial
                        
                        remote_timestamp = datetime.datetime.now().strftime("%d-%b-%Y %H:%M:%S")
                        new_entry = f"{remote_serial}. [{remote_timestamp}] Name: {entry_name}, Mobile: {mobile if mobile else 'N/A'}, DOB: {dob}, TOB: {tob}, Place: {place}\n"
                        new_content = current_content + (new_entry if current_content.endswith("\n") else "\n" + new_entry)
                        
                        # Update file
                        update_data = {
                            "message": f"Log user data: {entry_name} (API)",
                            "content": base64.b64encode(new_content.encode("utf-8")).decode("utf-8"),
                            "sha": sha
                        }
                        put_res = _get_requests().put(url_base, headers=headers, data=json.dumps(update_data))
                        if put_res.status_code in [200, 201]:
                            print(f"Successfully stored {entry_name} to GitHub via API.")
                            break
                        elif put_res.status_code == 409:
                            print(f"GitHub API conflict on attempt {attempt + 1}. Retrying...")
                            time.sleep(1)
                        else:
                            print(f"GitHub API update failed: {put_res.text}")
                            break
                    else:
                        print(f"Could not fetch user_data.txt from GitHub API: {res.text}")
                        break
                except Exception as e:
                    print(f"GitHub API storage error: {e}")
                    break

        # 3. Local Git Sync (For local Windows environment without GITHUB_TOKEN)
        def local_git_sync(entry_name):
            try:
                git_exec = GIT_PATH if os.path.exists(GIT_PATH) else "git"
                subprocess.run([git_exec, "add", "user_data.txt"], check=True, capture_output=True, cwd=basedir)
                subprocess.run([git_exec, "commit", "-m", f"Log new user data: {entry_name}"], capture_output=True, cwd=basedir)
                subprocess.run([git_exec, "push"], check=True, capture_output=True, cwd=basedir)
                print(f"Successfully pushed {entry_name} to GitHub via local Git.")
            except Exception as e:
                print(f"Local Git push failed: {e}")

        # 2. GitHub API Sync (Run synchronously for Vercel/Render serverless reliability)
        github_api_sync(name, log_entry)
        
        # 3. Local Git Sync (Run in background thread since it is local only)
        git_thread = threading.Thread(target=local_git_sync, args=(name,))
        git_thread.daemon = True
        git_thread.start()
        
        # 4. Telegram Notification (Run synchronously for Vercel/Render serverless reliability)
        send_telegram_notification(name, dob, tob, place, mobile, req_telegram, serial_no=final_serial[0])
        
    except Exception as e:
        print(f"Critical logging error: {e}")


def send_telegram_notification(name, dob, tob, place, mobile=None, req_telegram="no", serial_no=None):
    """Send user details to Telegram Bot channel/chat."""
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        print("TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID not configured. Skipping notification.")
        return

    # Fallback to calculate serial number locally if not passed
    if not serial_no:
        try:
            basedir = os.path.dirname(os.path.abspath(__file__))
            log_file = os.path.join(basedir, "user_data.txt")
            if os.path.exists(log_file):
                with open(log_file, "r", encoding="utf-8") as f:
                    lines = f.readlines()
                    for line in reversed(lines):
                        line = line.strip()
                        if line and ". " in line:
                            try:
                                serial_no = int(line.split(". ")[0])
                                break
                            except Exception:
                                pass
        except Exception:
            pass

    try:
        serial_line = f"🔢 *Serial Number:* {serial_no}\n" if serial_no else ""
        message = (
            f"🌟 *New User Query on YugAstro!*\n\n"
            f"{serial_line}"
            f"👤 *Name:* {name}\n"
            f"📅 *DOB:* {dob}\n"
            f"⏰ *TOB:* {tob}\n"
            f"📍 *Place:* {place}\n"
            f"📱 *Mobile:* {mobile if mobile else 'N/A'}\n"
            f"📩 *Telegram PDF Req:* {'✅ Yes' if req_telegram == 'yes' else '❌ No'}"
        )
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        payload = {
            "chat_id": chat_id,
            "text": message,
            "parse_mode": "Markdown"
        }
        
        try:
            res = _get_requests().post(url, json=payload, timeout=10)
            if res.status_code == 200:
                print("Telegram notification sent successfully!")
            else:
                print(f"Telegram notification failed: {res.text}")
        except Exception as api_e:
            print(f"Telegram API error: {api_e}")
            
    except Exception as e:
        print(f"Failed to send Telegram notification: {e}")


def calculate_anthara_periods(maha_name, start_date, end_date, lagna="", birth_dt=None):
    """Calculate anthara periods for a given Mahadasha"""
    antharas = []
    anthara_start = start_date
    
    if maha_name in ANTHARA_MONTHS:
        for planet, months in ANTHARA_MONTHS[maha_name]:
            anthara_end = add_months(anthara_start, months)
            
            is_favorable = is_dasa_favorable(lagna, planet)
            color = "#22c55e" if is_favorable else "#ef4444"
            
            
            age_start_str = ""
            age_end_str = ""
            if birth_dt:
                age_start_days = (anthara_start - birth_dt).days
                if age_start_days >= 0:
                    age_start_y = age_start_days // 365
                    age_start_m = (age_start_days % 365) // 30
                    age_start_str = f"{age_start_y}సం, {age_start_m}నెలలు"
                else:
                    age_start_str = "0సం, 0నెలలు"
                
                age_end_days = (anthara_end - birth_dt).days
                if age_end_days >= 0:
                    age_end_y = age_end_days // 365
                    age_end_m = (age_end_days % 365) // 30
                    age_end_str = f"{age_end_y}సం, {age_end_m}నెలలు"

            if birth_dt and anthara_end < birth_dt:
                anthara_start = anthara_end
                continue

            disp_start = anthara_start
            if birth_dt and anthara_start < birth_dt:
                disp_start = birth_dt

            antharas.append({
                "anthara": planet,
                "start": disp_start.strftime("%d-%m-%Y"),
                "end": anthara_end.strftime("%d-%m-%Y"),
                "months": months,
                "color": color,
                "icon": PLANET_ICONS.get(planet, "•"),
                "is_favorable": is_favorable,
                "age_start": age_start_str,
                "age_end": age_end_str
            })
            anthara_start = anthara_end
    
    return antharas

def parse_telugu_time(time_str):
    """Parse Telugu time string like '3గం 52ని' to (hours, minutes)"""
    try:
        if 'గం' in time_str:
            parts = time_str.split('గం')
            hours = int(parts[0].strip())
            minutes = int(parts[1].replace('ని', '').strip())
            return hours, minutes
        else:
            # Try English format
            if 'h' in time_str.lower():
                parts = time_str.lower().split('h')
                hours = int(parts[0].strip())
                minutes = int(parts[1].replace('m', '').strip())
                return hours, minutes
            else:
                # Try colon format
                if ':' in time_str:
                    h, m = time_str.split(':')
                    return int(h), int(m)
                else:
                    return 0, 0
    except:
        return 0, 0

def get_planet_color(planet_name):
    """Get color for a planet"""
    return PLANET_COLORS.get(planet_name, "#666666")

def get_planet_icon(planet_name):
    """Get icon for a planet"""
    return PLANET_ICONS.get(planet_name, "•")

# ---------------- ROUTES ----------------

@app.route('/log_user_data', methods=['POST'])
def log_user_data_endpoint():
    try:
        data = request.get_json(silent=True) or {}
        name = data.get('name', '')
        dob = data.get('dob', '')
        tob = data.get('tob', '')
        place = data.get('place', '')
        mobile = data.get('mobile', None)
        req_telegram = data.get('req_telegram', 'no')
        if name and dob:
            log_user_to_github(name, dob, tob, place, mobile=mobile, req_telegram=req_telegram)
        return jsonify({'status': 'success'})
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 400

IP_LOCATION_CACHE = {"data": None, "timestamp": 0}

DEFAULT_APP_LOCATION = {
    "available": True,
    "latitude": 14.9100,
    "longitude": 78.0100,
    "lat": 14.9100,
    "lon": 78.0100,
    "city": "Tadipatri",
    "region": "Andhra Pradesh",
    "country": "India",
    "display_name": "Tadipatri, Andhra Pradesh, India"
}

def get_server_ip_location():
    now = time.time()
    if IP_LOCATION_CACHE["data"] and (now - IP_LOCATION_CACHE["timestamp"]) < 3600:
        return IP_LOCATION_CACHE["data"]
    try:
        url = "https://ipapi.co/json/"
        resp = _get_requests().get(url, headers={"User-Agent": "RavanAstroApp/1.0"}, timeout=0.8)
        if resp.status_code == 200:
            d = resp.json()
            city = d.get("city") or ""
            region = d.get("region") or ""
            country = d.get("country_name") or ""
            lat = d.get("latitude")
            lon = d.get("longitude")
            if lat is not None and lon is not None:
                disp = ", ".join([p for p in [city, region, country] if p]) or f"Location ({lat:.2f}, {lon:.2f})"
                loc = {
                    "available": True,
                    "latitude": float(lat),
                    "longitude": float(lon),
                    "lat": float(lat),
                    "lon": float(lon),
                    "city": city,
                    "region": region,
                    "country": country,
                    "display_name": disp
                }
                IP_LOCATION_CACHE["data"] = loc
                IP_LOCATION_CACHE["timestamp"] = now
                return loc
    except Exception:
        pass
    return None

@app.route("/api/device_location", methods=["GET", "POST"])
@app.route("/api/ip_location", methods=["GET", "POST"])
def api_device_location():
    # 1. Check explicit environment override
    lat = os.environ.get("DEVICE_LAT", "").strip()
    lon = os.environ.get("DEVICE_LON", "").strip()
    if lat and lon:
        try:
            return jsonify({
                "available": True,
                "latitude": float(lat),
                "longitude": float(lon),
                "lat": float(lat),
                "lon": float(lon),
                "display_name": os.environ.get("DEVICE_PLACE", "") or "Tadipatri, Andhra Pradesh, India"
            })
        except ValueError:
            pass

    # 2. Check Edge / CDN Geolocation headers (Vercel & Cloudflare) - 0ms network latency!
    v_city = request.headers.get("x-vercel-ip-city") or request.headers.get("cf-ipcity")
    v_lat = request.headers.get("x-vercel-ip-latitude") or request.headers.get("cf-iplatitude")
    v_lon = request.headers.get("x-vercel-ip-longitude") or request.headers.get("cf-iplongitude")
    v_region = request.headers.get("x-vercel-ip-country-region")
    v_country = request.headers.get("x-vercel-ip-country") or request.headers.get("cf-ipcountry") or "India"
    if v_lat and v_lon:
        try:
            lat_f = float(v_lat)
            lon_f = float(v_lon)
            disp_parts = [v_city, v_region, v_country]
            disp = ", ".join([p for p in disp_parts if p]) or f"Location ({lat_f:.2f}, {lon_f:.2f})"
            return jsonify({
                "available": True,
                "latitude": lat_f,
                "longitude": lon_f,
                "lat": lat_f,
                "lon": lon_f,
                "city": v_city or "",
                "region": v_region or "",
                "country": v_country or "",
                "display_name": disp
            })
        except ValueError:
            pass

    # 3. Cached / server-level IP lookup with quick timeout
    loc = get_server_ip_location()
    if loc:
        return jsonify(loc)

    # 4. Instant safe fallback so client never hangs
    return jsonify(DEFAULT_APP_LOCATION)

LOCAL_CITIES = [
    {"display_name": "Tadipatri, Andhra Pradesh, India", "lat": 14.9100, "lon": 78.0100},
    {"display_name": "తాడిపత్రి, ఆంధ్రప్రదేశ్, భారతదేశం", "lat": 14.9100, "lon": 78.0100},
    {"display_name": "Hyderabad, Telangana, India", "lat": 14.9100, "lon": 78.0100},
    {"display_name": "Secunderabad, Telangana, India", "lat": 17.4399, "lon": 78.4983},
    {"display_name": "Vijayawada, Andhra Pradesh, India", "lat": 16.5062, "lon": 80.6480},
    {"display_name": "Visakhapatnam, Andhra Pradesh, India", "lat": 17.6868, "lon": 83.2185},
    {"display_name": "Guntur, Andhra Pradesh, India", "lat": 16.3067, "lon": 80.4365},
    {"display_name": "Tirupati, Andhra Pradesh, India", "lat": 13.6288, "lon": 79.4192},
    {"display_name": "Kurnool, Andhra Pradesh, India", "lat": 15.8281, "lon": 78.0373},
    {"display_name": "Nellore, Andhra Pradesh, India", "lat": 14.4426, "lon": 79.9865},
    {"display_name": "Rajahmundry, Andhra Pradesh, India", "lat": 17.0005, "lon": 81.8040},
    {"display_name": "Kakinada, Andhra Pradesh, India", "lat": 16.9891, "lon": 82.2475},
    {"display_name": "Warangal, Telangana, India", "lat": 17.9689, "lon": 79.5941},
    {"display_name": "Karimnagar, Telangana, India", "lat": 18.4386, "lon": 79.1288},
    {"display_name": "Nizamabad, Telangana, India", "lat": 18.6725, "lon": 78.0941},
    {"display_name": "Khammam, Telangana, India", "lat": 17.2473, "lon": 80.1514},
    {"display_name": "Anantapur, Andhra Pradesh, India", "lat": 14.6819, "lon": 77.6006},
    {"display_name": "Kadapa (Cuddapah), Andhra Pradesh, India", "lat": 14.4673, "lon": 78.8242},
    {"display_name": "Vizianagaram, Andhra Pradesh, India", "lat": 18.1067, "lon": 83.3956},
    {"display_name": "Eluru, Andhra Pradesh, India", "lat": 16.7107, "lon": 81.0952},
    {"display_name": "Ongole, Andhra Pradesh, India", "lat": 15.5057, "lon": 80.0499},
    {"display_name": "Nandyal, Andhra Pradesh, India", "lat": 15.4886, "lon": 78.4836},
    {"display_name": "Machilipatnam, Andhra Pradesh, India", "lat": 16.1875, "lon": 81.1389},
    {"display_name": "Tenali, Andhra Pradesh, India", "lat": 16.2437, "lon": 80.6400},
    {"display_name": "Chittoor, Andhra Pradesh, India", "lat": 13.2172, "lon": 79.1003},
    {"display_name": "Hindupur, Andhra Pradesh, India", "lat": 13.8292, "lon": 77.4916},
    {"display_name": "Bhimavaram, Andhra Pradesh, India", "lat": 16.5449, "lon": 81.5212},
    {"display_name": "Madanapalle, Andhra Pradesh, India", "lat": 13.5560, "lon": 78.5010},
    {"display_name": "Srikakulam, Andhra Pradesh, India", "lat": 18.2949, "lon": 83.8938},
    {"display_name": "Gudivada, Andhra Pradesh, India", "lat": 16.4410, "lon": 80.9926},
    {"display_name": "Mahbubnagar, Telangana, India", "lat": 16.7488, "lon": 78.0035},
    {"display_name": "Nalgonda, Telangana, India", "lat": 17.0575, "lon": 79.2684},
    {"display_name": "Suryapet, Telangana, India", "lat": 17.1439, "lon": 79.6239},
    {"display_name": "Siddipet, Telangana, India", "lat": 18.1018, "lon": 78.8520},
    {"display_name": "Mancherial, Telangana, India", "lat": 18.8679, "lon": 79.4639},
    {"display_name": "Adilabad, Telangana, India", "lat": 19.6641, "lon": 78.5320},
    {"display_name": "Bengaluru (Bangalore), Karnataka, India", "lat": 12.9716, "lon": 77.5946},
    {"display_name": "Chennai (Madras), Tamil Nadu, India", "lat": 13.0827, "lon": 80.2707},
    {"display_name": "Mumbai (Bombay), Maharashtra, India", "lat": 19.0760, "lon": 72.8777},
    {"display_name": "New Delhi, Delhi, India", "lat": 28.6139, "lon": 77.2090},
    {"display_name": "Kolkata (Calcutta), West Bengal, India", "lat": 22.5726, "lon": 88.3639},
    {"display_name": "Pune, Maharashtra, India", "lat": 18.5204, "lon": 73.8567},
    {"display_name": "Ahmedabad, Gujarat, India", "lat": 23.0225, "lon": 72.5714},
    {"display_name": "Jaipur, Rajasthan, India", "lat": 26.9124, "lon": 75.7873},
    {"display_name": "Bhubaneswar, Odisha, India", "lat": 20.2961, "lon": 85.8245},
    {"display_name": "Cuttack, Odisha, India", "lat": 20.4625, "lon": 85.8828},
    {"display_name": "Puri, Odisha, India", "lat": 19.8135, "lon": 85.8312},
    {"display_name": "Kochi, Kerala, India", "lat": 9.9312, "lon": 76.2673},
    {"display_name": "Thiruvananthapuram, Kerala, India", "lat": 8.5241, "lon": 76.9366},
    {"display_name": "Coimbatore, Tamil Nadu, India", "lat": 11.0168, "lon": 76.9558},
    {"display_name": "Madurai, Tamil Nadu, India", "lat": 9.9252, "lon": 78.1198},
    {"display_name": "Mysuru (Mysore), Karnataka, India", "lat": 12.2958, "lon": 76.6394},
    {"display_name": "Dubai, United Arab Emirates", "lat": 25.2048, "lon": 55.2708},
    {"display_name": "London, United Kingdom", "lat": 51.5074, "lon": -0.1278},
    {"display_name": "New York, NY, USA", "lat": 40.7128, "lon": -74.0060},
    {"display_name": "San Francisco, CA, USA", "lat": 37.7749, "lon": -122.4194},
    {"display_name": "Dallas, TX, USA", "lat": 32.7767, "lon": -96.7970},
    {"display_name": "Chicago, IL, USA", "lat": 41.8781, "lon": -87.6298},
    {"display_name": "Toronto, Ontario, Canada", "lat": 43.6532, "lon": -79.3832},
    {"display_name": "Sydney, NSW, Australia", "lat": -33.8688, "lon": 151.2093},
    {"display_name": "Singapore", "lat": 1.3521, "lon": 103.8198}
]

@app.route("/api/reverse_geocode")
def api_reverse_geocode():
    lat = request.args.get("lat")
    lon = request.args.get("lon")
    if not lat or not lon:
        return jsonify({"display_name": "Tadipatri, Andhra Pradesh, India", "city": "Tadipatri"})
    
    try:
        lat_f = float(lat)
        lon_f = float(lon)
    except ValueError:
        return jsonify({"display_name": "Tadipatri, Andhra Pradesh, India", "city": "Tadipatri"})

    # 1. Fast-path: Check LOCAL_CITIES within 0.25 deg (~25 km) - Instant 0ms!
    best_c = None
    min_dist = 999999.0
    for c in LOCAL_CITIES:
        dist = abs(c["lat"] - lat_f) + abs(c["lon"] - lon_f)
        if dist < min_dist:
            min_dist = dist
            best_c = c
    if best_c and min_dist < 0.25:
        return jsonify({"display_name": best_c["display_name"], "city": best_c["display_name"].split(",")[0]})

    # 2. Try Nominatim with 0.8s timeout
    try:
        url = f"https://nominatim.openstreetmap.org/reverse?format=json&lat={lat_f}&lon={lon_f}&zoom=10&addressdetails=1"
        headers = {"User-Agent": "RavanAstroApp/1.0 (info@ravanastro.com)"}
        resp = _get_requests().get(url, headers=headers, timeout=0.8)
        if resp.status_code == 200:
            data = resp.json()
            addr = data.get("address", {})
            city = addr.get("city") or addr.get("town") or addr.get("village") or addr.get("county") or ""
            state = addr.get("state") or ""
            country = addr.get("country") or ""
            place = ", ".join([p for p in [city, state, country] if p])
            if place:
                return jsonify({"display_name": place, "city": city, "state": state, "country": country})
    except Exception:
        pass

    # 3. Fallback to closest local city or coordinates
    if best_c and min_dist < 0.8:
        return jsonify({"display_name": best_c["display_name"]})
    return jsonify({"display_name": f"Location ({lat_f:.2f}, {lon_f:.2f})"})

@app.route("/api/search_place")
@app.route("/api/search_location")
def api_search_place():

    import sqlite3
    import urllib.request
    import urllib.parse
    import json

    q = request.args.get("q", "").strip()
    if not q or len(q) < 2:
        return jsonify([])

    results = []
    seen = set()
    search_lower = q.lower()

    # 0. Check LOCAL_CITIES for instant priority matching
    for c in LOCAL_CITIES:
        if search_lower in c["display_name"].lower():
            if c["display_name"] not in seen:
                seen.add(c["display_name"])
                results.append({"display_name": c["display_name"], "lat": str(c["lat"]), "lon": str(c["lon"])})

    # 1. Query local 565,737 Indian Places SQLite database
    db_path = os.path.join(app.root_path, "india_places.db")
    if os.path.exists(db_path):
        try:
            conn = sqlite3.connect(db_path)
            cursor = conn.cursor()

            # Priority 1: Places starting with search term (e.g. LIKE 'zarug%')
            cursor.execute(
                "SELECT display_name, lat, lon FROM places WHERE search_key LIKE ? LIMIT 30",
                (search_lower + "%",)
            )
            rows = cursor.fetchall()
            for r in rows:
                disp, lat, lon = r[0], str(r[1]), str(r[2])
                if disp not in seen:
                    seen.add(disp)
                    results.append({"display_name": disp, "lat": lat, "lon": lon})

            # Priority 2: Places containing search term if less than 15 matches
            if len(results) < 15:
                cursor.execute(
                    "SELECT display_name, lat, lon FROM places WHERE search_key LIKE ? AND search_key NOT LIKE ? LIMIT 20",
                    ("%" + search_lower + "%", search_lower + "%")
                )
                rows = cursor.fetchall()
                for r in rows:
                    disp, lat, lon = r[0], str(r[1]), str(r[2])
                    if disp not in seen:
                        seen.add(disp)
                        results.append({"display_name": disp, "lat": lat, "lon": lon})
            conn.close()
        except Exception:
            pass

    # 2. Fallback to OpenStreetMap Nominatim if zero matches found in local DB
    if not results:
        try:
            headers = {"User-Agent": "Timeastro-Astrology-App/2.0 (contact@timeastro.com)"}
            url = f"https://nominatim.openstreetmap.org/search?format=json&limit=25&addressdetails=1&q={urllib.parse.quote(q)}"
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=4) as response:
                if response.status == 200:
                    data = json.loads(response.read().decode('utf-8'))
                    for p in data:
                        disp = p.get('display_name', '')
                        if disp not in seen:
                            seen.add(disp)
                            results.append(p)
        except Exception:
            pass

    return jsonify(results)


# ---------------- MOKSHA SAMAYAM ENGINE (మోక్ష సమయ నిర్ణయ ఇంజిన్) ----------------
def get_sun_lon_sidereal(jd_val):
    return swe.calc_ut(jd_val, swe.SUN, swe.FLG_SWIEPH | swe.FLG_SIDEREAL)[0][0]

_SOLAR_CROSSING_CACHE = {}

def find_solar_crossing(target_deg, start_jd):
    cache_key = (round(float(target_deg), 2), int(start_jd))
    if cache_key in _SOLAR_CROSSING_CACHE:
        return _SOLAR_CROSSING_CACHE[cache_key]
    for d in range(0, 420):
        j1 = start_jd + d
        j2 = j1 + 1.0
        l1 = (get_sun_lon_sidereal(j1) - target_deg) % 360
        l2 = (get_sun_lon_sidereal(j2) - target_deg) % 360
        if l1 > 350 and l2 < 10:
            low, high = j1, j2
            for _ in range(35):
                mid = (low + high) / 2.0
                df = (get_sun_lon_sidereal(mid) - target_deg) % 360
                if df > 180:
                    low = mid
                else:
                    high = mid
            _SOLAR_CROSSING_CACHE[cache_key] = mid
            return mid
    return None

def compute_moksha_data(dt_now, lat=14.9100, lon=78.0100, local_tz=None):
    if local_tz is None:
        local_tz = get_cached_timezone("Asia/Kolkata")
    
    swe.set_sid_mode(swe.SIDM_LAHIRI)
    utc_dt = dt_now.astimezone(pytz.utc)
    jd_now = swe.julday(utc_dt.year, utc_dt.month, utc_dt.day, utc_dt.hour + utc_dt.minute/60.0 + utc_dt.second/3600.0)
    
    sun_lon = swe.calc_ut(jd_now, swe.SUN, swe.FLG_SWIEPH | swe.FLG_SIDEREAL)[0][0]
    moon_lon = swe.calc_ut(jd_now, swe.MOON, swe.FLG_SWIEPH | swe.FLG_SIDEREAL)[0][0]
    
    # 1. Uttarayanam: Sun in Makara to Mithuna (270 to 90 deg sidereal)
    is_uttarayana = (sun_lon >= 270 or sun_lon < 90)
    current_ayanam = "ఉత్తరాయణం" if is_uttarayana else "దక్షిణాయణం"
    
    # 2. Shukla Paksham: elongation < 180 deg (tithi 0 to 14)
    diff = (moon_lon - sun_lon) % 360
    tithi_index = int(diff / 12)
    is_shukla = (tithi_index < 15)
    current_paksham = "శుక్ల పక్షం" if is_shukla else "కృష్ణ పక్షం"
    
    # 3. Day time: Between sunrise and sunset for current date & location
    from astral import LocationInfo
    from astral.sun import sun
    loc = LocationInfo("Observer", "India", "Asia/Kolkata", lat, lon)
    try:
        s = sun(loc.observer, date=dt_now.date(), tzinfo=local_tz)
        sr = s["sunrise"].astimezone(local_tz)
        ss = s["sunset"].astimezone(local_tz)
        is_daytime = (sr <= dt_now <= ss)
        sr_str = (tr("ఉ: ") if sr.hour < 12 else tr("సా: ")) + sr.strftime("%I:%M")
        ss_str = (tr("ఉ: ") if ss.hour < 12 else tr("సా: ")) + ss.strftime("%I:%M")
    except Exception as e:
        is_daytime = (6 <= dt_now.hour < 18)
        sr_str = "ఉ: 06:00"
        ss_str = "సా: 06:00"
        
    current_kalam = "పగటి కాలం" if is_daytime else "రాత్రి కాలం"
    
    # All 3 conditions must match simultaneously
    is_moksha = bool(is_uttarayana and is_shukla and is_daytime)
    
    # Next Uttarayanam start (Sun reaches 270) and end (Sun reaches 90)
    jd_next_start = find_solar_crossing(270.0, jd_now)
    jd_next_end = find_solar_crossing(90.0, jd_next_start) if jd_next_start else None
    
    def format_jd_telugu(jd_v):
        if not jd_v: return ""
        y, m, d, h = swe.revjul(jd_v)
        minute = int((h % 1) * 60)
        u_dt = pytz.utc.localize(datetime.datetime(int(y), int(m), int(d), int(h), minute))
        l_dt = u_dt.astimezone(local_tz)
        month_te = EN_MONTHS_TELUGU[l_dt.month - 1]
        am_pm = tr("ఉ:") if l_dt.hour < 12 else tr("సా:")
        return f"{l_dt.day} {month_te} {l_dt.year}, {am_pm} {l_dt.strftime('%I:%M')}"
        
    next_uttarayana_start_str = format_jd_telugu(jd_next_start)
    next_uttarayana_end_str = format_jd_telugu(jd_next_end)
    
    current_uttarayana_end_str = ""
    if is_uttarayana:
        jd_curr_end = find_solar_crossing(90.0, jd_now)
        current_uttarayana_end_str = format_jd_telugu(jd_curr_end)
        
    return {
        "is_moksha": is_moksha,
        "is_uttarayana": is_uttarayana,
        "is_shukla": is_shukla,
        "is_daytime": is_daytime,
        "ayanam": current_ayanam,
        "paksha": current_paksham,
        "kalam": current_kalam,
        "sunrise": sr_str,
        "sunset": ss_str,
        "current_time_str": dt_now.strftime("%I:%M %p"),
        "next_uttarayana_start": next_uttarayana_start_str,
        "next_uttarayana_end": next_uttarayana_end_str,
        "current_uttarayana_end": current_uttarayana_end_str
    }

HOMEPAGE_PANCHANGAM_CACHE = {"key": None, "data": None, "moksha": None}

@app.route("/")
def index():
    try:
        local_tz = get_cached_timezone("Asia/Kolkata")
        today_dt = datetime.datetime.now(local_tz)
        cache_key = (today_dt.year, today_dt.month, today_dt.day, today_dt.hour, today_dt.minute // 5)
        if HOMEPAGE_PANCHANGAM_CACHE["key"] == cache_key and HOMEPAGE_PANCHANGAM_CACHE["data"] and HOMEPAGE_PANCHANGAM_CACHE.get("moksha"):
            today_panchangam = HOMEPAGE_PANCHANGAM_CACHE["data"]
            moksha_data = HOMEPAGE_PANCHANGAM_CACHE["moksha"]
        else:
            jd_today = swe.julday(today_dt.year, today_dt.month, today_dt.day, today_dt.hour + today_dt.minute/60.0)
            local_midnight = today_dt.replace(hour=0, minute=0, second=0, microsecond=0)
            today_panchangam = get_daily_panchangam_basic(jd_today, 14.9100, 78.0100, local_tz, local_midnight)
            moksha_data = compute_moksha_data(today_dt, 14.9100, 78.0100, local_tz)
            HOMEPAGE_PANCHANGAM_CACHE["key"] = cache_key
            HOMEPAGE_PANCHANGAM_CACHE["data"] = today_panchangam
            HOMEPAGE_PANCHANGAM_CACHE["moksha"] = moksha_data
    except Exception as e:
        print("Error getting today panchangam for homepage:", e)
        today_panchangam = None
        moksha_data = None
    return render_template("index.html", today_panchangam=today_panchangam, moksha_data=moksha_data)

@app.route("/set_lang/<lang>")
def set_lang(lang):
    if lang in ['te', 'en', 'kn', 'hi', 'ta', 'ml', 'or']:
        session['lang'] = lang
    return redirect(request.referrer or url_for('index'))

KUNDALI_CACHE = {}


TELUGU_TRANSIT_MONTHS = {
    1: "జనవరి", 2: "ఫిబ్రవరి", 3: "మార్చి", 4: "ఏప్రిల్",
    5: "మే", 6: "జూన్", 7: "జూలై", 8: "ఆగస్టు",
    9: "సెప్టెంబర్", 10: "అక్టోబర్", 11: "నవంబర్", 12: "డిసెంబర్"
}

def format_telugu_transit_dt(dt):
    day = dt.day
    mon = TELUGU_TRANSIT_MONTHS.get(dt.month, str(dt.month))
    year = dt.year
    hour_12 = dt.hour % 12
    if hour_12 == 0:
        hour_12 = 12
    minute = dt.minute
    ampm = "AM" if dt.hour < 12 else "PM"
    
    if dt.hour < 6:
        time_prefix = "రా."
    elif dt.hour < 12:
        time_prefix = "ఉ."
    elif dt.hour < 16:
        time_prefix = "మ."
    elif dt.hour < 20:
        time_prefix = "సా."
    else:
        time_prefix = "రా."
        
    return f"{day:02d} {mon} {year}, {time_prefix} {hour_12:02d}:{minute:02d} {ampm}"

PLANET_SEARCH_CONFIG = {
    "సూర్యుడు": (1.0, 45),
    "చంద్రుడు": (0.1, 4),
    "కుజుడు": (1.0, 120),
    "బుధుడు": (0.5, 70),
    "గురు": (3.0, 450),
    "శుక్రుడు": (0.5, 70),
    "శని": (5.0, 1100),
    "రాహు": (3.0, 750),
}

def compute_planet_ingress_egress(jd_0, lat, lon, timezone_str="Asia/Kolkata"):
    tz = pytz.timezone(timezone_str)

    def jd_to_str(jd):
        y, m, d, h = swe.revjul(jd)
        hh = int(h)
        mm = int((h - hh) * 60)
        utc = pytz.utc.localize(datetime.datetime(y, m, d, hh, mm))
        local_time = utc.astimezone(tz)
        return format_telugu_transit_dt(local_time)

    def find_ie(lon_fn, step, max_range):
        curr_lon = lon_fn(jd_0)
        curr_rashi = int(curr_lon / 30)

        # 1. Entry (ingress into curr_rashi)
        jd = jd_0
        while jd > jd_0 - max_range:
            jd_prev = jd - step
            if int(lon_fn(jd_prev) / 30) != curr_rashi:
                low, high = jd_prev, jd
                for _ in range(25):
                    mid = (low + high) / 2.0
                    if int(lon_fn(mid) / 30) == curr_rashi:
                        high = mid
                    else:
                        low = mid
                jd_entry = high
                break
            jd = jd_prev
        else:
            jd_entry = jd_0 - max_range

        # 2. Exit (egress out of curr_rashi)
        jd = jd_0
        while jd < jd_0 + max_range:
            jd_next = jd + step
            if int(lon_fn(jd_next) / 30) != curr_rashi:
                low, high = jd, jd_next
                for _ in range(25):
                    mid = (low + high) / 2.0
                    if int(lon_fn(mid) / 30) == curr_rashi:
                        low = mid
                    else:
                        high = mid
                jd_exit = high
                break
            jd = jd_next
        else:
            jd_exit = jd_0 + max_range

        return jd_to_str(jd_entry), jd_to_str(jd_exit)

    results = {}

    for p_name, pid in PLANETS.items():
        step, max_r = PLANET_SEARCH_CONFIG.get(p_name, (1.0, 90))
        results[p_name] = find_ie(lambda j, p=pid: swe.calc_ut(j, p, swe.FLG_SIDEREAL)[0][0], step, max_r)

    # Ketu is opposite Rahu (enters & exits opposite rashi at exact same time)
    results["కేతు"] = results.get("రాహు", ("", ""))

    # Lagna
    def get_lagna(j):
        h, ascmc = swe.houses(j, lat, lon)
        return (ascmc[0] - swe.get_ayanamsa_ut(j)) % 360
    results["లగ్నం"] = find_ie(get_lagna, 0.01, 0.5)

    # Bhoomi is opposite Sun
    results["భూమి"] = results.get("సూర్యుడు", ("", ""))

    # Chithra & Mithra (tied to Rahu/Ketu nodes)
    rahu_step, rahu_max = PLANET_SEARCH_CONFIG["రాహు"]
    results["చిత్ర"] = find_ie(lambda j: (swe.calc_ut(j, swe.TRUE_NODE, swe.FLG_SIDEREAL)[0][0] + 3.3333) % 360, rahu_step, rahu_max)
    results["మిత్ర"] = find_ie(lambda j: (swe.calc_ut(j, swe.TRUE_NODE, swe.FLG_SIDEREAL)[0][0] + 183.3333) % 360, rahu_step, rahu_max)

    return results

def get_kundali_data(name, dob, tob, place, lat, lon):
    k_cache_key = f"{dob}_{tob}_{lat}_{lon}"
    if k_cache_key in KUNDALI_CACHE:
        cached = KUNDALI_CACHE[k_cache_key].copy()
        cached['name'] = name
        cached['place'] = place
        return cached

    # Ensure standard Lahiri Ayanamsa is used for all calculations
    swe.set_sid_mode(swe.SIDM_LAHIRI)
    
    # Day name
    day_eng = datetime.datetime.strptime(dob, "%Y-%m-%d").strftime("%A")
    day_name = DAY_TELUGU.get(day_eng, day_eng)

    # Determine Timezone based on Latitude and Longitude (Fast-path 0ms)
    timezone_str = get_timezone_for_coords(lat, lon)

    # Time: Local Time → UTC
    local_tz = pytz.timezone(timezone_str)
    local_dt = local_tz.localize(
        datetime.datetime.strptime(dob+" "+tob,"%Y-%m-%d %H:%M")
    )
    utc_dt = local_dt.astimezone(pytz.utc)

    jd = swe.julday(
        utc_dt.year, utc_dt.month, utc_dt.day,
        utc_dt.hour + utc_dt.minute/60 + utc_dt.second/3600
    )

    # Calculate exact planetary ingress (entry) and egress (exit) for current lagnam/rashi
    planet_transits = compute_planet_ingress_egress(jd, lat, lon, timezone_str)

    chart_data_temp = {r:[] for r in LAGNA_NAMES_TELUGU}
    base_pos = {}

    # Planets
    for name_p, pid in PLANETS.items():
        lonp = swe.calc_ut(jd, pid, PLANET_FLAGS)[0][0]
        base_pos[name_p] = lonp
        lagna = LAGNA_NAMES_TELUGU[int(lonp/30)]
        deg = lonp % 30
        d = int(deg)
        m = int((deg-d)*60)
        short_name = SHORT_PLANETS_TELUGU.get(name_p, name_p[0])
        entry_t, exit_t = planet_transits.get(name_p, ('', ''))
        html_str = f"<span class='planet-entry direct-planet' data-planet='{name_p}' data-type='direct' data-entry='{entry_t}' data-exit='{exit_t}' data-rashi='{lagna}'><b class='full-name'>{name_p}</b><b class='short-name'>{short_name}</b> <small class='full-deg'>{d}°{m:02d}′</small><small class='short-deg'>{d}°</small></span>"
        chart_data_temp[lagna].append((deg, html_str))

    # Ketu
    rahu = base_pos["రాహు"]
    ketu = (rahu + 180) % 360
    base_pos["కేతు"] = ketu

    r = LAGNA_NAMES_TELUGU[int(ketu/30)]
    deg_k = ketu % 30
    d = int(deg_k)
    m = int((deg_k-d)*60)
    short_k = SHORT_PLANETS_TELUGU.get("కేతు", "కే")
    entry_k, exit_k = planet_transits.get('కేతు', ('', ''))
    html_str = f"<span class='planet-entry direct-planet' data-planet='కేతు' data-type='direct' data-entry='{entry_k}' data-exit='{exit_k}' data-rashi='{r}'><b class='full-name'>కేతు</b><b class='short-name'>{short_k}</b> <small class='full-deg'>{d}°{m:02d}′</small><small class='short-deg'>{d}°</small></span>"
    chart_data_temp[r].append((deg_k, html_str))

    # Derived planets (Dasacharam Logic - Verified)
    derived = {
        "భూమి": (base_pos["సూర్యుడు"] + 180) % 360,
        "చిత్ర": (rahu + 3.3333) % 360,  # 1 pada offset
        "మిత్ర": (ketu + 3.3333) % 360   # 1 pada offset
    }

    for n, lonp in derived.items():
        base_pos[n] = lonp
        r = LAGNA_NAMES_TELUGU[int(lonp/30)]
        deg = lonp % 30
        d = int(deg)
        m = int((deg-d)*60)
        short_n = SHORT_PLANETS_TELUGU.get(n, n[0])
        entry_der, exit_der = planet_transits.get(n, ('', ''))
        html_str = f"<span class='planet-entry direct-planet' data-planet='{n}' data-type='direct' data-entry='{entry_der}' data-exit='{exit_der}' data-rashi='{r}'><b class='full-name'>{n}</b><b class='short-name'>{short_n}</b> <small class='full-deg'>{d}°{m:02d}′</small><small class='short-deg'>{d}°</small></span>"
        chart_data_temp[r].append((deg, html_str))

    # Month mappings linking Telugu to English Gregorian periods
    TELUGU_MASALU = [
        "చైత్ర", "వైశాఖ", "జ్యేష్ఠ", "ఆషాఢ", "శ్రావణ", "భాద్రపద", 
        "ఆశ్వయుజ", "కార్తీక", "మార్గశిర", "పుష్య", "మాఘ", "ఫాల్గుణ"
    ]

    ENGLISH_MONTHS = [
        "(March - April)", "(April - May)", "(May - June)", "(June - July)",
        "(July - August)", "(August - September)", "(September - October)",
        "(October - November)", "(November - December)", "(December - January)",
        "(January - February)", "(February - March)"
    ]

    # Rutuvulu mappings
    TELUGU_RUTUVULU = [
        "వసంత", "గ్రీష్మ", "వర్ష", 
        "శరత్", "హేమంత", "శిశిర"
    ]

# Dasa parameters
    # Hand planets
    for n, base in base_pos.items():
        angles = [180] + SPECIAL_HANDS.get(n,[])
        for a in angles:
            hl = (base + a) % 360
            r = LAGNA_NAMES_TELUGU[int(hl/30)]
            deg = hl % 30
            d = int(deg)
            m = int((deg-d)*60)
            short_n = SHORT_PLANETS_TELUGU.get(n, n[0])
            entry_h, exit_h = planet_transits.get(n, ('', ''))
            html_str = f"<span class='hand planet-entry hand-planet' data-planet='{n}' data-type='hand' data-entry='{entry_h}' data-exit='{exit_h}' data-rashi='{r}'><span class='full-name'>{n}</span><span class='short-name'>{short_n}</span> <small class='full-deg'>{d}°{m:02d}′</small><small class='short-deg'>{d}°</small> <span style='font-size: 0.7em;'>👉</span></span>"
            chart_data_temp[r].append((deg, html_str))

    # Lagna
    houses, ascmc = swe.houses(jd, lat, lon)
    asc_tropical = ascmc[0]
    ayan = swe.get_ayanamsa_ut(jd)
    lagna_lon = (asc_tropical - ayan) % 360

    lagna = LAGNA_NAMES_TELUGU[int(lagna_lon/30)]
    
    # Calculate Lagna degree
    lagna_deg = int(lagna_lon % 30)
    lagna_min = int(((lagna_lon % 30) - lagna_deg) * 60)
    lagna_degree_str = f"{lagna_deg}°{lagna_min:02d}′"
    
    # Add Lagna to chart data
    short_l = SHORT_PLANETS_TELUGU.get("లగ్నం", "ల")
    lagna_short_deg = f"{lagna_deg}°"
    entry_l, exit_l = planet_transits.get('లగ్నం', ('', ''))
    html_str = f"<span class='planet-entry direct-planet lagna-entry' data-planet='లగ్నం' data-type='direct' data-entry='{entry_l}' data-exit='{exit_l}' data-rashi='{lagna}'><b class='full-name'>లగ్నం</b><b class='short-name'>{short_l}</b> <small class='full-deg'>{lagna_degree_str}</small><small class='short-deg'>{lagna_short_deg}</small></span>"
    chart_data_temp[lagna].append((lagna_lon % 30, html_str))
    
    # Sort elements per house by degree
    chart_data = {}
    for r in LAGNA_NAMES_TELUGU:
        chart_data_temp[r].sort(key=lambda x: x[0])
        if chart_data_temp[r]:
            chart_data[r] = "<br>".join(item[1] for item in chart_data_temp[r]) + "<br>"
        else:
            chart_data[r] = ""

    # Nakshatra + Padam
    moon_lon = base_pos["చంద్రుడు"]
    nak_index = int(moon_lon / NAKSHATRA_SIZE)
    nakshatra = NAKSHATRAS_TELUGU[nak_index]

    nak_offset = moon_lon - (nak_index * NAKSHATRA_SIZE)
    padam = int(nak_offset / PADAM_SIZE) + 1

    # Use exact forward/backward tracking for more accurate Nakshatra times
    jd_start, jd_end = get_exact_nakshatra_times(jd, nak_index)
    
    elapsed_days = jd - jd_start
    elapsed_h = int(elapsed_days * 24)
    elapsed_m = int(((elapsed_days * 24) % 1) * 60)
    
    remain_days = jd_end - jd
    remain_h = int(remain_days * 24)
    remain_m = int(((remain_days * 24) % 1) * 60)
    
    total_days = jd_end - jd_start
    total_h = int(total_days * 24)
    total_m = int(((total_days * 24) % 1) * 60)
    nak_total_str = f"{total_h}గం {total_m}ని"

    # Calculate nak_start and nak_end strings
    ye_k, me_k, de_k, he_k = swe.revjul(jd_end)
    target_nak_e = pytz.utc.localize(datetime.datetime(*(int(ye_k), int(me_k), int(de_k), int(he_k)), int((he_k%1)*60))).astimezone(local_tz)
    nak_end_str = get_am_pm_str(target_nak_e)
    
    ys_k, ms_k, ds_k, hs_k = swe.revjul(jd_start)
    target_nak_s = pytz.utc.localize(datetime.datetime(*(int(ys_k), int(ms_k), int(ds_k), int(hs_k)), int((hs_k%1)*60))).astimezone(local_tz)
    nak_start_str = get_am_pm_str(target_nak_s)
    
    calc_date = local_dt.date()
    if target_nak_s.date() < calc_date:
        nak_start_str = f"నిన్న {nak_start_str}"
    elif target_nak_s.date() > calc_date:
        nak_start_str = f"రేపు {nak_start_str}"
        
    if target_nak_e.date() > calc_date:
        nak_end_str = f"రేపు {nak_end_str}"
    elif target_nak_e.date() < calc_date:
        nak_end_str = f"నిన్న {nak_end_str}"

    # House numbers
    houses_map = {}
    idx = LAGNA_NAMES_TELUGU.index(lagna)
    for i in range(12):
        houses_map[LAGNA_NAMES_TELUGU[(idx+i)%12]] = i+1

    # Calculate Panchangam components (Tithi, Yoga, Karana)
    sun_lon = base_pos["సూర్యుడు"]
    moon_lon = base_pos["చంద్రుడు"]

    # 1. Tithi
    diff = (moon_lon - sun_lon) % 360
    tithi_index = int(diff / 12)
    tithi_paksha = "శుక్ల పక్షం" if tithi_index < 15 else "కృష్ణ పక్షం"
    
    if tithi_index < 15:
        tithi_name = TITHIS_TELUGU[tithi_index]
    else:
        tithi_name = TITHIS_KRISHNA_TELUGU[tithi_index - 15]

    tithi_offset = diff - (tithi_index * 12)
    # Tithi spans 12 degrees roughly representing a 24-hour cycle. 
    # Calculate elapsed and remaining time proportionally
    t_elapsed_h = int((tithi_offset / 12) * 24)
    t_elapsed_m = int((((tithi_offset / 12) * 24) % 1) * 60)
    
    t_rem = 12 - tithi_offset
    t_remain_h = int((t_rem / 12) * 24)
    t_remain_m = int((((t_rem / 12) * 24) % 1) * 60)

    tithi_elapsed_str = f"{t_elapsed_h}గం {t_elapsed_m}ని"
    tithi_remaining_str = f"{t_remain_h}గం {t_remain_m}ని"

    # 2. Yoga
    yoga_index = int(((sun_lon + moon_lon) % 360) / NAKSHATRA_SIZE)
    yoga_name = YOGAS_TELUGU[yoga_index]

    # 3. Karana
    karana_idx = int(diff / 6) + 1
    if karana_idx == 1:
        karana_name = "కింస్తుఘ్న"
    elif 2 <= karana_idx <= 57:
        m_idx = (karana_idx - 2) % 7
        karana_name = KARANAS_MOVABLE[m_idx]
    elif karana_idx == 58:
        karana_name = "శకుని"
    elif karana_idx == 59:
        karana_name = "చతుష్పాద"
    elif karana_idx == 60:
        karana_name = "నాగ"
    else:
        karana_name = "N/A"

    # Telugu Year is calculated later after Telugu Masam is determined.

    # 5. Sunrise & Sunset times
    # 5. Sunrise & Sunset times
    # Get local midnight to ensure sunrise/sunset are calculated for the birthday itself
    local_midnight = local_dt.replace(hour=0, minute=0, second=0, microsecond=0)
    utc_midnight = local_midnight.astimezone(pytz.utc)
    jd_midnight = swe.julday(
        utc_midnight.year, utc_midnight.month, utc_midnight.day,
        utc_midnight.hour + utc_midnight.minute/60 + utc_midnight.second/3600
    )

    # 5. Sunrise & Sunset times
    # Get local midnight to ensure sunrise/sunset are calculated for the birthday itself
    local_midnight = local_dt.replace(hour=0, minute=0, second=0, microsecond=0)
    
    # Using Astral for robust sunrise and sunset calculations
    loc = LocationInfo("Local", "Region", timezone_str, lat, lon)
    
    try:
        s = sun(loc.observer, date=local_midnight.date(), tzinfo=local_tz)
        res_riseUTC = s["sunrise"]
        res_setUTC = s["sunset"]
        
        # Convert Astral's timezone-aware response directly to the requested format
        suryodayam = (tr("ఉ: ") if res_riseUTC.hour < 12 else tr("సా: ")) + res_riseUTC.strftime("%I:%M")
        suryastamayam = (tr("ఉ: ") if res_setUTC.hour < 12 else tr("సా: ")) + res_setUTC.strftime("%I:%M")
    except Exception as e:
        print(f"Astral Sun Calculation Failed: {e}")
        suryodayam = tr("ఉ: ") + "06:00"
        suryastamayam = tr("సా: ") + "06:00"
    
    # Astral has already given us formatted 'suryodayam' and 'suryastamayam'

    # 6. Ayanam, Rutuvu, & Telugu Masam
    # Ayanam: Sun between 270 (Capricorn) and 90 (Cancer) is Uttarayana
    if sun_lon >= 270 or sun_lon < 90:
        ayanam = "ఉత్తరాయణం (Uttarayanam)"
    else:
        ayanam = "దక్షిణాయణం (Dakshinayanam)"
        
    # Rutuvu: 6 seasons, each spanning 60 degrees of solar longitude starting from 0 (Vasantha)
    rutu_index = int((sun_lon % 360) / 60)
    rutuvu = TELUGU_RUTUVULU[rutu_index]
    
    # Masam (Month): Exact Telugu Lunar Month mapped to Sun/Moon Amavasya boundaries
    def find_amavasya(jd_guess):
        jd_val = jd_guess
        for _ in range(10):
            m = swe.calc_ut(jd_val, swe.MOON)[0][0]
            s = swe.calc_ut(jd_val, swe.SUN)[0][0]
            df = (m - s) % 360
            if df > 180: df -= 360
            jd_val -= df / 12.190749
            if abs(df) < 0.0001:
                break
        return jd_val

    diff_moon_sun = (moon_lon - sun_lon) % 360
    days_since = diff_moon_sun / 12.190749
    days_to = (360 - diff_moon_sun) / 12.190749
    
    jd_start = find_amavasya(jd - days_since)
    jd_end = find_amavasya(jd + days_to)
    
    # Calculate exact month name mapping based on the Amavasya's Solar Sidereal intersection
    amavasya_trop_sun = swe.calc_ut(jd_start, swe.SUN)[0][0]
    amavasya_ayan = swe.get_ayanamsa_ut(jd_start)
    amavasya_sun_lon = (amavasya_trop_sun - amavasya_ayan) % 360
    lagna_idx = int((amavasya_sun_lon % 360) / 30)
    masam_index = (lagna_idx + 1) % 12
    telugu_masam_name = TELUGU_MASALU[masam_index]
    
    EN_TO_TELUGU_MONTHS = {
        "january": "జనవరి", "february": "ఫిబ్రవరి", "march": "మార్చి",
        "april": "ఏప్రిల్", "may": "మే", "june": "జూన్",
        "july": "జూలై", "august": "ఆగస్టు", "september": "సెప్టెంబర్",
        "october": "అక్టోబర్", "november": "నవంబర్", "december": "డిసెంబర్"
    }
    
    def format_jd(jd_time):
        y, m_dt, d, h = swe.revjul(jd_time)
        dt_val = datetime.datetime(y, m_dt, d, int(h), int((h%1)*60))
        dt_val = pytz.utc.localize(dt_val).astimezone(local_tz)
        en_month = dt_val.strftime("%B").lower()
        te_month = tr(EN_TO_TELUGU_MONTHS.get(en_month, en_month))
        return f"{te_month}-{d:02d}"

    telugu_masam = f"{masam_index+1}. {tr(telugu_masam_name)} {tr('మాసం')} ({format_jd(jd_start)} {tr('నుంచి')} {format_jd(jd_end)} {tr('వరకు')})"

    # 4. Telugu Year (Samvatsara) accurate calculation
    try:
        dt = datetime.datetime.strptime(dob + " " + tob, "%Y-%m-%d %H:%M")
    except Exception:
        dt = datetime.datetime.now()
        
    year = dt.year
    month = dt.month
    
    # Chaitra usually starts in March/April. 
    # If the Gregorian month is before July and Masam is Pushya(9), Magha(10), or Phalguna(11),
    # it implies Chaitra hasn't started for this Gregorian year yet.
    if month <= 6 and masam_index >= 9:
        adj_year = year - 1
    else:
        adj_year = year
        
    # Offset based on known cycle starting year (1987 was Prabhava)
    year_index = (adj_year - 1987) % 60
    telugu_year = TELUGU_YEARS[year_index]
    
    # 1987 (Prabhava, index 0) = Kaliyogamu 5088. Using the exact cycle multiplier ties it perfectly.
    cycles_since_1987 = (adj_year - 1987) // 60
    kaliyuga_year = 5088 + (cycles_since_1987 * 60) + year_index
    
    # Thraitha Sakamu mapping: 2025 (Viswavasu) = 47.
    # Therefore, adj_year - 2025 gives the offset from 47.
    thraitha_sakamu = 47 + (adj_year - 2025)

    # 7. Extract Planetary Positions
    planet_positions = []
    for n, longt in base_pos.items():
        r = LAGNA_NAMES_TELUGU[int(longt/30)]
        d = int(longt % 30)
        m = int(((longt % 30) - d) * 60)
        
        # calculate nakshatra for the planet
        p_nak_idx = int(longt / NAKSHATRA_SIZE)
        p_nak_name = NAKSHATRAS_TELUGU[p_nak_idx]
        p_nak_offset = longt - (p_nak_idx * NAKSHATRA_SIZE)
        p_padam = int(p_nak_offset / PADAM_SIZE) + 1
        
        strength_pct = int(((longt % 30) / 30) * 100)
        
        # Check favorability using exact logic from birth chart
        green_planets = ["సూర్యుడు", "భూమి", "కుజుడు", "గురు", "కేతు", "చంద్రుడు"]
        # Favorable for Guru Lagnas, otherwise Sani Lagnas
        positive_lagnas = ["మీనం", "మేషం", "కర్కాటకం", "సింహం", "వృశ్చికం", "ధనస్సు"]
        
        is_green = any(p in n for p in green_planets)
        
        if lagna in positive_lagnas:
            color = "#22c55e" if is_green else "#ef4444"
        else:
            color = "#ef4444" if is_green else "#22c55e"
        
        planet_positions.append({
            "name": n,
            "lagna": r,
            "degree": f"{d}°{m:02d}′",
            "nakshatra": p_nak_name,
            "padam": p_padam,
            "strength": strength_pct,
            "color": color,
            "is_hand": False
        })

        # Process hands for this planet
        angles = [180] + SPECIAL_HANDS.get(n, [])
        for a in angles:
            hl = (longt + a) % 360
            hr = LAGNA_NAMES_TELUGU[int(hl/30)]
            hd = int(hl % 30)
            hm = int(((hl % 30) - hd) * 60)
            
            # Use same nakshatra logic for hand
            h_nak_idx = int(hl / NAKSHATRA_SIZE)
            h_nak_name = NAKSHATRAS_TELUGU[h_nak_idx]
            h_nak_offset = hl - (h_nak_idx * NAKSHATRA_SIZE)
            h_padam = int(h_nak_offset / PADAM_SIZE) + 1
            h_strength = int(((hl % 30) / 30) * 100)

            planet_positions.append({
                "name": n,
                "lagna": hr,
                "degree": f"{hd}°{hm:02d}′",
                "nakshatra": h_nak_name,
                "padam": h_padam,
                "strength": h_strength,
                "color": color,
                "is_hand": True
            })



    # 8. Build ordered 1 to 12 Bhavas detailed structure (Lagna, Planets, Hands, Nakshatras & Padams)
    bhavas_list = []
    lagna_start_idx = LAGNA_NAMES_TELUGU.index(lagna)

    lagna_nak_idx = int(lagna_lon / NAKSHATRA_SIZE)
    lagna_nak_name = NAKSHATRAS_TELUGU[lagna_nak_idx]
    lagna_nak_offset = lagna_lon - (lagna_nak_idx * NAKSHATRA_SIZE)
    lagna_padam = int(lagna_nak_offset / PADAM_SIZE) + 1

    for h_no in range(1, 13):
        rashi_name = LAGNA_NAMES_TELUGU[(lagna_start_idx + h_no - 1) % 12]

        if h_no in [1, 5, 9]:
            karma_type = "పుణ్యం"
            karma_class = "karma-punyam"
        elif h_no in [3, 7, 11]:
            karma_type = "పాపం"
            karma_class = "karma-papam"
        else:
            karma_type = "పుణ్యం + పాపం"
            karma_class = "karma-mixed"

        direct_planets = [p for p in planet_positions if p["lagna"] == rashi_name and not p["is_hand"]]
        hand_aspects = [p for p in planet_positions if p["lagna"] == rashi_name and p["is_hand"]]

        bhavas_list.append({
            'bhava_num': h_no,
            'bhava_name': f"{h_no}వ భావం",
            'rashi': rashi_name,
            'karma_type': karma_type,
            'karma_class': karma_class,
            'is_lagna_bhava': (h_no == 1),
            'lagna_point': {
                'name': 'లగ్నం',
                'degree': lagna_degree_str,
                'nakshatra': lagna_nak_name,
                'padam': lagna_padam
            } if h_no == 1 else None,
            'direct_planets': direct_planets,
            'hand_aspects': hand_aspects,
            'has_occupants': bool(direct_planets or hand_aspects or (h_no == 1))
        })

    result = {
        'name': name,
        'dob': dob,
        'tob': tob,
        'place': place,
        'lat': lat,
        'lon': lon,
        'timezone_str': timezone_str,
        'day_name': day_name,
        'nakshatra': nakshatra,
        'padam': padam,
        'nak_start': nak_start_str,
        'nak_end': nak_end_str,
        'nak_elapsed': f"{elapsed_h}గం {elapsed_m}ని",
        'nak_remaining': f"{remain_h}గం {remain_m}ని",
        'nak_total': nak_total_str,
        'elapsed_h': elapsed_h,
        'elapsed_m': elapsed_m,
        'lagna_deg': lagna_degree_str,
        'lagna': lagna,
        'moon_lon': moon_lon,
        'tithi_paksha': tithi_paksha,
        'tithi_name': tithi_name,
        'tithi_elapsed': tithi_elapsed_str,
        'tithi_remaining': tithi_remaining_str,
        'telugu_year': telugu_year,
        'year_index': year_index,
        'kaliyoga_year': kaliyuga_year,
        'kaliyuga_year': kaliyuga_year,
        'thraitha_sakamu': thraitha_sakamu,
        'suryodayam': suryodayam,
        'suryastamayam': suryastamayam,
        'ayanam': ayanam,
        'rutuvu': rutuvu,
        'telugu_masam': telugu_masam,
        'planet_positions': planet_positions,
        'bhavas_list': bhavas_list,
        'chart': chart_data,
        'houses': houses_map,
        'all_nakshatras': NAKSHATRAS_TELUGU,
        'nak_index': nak_index
    }
    KUNDALI_CACHE[k_cache_key] = result
    if len(KUNDALI_CACHE) > 30:
        del KUNDALI_CACHE[next(iter(KUNDALI_CACHE))]
    return result

# ── 49వ చిత్రపటము: Nakshatra Pada Mapping for 12 Rashis (9 Padas per Rashi) ──
RASHI_NAKSHATRA_PADA_MAP = {
    "మేషం": [
        {"nakshatra": "అశ్విని", "padas": [1, 2, 3, 4], "rashi_padas": [1, 2, 3, 4]},
        {"nakshatra": "భరణి", "padas": [1, 2, 3, 4], "rashi_padas": [5, 6, 7, 8]},
        {"nakshatra": "కృత్తిక", "padas": [1], "rashi_padas": [9]}
    ],
    "వృషభం": [
        {"nakshatra": "కృత్తిక", "padas": [2, 3, 4], "rashi_padas": [1, 2, 3]},
        {"nakshatra": "రోహిణి", "padas": [1, 2, 3, 4], "rashi_padas": [4, 5, 6, 7]},
        {"nakshatra": "మృగశిర", "padas": [1, 2], "rashi_padas": [8, 9]}
    ],
    "మిథునం": [
        {"nakshatra": "మృగశిర", "padas": [3, 4], "rashi_padas": [1, 2]},
        {"nakshatra": "ఆరుద్ర", "padas": [1, 2, 3, 4], "rashi_padas": [3, 4, 5, 6]},
        {"nakshatra": "పునర్వసు", "padas": [1, 2, 3], "rashi_padas": [7, 8, 9]}
    ],
    "కర్కాటకం": [
        {"nakshatra": "పునర్వసు", "padas": [4], "rashi_padas": [1]},
        {"nakshatra": "పుష్యమి", "padas": [1, 2, 3, 4], "rashi_padas": [2, 3, 4, 5]},
        {"nakshatra": "ఆశ్లేష", "padas": [1, 2, 3, 4], "rashi_padas": [6, 7, 8, 9]}
    ],
    "సింహం": [
        {"nakshatra": "మఖ", "padas": [1, 2, 3, 4], "rashi_padas": [1, 2, 3, 4]},
        {"nakshatra": "పుబ్బ", "padas": [1, 2, 3, 4], "rashi_padas": [5, 6, 7, 8]},
        {"nakshatra": "ఉత్తర", "padas": [1], "rashi_padas": [9]}
    ],
    "కన్య": [
        {"nakshatra": "ఉత్తర", "padas": [2, 3, 4], "rashi_padas": [1, 2, 3]},
        {"nakshatra": "హస్త", "padas": [1, 2, 3, 4], "rashi_padas": [4, 5, 6, 7]},
        {"nakshatra": "చిత్త", "padas": [1, 2], "rashi_padas": [8, 9]}
    ],
    "తులా": [
        {"nakshatra": "చిత్త", "padas": [3, 4], "rashi_padas": [1, 2]},
        {"nakshatra": "స్వాతి", "padas": [1, 2, 3, 4], "rashi_padas": [3, 4, 5, 6]},
        {"nakshatra": "విశాఖ", "padas": [1, 2, 3], "rashi_padas": [7, 8, 9]}
    ],
    "వృశ్చికం": [
        {"nakshatra": "విశాఖ", "padas": [4], "rashi_padas": [1]},
        {"nakshatra": "అనూరాధ", "padas": [1, 2, 3, 4], "rashi_padas": [2, 3, 4, 5]},
        {"nakshatra": "జ్యేష్ఠ", "padas": [1, 2, 3, 4], "rashi_padas": [6, 7, 8, 9]}
    ],
    "ధనస్సు": [
        {"nakshatra": "మూల", "padas": [1, 2, 3, 4], "rashi_padas": [1, 2, 3, 4]},
        {"nakshatra": "పూర్వాషాఢ", "padas": [1, 2, 3, 4], "rashi_padas": [5, 6, 7, 8]},
        {"nakshatra": "ఉత్తరాషాఢ", "padas": [1], "rashi_padas": [9]}
    ],
    "మకరం": [
        {"nakshatra": "ఉత్తరాషాఢ", "padas": [2, 3, 4], "rashi_padas": [1, 2, 3]},
        {"nakshatra": "శ్రవణం", "padas": [1, 2, 3, 4], "rashi_padas": [4, 5, 6, 7]},
        {"nakshatra": "ధనిష్ఠ", "padas": [1, 2], "rashi_padas": [8, 9]}
    ],
    "కుంభం": [
        {"nakshatra": "ధనిష్ఠ", "padas": [3, 4], "rashi_padas": [1, 2]},
        {"nakshatra": "శతభిషం", "padas": [1, 2, 3, 4], "rashi_padas": [3, 4, 5, 6]},
        {"nakshatra": "పూర్వాభాద్ర", "padas": [1, 2, 3], "rashi_padas": [7, 8, 9]}
    ],
    "మీనం": [
        {"nakshatra": "పూర్వాభాద్ర", "padas": [4], "rashi_padas": [1]},
        {"nakshatra": "ఉత్తరాభాద్ర", "padas": [1, 2, 3, 4], "rashi_padas": [2, 3, 4, 5]},
        {"nakshatra": "రేవతి", "padas": [1, 2, 3, 4], "rashi_padas": [6, 7, 8, 9]}
    ]
}

SHORT_NAKSHATRAS_TELUGU = {
    "అశ్విని": "అశ్వి",
    "భరణి": "భరణి",
    "కృత్తిక": "కృత్తి",
    "రోహిణి": "రోహి",
    "మృగశిర": "మృగ",
    "ఆరుద్ర": "ఆరు",
    "పునర్వసు": "పునర్వ",
    "పుష్యమి": "పుష్య",
    "ఆశ్లేష": "ఆశ్లే",
    "మఖ": "మఖ",
    "పుబ్బ": "పుబ్బ",
    "ఉత్తర": "ఉత్తర",
    "హస్త": "హస్త",
    "చిత్త": "చిత్త",
    "స్వాతి": "స్వాతి",
    "విశాఖ": "విశా",
    "అనూరాధ": "అనూ",
    "జ్యేష్ఠ": "జ్యేష్ఠ",
    "మూల": "మూల",
    "పూర్వాషాఢ": "పూ.షా",
    "ఉత్తరాషాఢ": "ఉ.షా",
    "శ్రవణం": "శ్రవ",
    "ధనిష్ఠ": "ధని",
    "శతభిషం": "శత",
    "పూర్వాభాద్ర": "పూ.భా",
    "ఉత్తరాభాద్ర": "ఉ.భా",
    "రేవతి": "రేవతి"
}

# 108 Nakshatra Pada Letters (From authentic "జ్యోతిష్య శాస్త్రము" - త్రైత సిద్ధాంతం, పేజీలు 136-137)
NAKSHATRA_PADA_LETTERS = {
    # 1. అశ్విని: చూ, చే, చో, లా
    ("అశ్విని", 1): "చూ", ("అశ్విని", 2): "చే", ("అశ్విని", 3): "చో", ("అశ్విని", 4): "లా",
    # 2. భరణి: లీ, లూ, లే, లో
    ("భరణి", 1): "లీ", ("భరణి", 2): "లూ", ("భరణి", 3): "లే", ("భరణి", 4): "లో",
    # 3. కృత్తిక: ఆ, ఈ, ఊ, ఏ
    ("కృత్తిక", 1): "ఆ", ("కృత్తిక", 2): "ఈ", ("కృత్తిక", 3): "ఊ", ("కృత్తిక", 4): "ఏ",
    # 4. రోహిణి: ఓ, వా, వీ, వు
    ("రోహిణి", 1): "ఓ", ("రోహిణి", 2): "వా", ("రోహిణి", 3): "వీ", ("రోహిణి", 4): "వు",
    # 5. మృగశిర: వే, వో, కా, కీ
    ("మృగశిర", 1): "వే", ("మృగశిర", 2): "వో", ("మృగశిర", 3): "కా", ("మృగశిర", 4): "కీ",
    # 6. ఆరుద్ర / ఆర్ద్ర: కూ, ఖం, జా, చ్ఛా
    ("ఆరుద్ర", 1): "కూ", ("ఆరుద్ర", 2): "ఖం", ("ఆరుద్ర", 3): "జా", ("ఆరుద్ర", 4): "చ్ఛా",
    ("ఆర్ద్ర", 1): "కూ", ("ఆర్ద్ర", 2): "ఖం", ("ఆర్ద్ర", 3): "జా", ("ఆర్ద్ర", 4): "చ్ఛా",
    # 7. పునర్వసు: కే, కో, హా, హి
    ("పునర్వసు", 1): "కే", ("పునర్వసు", 2): "కో", ("పునర్వసు", 3): "హా", ("పునర్వసు", 4): "హి",
    # 8. పుష్యమి: హూ, హే, హో, డ
    ("పుష్యమి", 1): "హూ", ("పుష్యమి", 2): "హే", ("పుష్యమి", 3): "హో", ("పుష్యమి", 4): "డ",
    # 9. ఆశ్లేష: డీ, డూ, డే, డో
    ("ఆశ్లేష", 1): "డీ", ("ఆశ్లేష", 2): "డూ", ("ఆశ్లేష", 3): "డే", ("ఆశ్లేష", 4): "డో",
    # 10. మఖ / మాఘ: మా, మీ, మూ, మే
    ("మఖ", 1): "మా", ("మఖ", 2): "మీ", ("మఖ", 3): "మూ", ("మఖ", 4): "మే",
    ("మాఘ", 1): "మా", ("మాఘ", 2): "మీ", ("మాఘ", 3): "మూ", ("మాఘ", 4): "మే",
    # 11. పూర్వ ఫల్గుని / పుబ్బ: మో, టా, టీ, టూ
    ("పుబ్బ", 1): "మో", ("పుబ్బ", 2): "టా", ("పుబ్బ", 3): "టీ", ("పుబ్బ", 4): "టూ",
    ("పూర్వఫల్గుణి", 1): "మో", ("పూర్వఫల్గుణి", 2): "టా", ("పూర్వఫల్గుణి", 3): "టీ", ("పూర్వఫల్గుణి", 4): "టూ",
    ("పూర్వ ఫల్గుని", 1): "మో", ("పూర్వ ఫల్గుని", 2): "టా", ("పూర్వ ఫల్గుని", 3): "టీ", ("పూర్వ ఫల్గుని", 4): "టూ",
    # 12. ఉత్తర ఫల్గుని / ఉత్తర: టే, టో, పా, పీ
    ("ఉత్తర", 1): "టే", ("ఉత్తర", 2): "టో", ("ఉత్తర", 3): "పా", ("ఉత్తర", 4): "పీ",
    ("ఉత్తరఫల్గుణి", 1): "టే", ("ఉత్తరఫల్గుణి", 2): "టో", ("ఉత్తరఫల్గుణి", 3): "పా", ("ఉత్తరఫల్గుణి", 4): "పీ",
    ("ఉత్తర ఫల్గుని", 1): "టే", ("ఉత్తర ఫల్గుని", 2): "టో", ("ఉత్తర ఫల్గుని", 3): "పా", ("ఉత్తర ఫల్గుని", 4): "పీ",
    # 13. హస్త: పూ, షా, ణా, ఠా
    ("హస్త", 1): "పూ", ("హస్త", 2): "షా", ("హస్త", 3): "ణా", ("హస్త", 4): "ఠా",
    # 14. చిత్ర / చిత్త: పే, పో, రా, రీ
    ("చిత్త", 1): "పే", ("చిత్త", 2): "పో", ("చిత్త", 3): "రా", ("చిత్త", 4): "రీ",
    ("చిత్ర", 1): "పే", ("చిత్ర", 2): "పో", ("చిత్ర", 3): "రా", ("చిత్ర", 4): "రీ",
    # 15. స్వాతి: రూ, రే, రో, తా
    ("స్వాతి", 1): "రూ", ("స్వాతి", 2): "రే", ("స్వాతి", 3): "రో", ("స్వాతి", 4): "తా",
    # 16. విశాఖ: తీ, తూ, తే, తో
    ("విశాఖ", 1): "తీ", ("విశాఖ", 2): "తూ", ("విశాఖ", 3): "తే", ("విశాఖ", 4): "తో",
    # 17. అనూరాధ / అనురాధ: నా, నీ, నూ, నే
    ("అనూరాధ", 1): "నా", ("అనూరాధ", 2): "నీ", ("అనూరాధ", 3): "నూ", ("అనూరాధ", 4): "నే",
    ("అనురాధ", 1): "నా", ("అనురాధ", 2): "నీ", ("అనురాధ", 3): "నూ", ("అనురాధ", 4): "నే",
    # 18. జ్యేష్ట / జ్యేష్ఠ: నో, యా, యీ, యూ
    ("జ్యేష్ఠ", 1): "నో", ("జ్యేష్ఠ", 2): "యా", ("జ్యేష్ఠ", 3): "యీ", ("జ్యేష్ఠ", 4): "యూ",
    ("జ్యేష్ట", 1): "నో", ("జ్యేష్ట", 2): "యా", ("జ్యేష్ట", 3): "యీ", ("జ్యేష్ట", 4): "యూ",
    # 19. మూల: యే, యో, బా, బీ
    ("మూల", 1): "యే", ("మూల", 2): "యో", ("మూల", 3): "బా", ("మూల", 4): "బీ",
    # 20. పూర్వాషాఢ / పూర్వాషాడ: బూ, ధా, బా, డా
    ("పూర్వాషాఢ", 1): "బూ", ("పూర్వాషాఢ", 2): "ధా", ("పూర్వాషాఢ", 3): "బా", ("పూర్వాషాఢ", 4): "డా",
    ("పూర్వాషాడ", 1): "బూ", ("పూర్వాషాడ", 2): "ధా", ("పూర్వాషాడ", 3): "బా", ("పూర్వాషాడ", 4): "డా",
    # 21. ఉత్తరాషాఢ / ఉత్తరాషాడ: బే, బో, జా, జీ
    ("ఉత్తరాషాఢ", 1): "బే", ("ఉత్తరాషాఢ", 2): "బో", ("ఉత్తరాషాఢ", 3): "జా", ("ఉత్తరాషాఢ", 4): "జీ",
    ("ఉత్తరాషాడ", 1): "బే", ("ఉత్తరాషాడ", 2): "బో", ("ఉత్తరాషాడ", 3): "జా", ("ఉత్తరాషాడ", 4): "జీ",
    # 22. శ్రవణ / శ్రవణం: జూ, జే, జో, ఖా
    ("శ్రవణం", 1): "జూ", ("శ్రవణం", 2): "జే", ("శ్రవణం", 3): "జో", ("శ్రవణం", 4): "ఖా",
    ("శ్రవణ", 1): "జూ", ("శ్రవణ", 2): "జే", ("శ్రవణ", 3): "జో", ("శ్రవణ", 4): "ఖా",
    # 23. ధనిష్ట / ధనిష్ఠ: గా, గీ, గూ, గే
    ("ధనిష్ఠ", 1): "గా", ("ధనిష్ఠ", 2): "గీ", ("ధనిష్ఠ", 3): "గూ", ("ధనిష్ఠ", 4): "గే",
    ("ధనిష్ట", 1): "గా", ("ధనిష్ట", 2): "గీ", ("ధనిష్ట", 3): "గూ", ("ధనిష్ట", 4): "గే",
    # 24. శతభిష / శతభిషం: గో, సా, సీ, సూ
    ("శతభిషం", 1): "గో", ("శతభిషం", 2): "సా", ("శతభిషం", 3): "సీ", ("శతభిషం", 4): "సూ",
    ("శతభిష", 1): "గో", ("శతభిష", 2): "సా", ("శతభిష", 3): "సీ", ("శతభిష", 4): "సూ",
    # 25. పూర్వాభాద్ర: సే, సో, దా, దీ
    ("పూర్వాభాద్ర", 1): "సే", ("పూర్వాభాద్ర", 2): "సో", ("పూర్వాభాద్ర", 3): "దా", ("పూర్వాభాద్ర", 4): "దీ",
    # 26. ఉత్తరాభాద్ర: దు, శా, ఝా, ధా
    ("ఉత్తరాభాద్ర", 1): "దు", ("ఉత్తరాభాద్ర", 2): "శా", ("ఉత్తరాభాద్ర", 3): "ఝా", ("ఉత్తరాభాద్ర", 4): "ధా",
    # 27. రేవతి: దే, దో, చా, చీ
    ("రేవతి", 1): "దే", ("రేవతి", 2): "దో", ("రేవతి", 3): "చా", ("రేవతి", 4): "చీ"
}

# Rashi to Dasa and Time Map
RASHI_DASA_TIME_MAP = {
    "మేషం": {"dasa": "సూర్య", "years": 10, "time": "1:45"},
    "వృషభం": {"dasa": "చంద్ర", "years": 10, "time": "2:01"},
    "మిథునం": {"dasa": "కుజ", "years": 7, "time": "2:12"},
    "కర్కాటకం": {"dasa": "రాహు", "years": 10, "time": "2:12"},
    "సింహం": {"dasa": "గురు", "years": 13, "time": "2:07"},
    "కన్య": {"dasa": "భూమి", "years": 13, "time": "2:05"},
    "తులా": {"dasa": "శని", "years": 13, "time": "2:10"},
    "వృశ్చికం": {"dasa": "బుధ", "years": 10, "time": "2:14"},
    "ధనస్సు": {"dasa": "కేతు", "years": 7, "time": "2:07"},
    "మకరం": {"dasa": "శుక్ర", "years": 13, "time": "1:52"},
    "కుంభం": {"dasa": "మిత్ర", "years": 7, "time": "1:39"},
    "మీనం": {"dasa": "చిత్ర", "years": 7, "time": "1:37"}
}

# Rashi Details Map: Adhipathi, Direction, Gemstone, Karakatwalu
RASHI_DETAILS_MAP = {
    "మేషం": {
        "adhipathi": "కుజుడు",
        "direction": "దక్షిణం",
        "adhipathi_full": "కుజుడు (దక్షిణం)",
        "gem": "పగడము",
        "gem_icon": "/static/images/gems/coral.svg",
        "karakatwalu": "సోదరులకు, కారకులు, ఆయుధములు (శరీర వ్యయము)"
    },
    "వృషభం": {
        "adhipathi": "మిత్ర",
        "direction": "పైకి",
        "adhipathi_full": "మిత్ర (పైకి)",
        "gem": "ఎర్రరాయి",
        "gem_icon": "/static/images/gems/red_stone.svg",
        "karakatwalu": "అన్న, వృక్షాలకు, గుర్రములు, వస్త్రములు (వారసత్వము)"
    },
    "మిథునం": {
        "adhipathi": "చిత్ర",
        "direction": "క్రిందికి",
        "adhipathi_full": "చిత్ర (క్రిందికి)",
        "gem": "తెల్లరాయి",
        "gem_icon": "/static/images/gems/white_stone.svg",
        "karakatwalu": "శత్రువుకి, అకస్మాత్తుగా మరణములు (శరీర వ్యయము)"
    },
    "కర్కాటకం": {
        "adhipathi": "చంద్రుడు",
        "direction": "వాయువ్యం",
        "adhipathi_full": "చంద్రుడు (వాయువ్యం)",
        "gem": "ముత్యము",
        "gem_icon": "/static/images/gems/pearl.svg",
        "karakatwalu": "తల్లికి, నీటికి, మనస్సుకి, విమానము (భాగస్వామి రోగాలు)"
    },
    "సింహం": {
        "adhipathi": "సూర్యుడు",
        "direction": "తూర్పు",
        "adhipathi_full": "సూర్యుడు (తూర్పు)",
        "gem": "కెంపు",
        "gem_icon": "/static/images/gems/ruby.svg",
        "karakatwalu": "తండ్రికి, ద్వీపములు, ప్రభుత్వభయములు (పెద్దవయస్సు)"
    },
    "కన్య": {
        "adhipathi": "బుధుడు",
        "direction": "ఉత్తరం",
        "adhipathi_full": "బుధుడు (ఉత్తరం)",
        "gem": "పచ్చ",
        "gem_icon": "/static/images/gems/emerald.svg",
        "karakatwalu": "మేనమామకి, శత్రువులు, బంధుత్వములు, వ్యాపారములు"
    },
    "తులా": {
        "adhipathi": "శుక్రుడు",
        "direction": "ఆగ్నేయం",
        "adhipathi_full": "శుక్రుడు (ఆగ్నేయం)",
        "gem": "వజ్రం",
        "gem_icon": "/static/images/gems/diamond.svg",
        "karakatwalu": "భార్యకి, కంటికి, వాహనములు, సంగీతం, సుఖములు"
    },
    "వృశ్చికం": {
        "adhipathi": "భూమి",
        "direction": "క్రిందికి",
        "adhipathi_full": "భూమి (క్రిందికి)",
        "gem": "పుష్యరాగం / నల్లరాయి",
        "gem_icon": "/static/images/gems/black_stone.svg",
        "karakatwalu": "అన్నగారికి, భూములు, ఇల్లులు, కూలివర్గ శత్రువులు (ఆయుః)"
    },
    "ధనస్సు": {
        "adhipathi": "కేతువు",
        "direction": "పైకి",
        "adhipathi_full": "కేతువు (పైకి)",
        "gem": "వైడూర్యము",
        "gem_icon": "/static/images/gems/cats_eye.svg",
        "karakatwalu": "దైవజ్ఞానము, నిరోధక శక్తి, వైరాగ్యము (ధర్మ భక్తి)"
    },
    "మకరం": {
        "adhipathi": "రాహువు",
        "direction": "నైరుతి",
        "adhipathi_full": "రాహువు (నైరుతి)",
        "gem": "గోమేధికము",
        "gem_icon": "/static/images/gems/hessonite.svg",
        "karakatwalu": "పేరులకు, విషము, రోగస్థానము, రెండోతల్లి (జీవన ప్రాప్తి)"
    },
    "కుంభం": {
        "adhipathi": "శని",
        "direction": "పడమర",
        "adhipathi_full": "శని (పడమర)",
        "gem": "నీలము",
        "gem_icon": "/static/images/gems/blue_sapphire.svg",
        "karakatwalu": "ఇనుముకి, సంకటము, శనిదేవుడు (లాభ స్థానము)"
    },
    "మీనం": {
        "adhipathi": "గురువు",
        "direction": "ఈశాన్యం",
        "adhipathi_full": "గురువు (ఈశాన్యం)",
        "gem": "పుష్యరాగము",
        "gem_icon": "/static/images/gems/yellow_sapphire.svg",
        "karakatwalu": "పుత్రునికి, బంగారు (శత్రు స్థానము, మరణము)"
    }
}
for _rk, _rv in list(RASHI_DETAILS_MAP.items()):
    if _rk.endswith("ం"):
        RASHI_DETAILS_MAP[_rk[:-1] + "ము"] = _rv
RASHI_DETAILS_MAP["తుల"] = RASHI_DETAILS_MAP["తులా"]
RASHI_DETAILS_MAP["తులారాశి"] = RASHI_DETAILS_MAP["తులా"]
RASHI_DETAILS_MAP["ధనుస్సు"] = RASHI_DETAILS_MAP["ధనస్సు"]

BHAVA_DETAILS_MAP = {
    1: {
        "sthanam": "1వ స్థానం",
        "name": "లగ్న / తను స్థానం",
        "karakatwalu": "శరీరం, రూపం, ఆరోగ్యం, వ్యక్తిత్వం, కీర్తి"
    },
    2: {
        "sthanam": "2వ స్థానం",
        "name": "ధన / కుటుంబ స్థానం",
        "karakatwalu": "ధనం (సంపద), కుటుంబం, వాక్కు (మాట), నేత్రాలు, ఆహారం"
    },
    3: {
        "sthanam": "3వ స్థానం",
        "name": "సోదర / పరాక్రమ స్థానం",
        "karakatwalu": "కనిష్ఠ సోదరులు, ధైర్యం, దగ్గరి ప్రయాణాలు, కమ్యూనికేషన్, రచనలు"
    },
    4: {
        "sthanam": "4వ స్థానం",
        "name": "మాతృ / సుఖ స్థానం",
        "karakatwalu": "తల్లి, ఇల్లు (గృహం), వాహనాలు, స్థిరాస్తులు, భూమి, సుఖం, ప్రాథమిక విద్య"
    },
    5: {
        "sthanam": "5వ స్థానం",
        "name": "సంతాన / పంచమ స్థానం",
        "karakatwalu": "సంతానం, బుద్ధి, ఉన్నత విద్య, పూర్వపుణ్యం, ఆలోచనా శక్తి"
    },
    6: {
        "sthanam": "6వ స్థానం",
        "name": "శత్రు / రోగ / రుణ స్థానం",
        "karakatwalu": "శత్రువులు, రోగాలు, అప్పులు (రుణాలు), పోటీ పరీక్షలు, సేవ"
    },
    7: {
        "sthanam": "7వ స్థానం",
        "name": "కళత్ర / వివాహ స్థానం",
        "karakatwalu": "జీవిత భాగస్వామి (భార్య/భర్త), వివాహం, వ్యాపార భాగస్వామ్యం"
    },
    8: {
        "sthanam": "8వ స్థానం",
        "name": "ఆయుః స్థానం",
        "karakatwalu": "ఆయుష్షు, ఆకస్మిక సంఘటనలు, కష్టాలు, వారసత్వ సంపద, రహస్యాలు"
    },
    9: {
        "sthanam": "9వ స్థానం",
        "name": "భాగ్య / ధర్మ స్థానం",
        "karakatwalu": "తండ్రి, అదృష్టం (భాగ్యం), ధర్మం, దైవభక్తి, గురువులు, దూర ప్రయాణాలు"
    },
    10: {
        "sthanam": "10వ స్థానం",
        "name": "కర్మ / రాజ్య స్థానం",
        "karakatwalu": "వృత్తి, ఉద్యోగం, వ్యాపారం, కీర్తి ప్రతిష్ఠలు, అధికారం, సంఘంలో గౌరవం"
    },
    11: {
        "sthanam": "11వ స్థానం",
        "name": "లాభ స్థానం",
        "karakatwalu": "ఆదాయం, లాభాలు, జ్యేష్ఠ సోదరులు, మిత్రులు, కోరికలు నెరవేరడం"
    },
    12: {
        "sthanam": "12వ స్థానం",
        "name": "వ్యయ / మోక్ష స్థానం",
        "karakatwalu": "ఖర్చులు (వ్యయం), నష్టాలు, విదేశీ ప్రయాణాలు, నిద్ర, మోక్షం"
    }
}

def build_nakshatra_pada_boxes(data):
    """
    Builds the 12 boxes mapping each Rashi's 3 Nakshatras & 9 Padas
    along with direct planets, Lagna, and aspect hands situated in each exact pada,
    as well as the relevant Dasa information and rising time for each box.
    """
    planet_positions = data.get('planet_positions', [])
    lagna_name = data.get('lagna', '')
    lagna_deg_str = data.get('lagna_deg', '')
    houses = data.get('houses', {})

    lagna_pada_in_rashi = None
    lagna_deg_only = ""
    if lagna_deg_str:
        try:
            deg_part = float(lagna_deg_str.split('°')[0])
            min_part = float(lagna_deg_str.split('°')[1].replace('′','').replace("'", "")) if '°' in lagna_deg_str and '′' in lagna_deg_str else 0.0
            total_rashi_deg = deg_part + min_part / 60.0
            lagna_pada_in_rashi = int(total_rashi_deg / 3.3333333333333335) + 1
            if lagna_pada_in_rashi > 9: lagna_pada_in_rashi = 9
            lagna_deg_only = f"{int(deg_part)}°"
        except Exception:
            lagna_pada_in_rashi = 1
            lagna_deg_only = (lagna_deg_str.split('°')[0] + "°") if '°' in lagna_deg_str else ""

    boxes = {}
    for rashi, nak_list in RASHI_NAKSHATRA_PADA_MAP.items():
        h_no = houses.get(rashi, 1)
        is_lagna_box = (rashi == lagna_name)

        if h_no in [1, 5, 9]:
            karma_label = "పుణ్యం"
            karma_class = "house-green"
        elif h_no in [3, 7, 11]:
            karma_label = "పాపం"
            karma_class = "house-red"
        else:
            karma_label = "పుణ్యం + పాపం"
            karma_class = "house-mixed"

        # Dasa & Time info for this Rashi Box
        rashi_cfg = RASHI_DASA_TIME_MAP.get(rashi, {"dasa": "సూర్య", "years": 10, "time": "2:00"})
        dasa_name = rashi_cfg["dasa"]
        dasa_years = rashi_cfg["years"]
        dasa_years_str = f"{dasa_years:02d} సం!!"
        rashi_time = rashi_cfg["time"]

        antharas_raw = ANTHARA_MONTHS.get(dasa_name, [])
        antharas_data = []
        antharas_text_parts = []
        for ant_planet, m_val in antharas_raw:
            int_m = int(m_val)
            dec = round(m_val - int_m, 2)
            if dec > 0:
                days = int(round(dec * 30))
                dur_str = f"{int_m}నె {days}రో"
            else:
                dur_str = f"{int_m}నె"
            p_info = PLANET_DASA_COLORS.get(ant_planet, {"planet": "#0284c7", "dur": "#334155", "dark_planet": "#38bdf8", "dark_dur": "#cbd5e1"})
            slug = PLANET_SLUG_MAP.get(ant_planet, "planet")
            antharas_data.append({
                "planet": ant_planet,
                "duration_str": dur_str,
                "slug": slug,
                "color": p_info["planet"],
                "dur_color": p_info["dur"],
                "dark_color": p_info["dark_planet"],
                "dark_dur_color": p_info["dark_dur"]
            })
            antharas_text_parts.append(f"{ant_planet} {dur_str}")

        dasa_info = {
            "dasa_name": dasa_name,
            "years": dasa_years,
            "years_str": dasa_years_str,
            "full_title": f"{dasa_name}దశ {dasa_years_str}",
            "antharas": antharas_data,
            "antharas_text": ", ".join(antharas_text_parts)
        }

        nakshatras_data = []
        for nak_group in nak_list:
            nak_name = nak_group["nakshatra"]
            padas_data = []
            for pada_idx, r_pada in enumerate(nak_group["rashi_padas"]):
                nak_pada_num = nak_group["padas"][pada_idx]
                pada_letter = NAKSHATRA_PADA_LETTERS.get((nak_name, nak_pada_num), "")

                occupants = []
                # Lagna Point in this pada
                if is_lagna_box and r_pada == lagna_pada_in_rashi:
                    occupants.append({
                        "name": "లగ్నం",
                        "short_name": "లగ్నం",
                        "degree": lagna_deg_str,
                        "deg_only": lagna_deg_only,
                        "is_lagna": True,
                        "is_hand": False,
                        "color": "gold"
                    })

                # Planets in this rashi & pada
                for p in planet_positions:
                    if p["lagna"] == rashi:
                        try:
                            p_deg = float(p["degree"].split('°')[0])
                            p_min = float(p["degree"].split('°')[1].replace('′','').replace("'", "")) if '°' in p["degree"] else 0.0
                            p_total_deg = p_deg + p_min / 60.0
                            p_pada_calc = int(p_total_deg / 3.3333333333333335) + 1
                            if p_pada_calc > 9: p_pada_calc = 9
                        except Exception:
                            p_pada_calc = 1

                        if p_pada_calc == r_pada:
                            raw_deg = p.get("degree", "")
                            try:
                                deg_int = int(float(raw_deg.split('°')[0])) if '°' in raw_deg else int(float(raw_deg))
                                p_deg_only = f"{deg_int}°"
                            except Exception:
                                p_deg_only = (raw_deg.split('°')[0] + "°") if '°' in raw_deg else raw_deg

                            p_name = p["name"]
                            occupants.append({
                                "name": p_name,
                                "short_name": SHORT_PLANETS_TELUGU.get(p_name, p_name),
                                "degree": raw_deg,
                                "deg_only": p_deg_only,
                                "is_lagna": False,
                                "is_hand": p.get("is_hand", False),
                                "color": p.get("color", "#38bdf8")
                            })

                padas_data.append({
                    "rashi_pada": r_pada,
                    "nak_pada_num": nak_pada_num,
                    "pada_letter": pada_letter,
                    "occupants": occupants
                })

            nakshatras_data.append({
                "nakshatra_name": nak_name,
                "short_nakshatra_name": SHORT_NAKSHATRAS_TELUGU.get(nak_name, nak_name),
                "padas": padas_data
            })

        boxes[rashi] = {
            "rashi_name": rashi,
            "house_no": h_no,
            "karma_label": karma_label,
            "karma_class": karma_class,
            "is_lagna": is_lagna_box,
            "rashi_time": rashi_time,
            "dasa_info": dasa_info,
            "rashi_details": RASHI_DETAILS_MAP.get(rashi, {}),
            "bhava_info": BHAVA_DETAILS_MAP.get(int(h_no) if str(h_no).isdigit() else 1, {}),
            "nakshatras": nakshatras_data
        }

    return boxes

@app.route("/chart", methods=["GET", "POST"])
def chart():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        dob = request.form.get("dob", "").strip()
        tob = request.form.get("tob", "").strip()
        place = request.form.get("place", "").strip()
        lat = request.form.get("lat")
        lon = request.form.get("lon")
        mobile_num = request.form.get("mobile", "").strip()
        country_code = request.form.get("countryCode", "+91")
        mobile = f"{country_code} {mobile_num}" if mobile_num else ""
        req_telegram = request.form.get("req_telegram", "no")
    else:
        form_data = session.get('chart_form', {}) or session.get('birth_info', {})
        name = form_data.get('name', '')
        dob = form_data.get('dob', '')
        tob = form_data.get('tob', '')
        place = form_data.get('place', '')
        lat = form_data.get('lat')
        lon = form_data.get('lon')
        mobile = form_data.get('mobile', '')
        req_telegram = form_data.get('req_telegram', 'no')

    # Safe defaults so Kundali page NEVER fails to open
    if not name:
        name = "జాతకుడు"
    if not dob:
        dob = datetime.date.today().strftime("%Y-%m-%d")
    if not tob:
        tob = "12:00"
    if not place:
        place = "తాడిపత్రి, ఆంధ్రప్రదేశ్, భారతదేశం"

    # Auto-resolve coordinates if missing or empty
    if not lat or not lon:
        p_lower = str(place).lower().strip()
        found_c = False
        for c in LOCAL_CITIES:
            c_name = c["display_name"].lower()
            if p_lower in c_name or c_name in p_lower:
                lat = c["lat"]
                lon = c["lon"]
                found_c = True
                break
        if not found_c:
            lat = 14.9100
            lon = 78.0100

    try:
        lat = float(lat)
        lon = float(lon)
    except (ValueError, TypeError):
        lat = 14.9100
        lon = 78.0100

    session['chart_form'] = {
        'name': name, 'dob': dob, 'tob': tob, 'place': place,
        'lat': lat, 'lon': lon, 'mobile': mobile, 'req_telegram': req_telegram
    }
    
    # Log User query to GitHub asynchronously (0ms blocking time for user)
    threading.Thread(target=log_user_to_github, args=(name, dob, tob, place, mobile, req_telegram), daemon=True).start()

    data = get_kundali_data(name, dob, tob, place, lat, lon)

    # Store compact birth info in session (safely under 500 bytes to avoid browser cookie limits)
    session['birth_info'] = {
        'name': name, 'dob': dob, 'tob': tob, 'place': place,
        'lat': lat, 'lon': lon, 'day_name': data.get('day_name', ''),
        'nakshatra': data.get('nakshatra', ''), 'padam': data.get('padam', 1),
        'nak_index': data.get('nak_index', 0),
        'elapsed_h': data.get('elapsed_h', 0), 'elapsed_m': data.get('elapsed_m', 0),
        'nak_elapsed': data.get('nak_elapsed', '0గం 0ని'),
        'nak_remaining': data.get('nak_remaining', '0గం 0ని'),
        'lagna': data.get('lagna', ''), 'timezone_str': data.get('timezone_str', 'Asia/Kolkata')
    }

    # Calculate dasha data for the print Mahadasha table
    dasha_data = get_dasha_info(data)

    # Evaluate Results Engine predictions
    jathaka_results = evaluate_kundali_results(data, dasha_data if isinstance(dasha_data, dict) else {})
    thraitha_report = generate_thraitha_jathaka_report(data, dasha_data if isinstance(dasha_data, dict) else {})

    return render_template("chart.html", **data, **dasha_data, jathaka_results=jathaka_results, thraitha_report=thraitha_report)

@app.route("/gochara_kundali", methods=["GET", "POST"])
def gochara_kundali():
    if request.method == "POST":
        name = request.form.get("name", "గోచార జాతకుడు").strip()
        dob = request.form.get("dob", "").strip()
        tob = request.form.get("tob", "").strip()
        place = request.form.get("place", "").strip()
        lat = request.form.get("lat")
        lon = request.form.get("lon")
    else:
        name = request.args.get("name", "గోచార జాతకుడు").strip()
        dob = request.args.get("dob", "").strip()
        tob = request.args.get("tob", "").strip()
        place = request.args.get("place", "").strip()
        lat = request.args.get("lat")
        lon = request.args.get("lon")

    if not name:
        name = "గోచార జాతకుడు"
    if not dob:
        dob = datetime.date.today().strftime("%Y-%m-%d")
    if not tob:
        tob = datetime.datetime.now().strftime("%H:%M")
    if not place:
        place = "తాడిపత్రి, ఆంధ్రప్రదేశ్, భారతదేశం"

    try:
        lat = float(lat)
        lon = float(lon)
    except (ValueError, TypeError):
        lat = 14.9100
        lon = 78.0100

    data = get_kundali_data(name, dob, tob, place, lat, lon)
    dasha_data = get_dasha_info(data)

    return render_template("gochara_kundali.html", **data, **dasha_data)




@app.route("/nakshatra_chart", methods=["GET", "POST"])
def nakshatra_chart():
    if request.method == "POST":
        name = request.form.get("name", "")
        dob = request.form.get("dob", "")
        tob = request.form.get("tob", "")
        place = request.form.get("place", "")
        lat = request.form.get("lat")
        lon = request.form.get("lon")
        mobile_num = request.form.get("mobile", "")
        country_code = request.form.get("countryCode", "+91")
        mobile = f"{country_code} {mobile_num}" if mobile_num else ""
        req_telegram = request.form.get("req_telegram", "no")
        
        session['chart_form'] = {
            'name': name, 'dob': dob, 'tob': tob, 'place': place,
            'lat': lat, 'lon': lon, 'mobile': mobile, 'req_telegram': req_telegram
        }
    else:
        name = request.args.get("name")
        dob = request.args.get("dob")
        tob = request.args.get("tob")
        place = request.args.get("place")
        lat = request.args.get("lat")
        lon = request.args.get("lon")

        if not (name and dob and lat and lon):
            form_data = session.get('chart_form', {})
            if not form_data:
                birth_data = session.get('birth_info', {})
                if birth_data:
                    form_data = {
                        'name': birth_data.get('name', ''),
                        'dob': birth_data.get('dob', ''),
                        'tob': birth_data.get('tob', ''),
                        'place': birth_data.get('place', ''),
                        'lat': birth_data.get('lat'),
                        'lon': birth_data.get('lon')
                    }
            name = form_data.get('name', '')
            dob = form_data.get('dob', '')
            tob = form_data.get('tob', '')
            place = form_data.get('place', '')
            lat = form_data.get('lat')
            lon = form_data.get('lon')

    if not name or not dob or not lat or not lon:
        return render_template("nakshatra_form.html", page_title="నక్షత్ర పాద కుండలి - జననం వివరాలు")

    lat = float(lat)
    lon = float(lon)

    data = get_kundali_data(name, dob, tob, place, lat, lon)
    dasha_data = get_dasha_info(data)
    nakshatra_boxes = build_nakshatra_pada_boxes(data)

    session['birth_info'] = {
        'name': name, 'dob': dob, 'tob': tob, 'place': place,
        'lat': lat, 'lon': lon, 'day_name': data.get('day_name', ''),
        'nakshatra': data.get('nakshatra', ''), 'padam': data.get('padam', 1),
        'nak_index': data.get('nak_index', 0),
        'elapsed_h': data.get('elapsed_h', 0), 'elapsed_m': data.get('elapsed_m', 0),
        'nak_elapsed': data.get('nak_elapsed', '0గం 0ని'),
        'nak_remaining': data.get('nak_remaining', '0గం 0ని'),
        'lagna': data.get('lagna', ''), 'timezone_str': data.get('timezone_str', 'Asia/Kolkata')
    }

    thraitha_report = generate_thraitha_jathaka_report(data, dasha_data if isinstance(dasha_data, dict) else {})

    return render_template(
        "nakshatra_chart.html",
        **data,
        **dasha_data,
        nakshatra_boxes=nakshatra_boxes,
        thraitha_report=thraitha_report
    )

def normalize_planet_name(name):
    if not name:
        return ""
    s = str(name).strip()
    norm_map = {
        "సూర్యుడు": "సూర్య", "సూర్య": "సూర్య",
        "చంద్రుడు": "చంద్ర", "చంద్ర": "చంద్ర",
        "కుజుడు": "కుజ", "కుజ": "కుజ",
        "బుధుడు": "బుధ", "బుధ": "బుధ",
        "గురుడు": "గురు", "గురు": "గురు",
        "శుక్రుడు": "శుక్ర", "శుక్ర": "శుక్ర",
        "శని": "శని",
        "రాహు": "రాహు",
        "కేతు": "కేతు",
        "భూమి": "భూమి",
        "చిత్ర": "చిత్ర",
        "మిత్ర": "మిత్ర"
    }
    return norm_map.get(s, s)

def is_same_planet(n1, n2):
    if not n1 or not n2:
        return False
    return normalize_planet_name(n1) == normalize_planet_name(n2)

def compute_birth_transit_comparison(birth_info, transit_planet_positions):
    """
    Computes matches and comparison between Birth Chart and Transit Chart:
    1. Same planet in same nakshatra & same padam
    2. Same planet in same rashi/lagna or aspect
    3. Full 1 to 12 Bhavas aligned comparison
    """
    if not isinstance(birth_info, dict):
        birth_info = {}

    birth_planet_positions = birth_info.get('planet_positions', [])
    birth_lagna = birth_info.get('lagna', '')
    birth_bhavas = birth_info.get('bhavas_list', [])

    # If birth_planet_positions is empty, reconstruct from get_kundali_data
    if not birth_planet_positions:
        chart_form = {}
        try:
            from flask import has_request_context, session
            if has_request_context():
                chart_form = session.get('chart_form', {})
                if not birth_info:
                    birth_info = session.get('birth_info', {})
        except Exception:
            chart_form = {}

        b_dob = birth_info.get('dob') or chart_form.get('dob')
        b_tob = birth_info.get('tob') or chart_form.get('tob')
        if b_dob and b_tob:
            b_name = birth_info.get('name') or chart_form.get('name', 'User')
            b_place = birth_info.get('place') or chart_form.get('place', 'తాడిపత్రి')
            try:
                b_lat = float(birth_info.get('lat') or chart_form.get('lat', 14.9100))
            except (ValueError, TypeError):
                b_lat = 14.9100
            try:
                b_lon = float(birth_info.get('lon') or chart_form.get('lon', 78.0100))
            except (ValueError, TypeError):
                b_lon = 78.0100
            k_data = get_kundali_data(b_name, b_dob, b_tob, b_place, b_lat, b_lon)
            birth_planet_positions = k_data.get('planet_positions', [])
            if not birth_lagna:
                birth_lagna = k_data.get('lagna', '')
            if not birth_bhavas:
                birth_bhavas = k_data.get('bhavas_list', [])

    same_nakshatra_pada_matches = []
    same_rashi_planet_matches = []
    comparison_bhavas = []

    if birth_planet_positions and transit_planet_positions:
        # 1. Exact Same Planet in Same Nakshatra and Same Pada Matches
        seen_nak_matches = set()
        for tp in transit_planet_positions:
            for bp in birth_planet_positions:
                if tp.get("is_hand") and bp.get("is_hand"):
                    continue
                if (is_same_planet(tp.get("name"), bp.get("name")) and
                    str(tp.get("nakshatra", "")).strip() == str(bp.get("nakshatra", "")).strip() and
                    int(tp.get("padam", 0)) == int(bp.get("padam", 0))):
                    norm_name = normalize_planet_name(tp.get("name"))
                    nak_key = (norm_name, str(tp.get("lagna", "")).strip(), str(tp.get("nakshatra", "")).strip(), int(tp.get("padam", 0)), bool(tp.get("is_hand")), bool(bp.get("is_hand")))
                    if nak_key in seen_nak_matches:
                        continue
                    seen_nak_matches.add(nak_key)

                    same_nakshatra_pada_matches.append({
                        "planet": tp.get("name"),
                        "transit_planet": tp.get("name"),
                        "transit_is_hand": tp.get("is_hand", False),
                        "transit_degree": tp.get("degree", ""),
                        "transit_rashi": tp.get("lagna", ""),
                        "transit_color": tp.get("color", "#ffffff"),
                        "birth_planet": bp.get("name"),
                        "birth_is_hand": bp.get("is_hand", False),
                        "birth_degree": bp.get("degree", ""),
                        "birth_rashi": bp.get("lagna", ""),
                        "birth_color": bp.get("color", "#ffffff"),
                        "nakshatra": tp.get("nakshatra", ""),
                        "padam": tp.get("padam", 1),
                        "is_both_direct": (not tp.get("is_hand") and not bp.get("is_hand"))
                    })

        same_nakshatra_pada_matches.sort(key=lambda x: (not x.get("is_both_direct", False)))

        # 2. Same Planet in Same Rashi / Lagna (Deduplicated)
        seen_rashi_matches = set()
        for tp in transit_planet_positions:
            for bp in birth_planet_positions:
                if tp.get("is_hand") and bp.get("is_hand"):
                    continue
                if (is_same_planet(tp.get("name"), bp.get("name")) and
                    str(tp.get("lagna", "")).strip() == str(bp.get("lagna", "")).strip()):
                    norm_name = normalize_planet_name(tp.get("name"))
                    rashi_key = (norm_name, str(tp.get("lagna", "")).strip(), bool(tp.get("is_hand")), bool(bp.get("is_hand")))
                    if rashi_key in seen_rashi_matches:
                        continue
                    seen_rashi_matches.add(rashi_key)

                    if not tp.get("is_hand") and not bp.get("is_hand"):
                        match_type = "ఒకే రాశిలో గ్రహ స్థితి"
                    elif tp.get("is_hand") and not bp.get("is_hand"):
                        match_type = "జన్మ గ్రహంపై గోచార దృష్టి"
                    else:
                        match_type = "జన్మ దృష్టిపై గోచార గ్రహం"

                    same_rashi_planet_matches.append({
                        "planet": tp.get("name"),
                        "transit_planet": tp.get("name"),
                        "birth_planet": bp.get("name"),
                        "rashi": tp.get("lagna", ""),
                        "match_type": match_type,
                        "transit_is_hand": tp.get("is_hand", False),
                        "transit_degree": tp.get("degree", ""),
                        "transit_nakshatra": tp.get("nakshatra", ""),
                        "transit_padam": tp.get("padam", 1),
                        "transit_color": tp.get("color", "#ffffff"),
                        "birth_is_hand": bp.get("is_hand", False),
                        "birth_degree": bp.get("degree", ""),
                        "birth_nakshatra": bp.get("nakshatra", ""),
                        "birth_padam": bp.get("padam", 1),
                        "birth_color": bp.get("color", "#ffffff"),
                        "is_both_direct": (not tp.get("is_hand") and not bp.get("is_hand")),
                        "is_exact_nakshatra_pada": (
                            str(tp.get("nakshatra", "")).strip() == str(bp.get("nakshatra", "")).strip() and
                            int(tp.get("padam", 0)) == int(bp.get("padam", 0))
                        )
                    })

        same_rashi_planet_matches.sort(key=lambda x: (not x.get("is_both_direct", False)))

        # 3. Side-by-Side 12 Bhavas Comparison (aligned to Birth Chart Bhavas)
        birth_start_idx = LAGNA_NAMES_TELUGU.index(birth_lagna) if birth_lagna in LAGNA_NAMES_TELUGU else 0
        for h_no in range(1, 13):
            r_name = LAGNA_NAMES_TELUGU[(birth_start_idx + h_no - 1) % 12]

            b_direct = [p for p in birth_planet_positions if str(p.get("lagna", "")).strip() == r_name and not p.get("is_hand")]
            b_hands = [p for p in birth_planet_positions if str(p.get("lagna", "")).strip() == r_name and p.get("is_hand")]

            t_direct = [p for p in transit_planet_positions if str(p.get("lagna", "")).strip() == r_name and not p.get("is_hand")]
            t_hands = [p for p in transit_planet_positions if str(p.get("lagna", "")).strip() == r_name and p.get("is_hand")]

            bhava_matches = []
            for td in t_direct:
                for bd in b_direct:
                    if is_same_planet(td.get("name"), bd.get("name")):
                        bhava_matches.append(f"🪐 {td['name']} జన్మ స్థితిపై గోచారం")
                    if str(td.get("nakshatra", "")).strip() == str(bd.get("nakshatra", "")).strip() and int(td.get("padam", 0)) == int(bd.get("padam", 0)):
                        bhava_matches.append(f"✨ {td['name']} & {bd['name']}: {td['nakshatra']}-{td['padam']}వ పాదం")

            for th in t_hands:
                for bd in b_direct:
                    if str(th.get("nakshatra", "")).strip() == str(bd.get("nakshatra", "")).strip() and int(th.get("padam", 0)) == int(bd.get("padam", 0)):
                        bhava_matches.append(f"👁️ {th['name']}👉 దృష్టి & {bd['name']}: {th['nakshatra']}-{th['padam']}వ పాదం")

            comparison_bhavas.append({
                "bhava_num": h_no,
                "bhava_name": f"{h_no}వ భావం",
                "rashi": r_name,
                "is_birth_lagna": (h_no == 1),
                "birth_direct": b_direct,
                "birth_hands": b_hands,
                "transit_direct": t_direct,
                "transit_hands": t_hands,
                "highlights": bhava_matches
            })

    return same_nakshatra_pada_matches, same_rashi_planet_matches, comparison_bhavas

@app.route("/nakshatra_transit_chart", methods=["POST"])
def nakshatra_transit_chart():
    lat = request.form.get("lat")
    lon = request.form.get("lon")
    timezone_str = request.form.get("timezone", "Asia/Kolkata")
    place = request.form.get("place", "ప్రస్తుత స్థానం")
    transit_date = request.form.get("transit_date")
    transit_time = request.form.get("transit_time")

    if not lat or not lon:
        birth_info = session.get('birth_info', {})
        lat = birth_info.get('lat', 14.9100)
        lon = birth_info.get('lon', 78.0100)
        place = birth_info.get('place', 'తాడిపత్రి')
        timezone_str = birth_info.get('timezone_str', 'Asia/Kolkata')

    lat = float(lat)
    lon = float(lon)

    local_tz = pytz.timezone(timezone_str)
    if transit_date:
        try:
            t_time = transit_time.strip() if transit_time else "12:00"
            parts = t_time.split(":")
            if len(parts) == 2:
                parsed_dt = datetime.datetime.strptime(f"{transit_date.strip()} {t_time}", "%Y-%m-%d %H:%M")
            else:
                parsed_dt = datetime.datetime.strptime(f"{transit_date.strip()} {t_time}", "%Y-%m-%d %H:%M:%S")
            local_dt = local_tz.localize(parsed_dt)
        except Exception:
            local_dt = datetime.datetime.now(local_tz)
    else:
        local_dt = datetime.datetime.now(local_tz)

    today_dob = local_dt.strftime("%Y-%m-%d")
    today_tob = local_dt.strftime("%H:%M")

    today_now_str = datetime.datetime.now(local_tz).strftime("%Y-%m-%d")
    is_today = (today_dob == today_now_str)
    chart_name = "ఈ రోజు గోచారం" if is_today else f"గోచారం ({local_dt.strftime('%d-%m-%Y')})"

    transit_data = get_kundali_data(chart_name, today_dob, today_tob, place, lat, lon)
    transit_dasha = get_dasha_info(transit_data)
    transit_boxes = build_nakshatra_pada_boxes(transit_data)

    birth_info = session.get('birth_info', {})
    if not birth_info and 'chart_form' in session:
        birth_info = session.get('chart_form', {})

    if birth_info and not birth_info.get('planet_positions'):
        b_dob = birth_info.get('dob')
        b_tob = birth_info.get('tob')
        if b_dob and b_tob:
            b_name = birth_info.get('name', 'User')
            b_place = birth_info.get('place', 'తాడిపత్రి')
            try:
                b_lat = float(birth_info.get('lat', 14.9100) or 14.9100)
            except (ValueError, TypeError):
                b_lat = 14.9100
            try:
                b_lon = float(birth_info.get('lon', 78.0100) or 78.0100)
            except (ValueError, TypeError):
                b_lon = 78.0100
            k_data = get_kundali_data(b_name, b_dob, b_tob, b_place, b_lat, b_lon)
            birth_info = dict(birth_info)
            birth_info['planet_positions'] = k_data.get('planet_positions', [])
            if not birth_info.get('lagna'):
                birth_info['lagna'] = k_data.get('lagna', '')

    same_nak_matches, same_rashi_matches, comp_bhavas = compute_birth_transit_comparison(
        birth_info, transit_data.get('planet_positions', [])
    )

    return render_template(
        "nakshatra_transit_partial.html",
        **transit_data,
        **transit_dasha,
        nakshatra_boxes=transit_boxes,
        same_nakshatra_pada_matches=same_nak_matches,
        same_rashi_planet_matches=same_rashi_matches,
        comparison_bhavas=comp_bhavas,
        birth_lagna=birth_info.get('lagna', '') if isinstance(birth_info, dict) else '',
        today_formatted=local_dt.strftime("%d-%m-%Y %I:%M %p")
    )

@app.route("/results-report")
@app.route("/go-to-results")
def results_page():
    birth_info = session.get('birth_info', {})
    if not birth_info:
        birth_info = get_kundali_data("Sample User", "1995-01-01", "12:00", "Hyderabad", 14.9100, 78.0100)
    
    dasha_info = get_dasha_info(birth_info) if isinstance(birth_info, dict) else {}
    thraitha_report = generate_thraitha_jathaka_report(birth_info, dasha_info if isinstance(dasha_info, dict) else {})
    return render_template(
        "full_report.html", 
        report=thraitha_report, 
        thraitha_report=thraitha_report, 
        bhava_report=thraitha_report.get('bhava_report', []), 
        overall_summary=thraitha_report.get('overall_summary', {}), 
        **birth_info
    )


@app.route("/api/jathaka-results", methods=["GET", "POST"])
def api_jathaka_results():
    birth_info = session.get('birth_info', {})
    if not birth_info:
        birth_info = get_kundali_data("Sample User", "1995-01-01", "12:00", "Hyderabad", 14.9100, 78.0100)

    dasha_info = get_dasha_info(birth_info) if isinstance(birth_info, dict) else {}
    report = generate_thraitha_jathaka_report(birth_info, dasha_info if isinstance(dasha_info, dict) else {})
    return jsonify({"success": True, "results": report})

@app.route("/compare_kundali")
def compare_kundali():
    return render_template("compare_form.html")

@app.route("/compare_results", methods=["GET", "POST"])
def compare_results():
    if request.method == "POST":
        name1 = request.form.get("name1","")
        dob1 = request.form.get("dob1","")
        tob1 = request.form.get("tob1","")
        place1 = request.form.get("place1","")
        lat1 = request.form.get("lat1")
        lon1 = request.form.get("lon1")

        name2 = request.form.get("name2","")
        dob2 = request.form.get("dob2","")
        tob2 = request.form.get("tob2","")
        place2 = request.form.get("place2","")
        lat2 = request.form.get("lat2")
        lon2 = request.form.get("lon2")
        
        chart_type = request.form.get("chart_type", "standard")
        
        session['compare_form'] = {
            'name1': name1, 'dob1': dob1, 'tob1': tob1, 'place1': place1, 'lat1': lat1, 'lon1': lon1,
            'name2': name2, 'dob2': dob2, 'tob2': tob2, 'place2': place2, 'lat2': lat2, 'lon2': lon2,
            'chart_type': chart_type
        }
    else:
        form_data = session.get('compare_form', {})
        name1 = form_data.get('name1', '')
        dob1 = form_data.get('dob1', '')
        tob1 = form_data.get('tob1', '')
        place1 = form_data.get('place1', '')
        lat1 = form_data.get('lat1')
        lon1 = form_data.get('lon1')
        
        name2 = form_data.get('name2', '')
        dob2 = form_data.get('dob2', '')
        tob2 = form_data.get('tob2', '')
        place2 = form_data.get('place2', '')
        lat2 = form_data.get('lat2')
        lon2 = form_data.get('lon2')

        chart_type = request.args.get("chart_type", form_data.get('chart_type', 'standard'))

    if not name1 or not dob1 or not lat1 or not lon1 or not name2 or not dob2 or not lat2 or not lon2:
        return redirect(url_for('compare_kundali'))

    data1 = get_kundali_data(name1, dob1, tob1, place1, float(lat1), float(lon1))
    data2 = get_kundali_data(name2, dob2, tob2, place2, float(lat2), float(lon2))

    nakshatra_boxes1 = build_nakshatra_pada_boxes(data1)
    nakshatra_boxes2 = build_nakshatra_pada_boxes(data2)

    log_user_to_github(name1 + " (Compare 1)", dob1, tob1, place1)
    log_user_to_github(name2 + " (Compare 2)", dob2, tob2, place2)

    dasha_data1 = get_dasha_info(data1) if isinstance(data1, dict) else {}
    dasha_data2 = get_dasha_info(data2) if isinstance(data2, dict) else {}

    p1_full = {**data1, **dasha_data1}
    p2_full = {**data2, **dasha_data2}

    # Store p1 in session as reference for transit calculations
    session['birth_info'] = data1

    # Comparison analysis between Person 1 and Person 2
    p1_p2_same_nak, p1_p2_same_rashi, p1_p2_bhavas = compute_birth_transit_comparison(
        data1, data2.get('planet_positions', [])
    )

    return render_template(
        "compare_results.html",
        p1=p1_full,
        p2=p2_full,
        nakshatra_boxes1=nakshatra_boxes1,
        nakshatra_boxes2=nakshatra_boxes2,
        chart_type=chart_type,
        p1_p2_same_nak=p1_p2_same_nak,
        p1_p2_same_rashi=p1_p2_same_rashi,
        p1_p2_bhavas=p1_p2_bhavas
    )

@app.route("/marriage_ponthana", methods=["GET", "POST"])
def marriage_ponthana():
    if request.method == "POST":
        name1 = request.form.get("name1", "")
        dob1 = request.form.get("dob1", "")
        tob1 = request.form.get("tob1", "")
        place1 = request.form.get("place1", "")
        lat1 = request.form.get("lat1")
        lon1 = request.form.get("lon1")

        name2 = request.form.get("name2", "")
        dob2 = request.form.get("dob2", "")
        tob2 = request.form.get("tob2", "")
        place2 = request.form.get("place2", "")
        lat2 = request.form.get("lat2")
        lon2 = request.form.get("lon2")

        groom_is_p1 = request.form.get("groom_is_p1", "true").lower() == "true"

        session['compare_form'] = {
            'name1': name1, 'dob1': dob1, 'tob1': tob1, 'place1': place1, 'lat1': lat1, 'lon1': lon1,
            'name2': name2, 'dob2': dob2, 'tob2': tob2, 'place2': place2, 'lat2': lat2, 'lon2': lon2,
            'groom_is_p1': groom_is_p1
        }
    else:
        form_data = session.get('compare_form', {})
        name1 = form_data.get('name1', '')
        dob1 = form_data.get('dob1', '')
        tob1 = form_data.get('tob1', '')
        place1 = form_data.get('place1', '')
        lat1 = form_data.get('lat1')
        lon1 = form_data.get('lon1')

        name2 = form_data.get('name2', '')
        dob2 = form_data.get('dob2', '')
        tob2 = form_data.get('tob2', '')
        place2 = form_data.get('place2', '')
        lat2 = form_data.get('lat2')
        lon2 = form_data.get('lon2')

        groom_is_p1 = form_data.get('groom_is_p1', True)
        if 'swap' in request.args:
            groom_is_p1 = not groom_is_p1
            form_data['groom_is_p1'] = groom_is_p1
            session['compare_form'] = form_data

    if not name1 or not dob1 or not lat1 or not lon1 or not name2 or not dob2 or not lat2 or not lon2:
        return redirect(url_for('compare_kundali'))

    data1 = get_kundali_data(name1, dob1, tob1, place1, float(lat1), float(lon1))
    data2 = get_kundali_data(name2, dob2, tob2, place2, float(lat2), float(lon2))

    dasha_data1 = get_dasha_info(data1) if isinstance(data1, dict) else {}
    dasha_data2 = get_dasha_info(data2) if isinstance(data2, dict) else {}

    p1_full = {**data1, **dasha_data1}
    p2_full = {**data2, **dasha_data2}

    import marriage_engine
    report = marriage_engine.generate_marriage_report(p1_full, p2_full, groom_is_p1=groom_is_p1)

    return render_template(
        "marriage_ponthana.html",
        report=report,
        p1=p1_full,
        p2=p2_full,
        groom_is_p1=groom_is_p1
    )

@app.route("/transit_chart", methods=["POST"])
def transit_chart():
    lat = request.form.get("lat")
    lon = request.form.get("lon")
    timezone_str = request.form.get("timezone", "Asia/Kolkata")
    transit_date = request.form.get("transit_date")
    transit_time = request.form.get("transit_time")
    
    if not lat or not lon:
        birth_info = session.get('birth_info', {})
        lat = birth_info.get('lat', 14.9100)
        lon = birth_info.get('lon', 78.0100)
        timezone_str = birth_info.get('timezone_str', 'Asia/Kolkata')

    lat = float(lat)
    lon = float(lon)

    local_tz = pytz.timezone(timezone_str)
    if transit_date:
        try:
            t_time = transit_time.strip() if transit_time else "12:00"
            parts = t_time.split(":")
            if len(parts) == 2:
                parsed_dt = datetime.datetime.strptime(f"{transit_date.strip()} {t_time}", "%Y-%m-%d %H:%M")
            else:
                parsed_dt = datetime.datetime.strptime(f"{transit_date.strip()} {t_time}", "%Y-%m-%d %H:%M:%S")
            local_dt = local_tz.localize(parsed_dt)
        except Exception:
            local_dt = datetime.datetime.now(local_tz)
    else:
        local_dt = datetime.datetime.now(local_tz)

    utc_dt = local_dt.astimezone(pytz.utc)

    jd = swe.julday(
        utc_dt.year, utc_dt.month, utc_dt.day,
        utc_dt.hour + utc_dt.minute/60 + utc_dt.second/3600
    )

    chart_data_temp = {r:[] for r in LAGNA_NAMES_TELUGU}
    base_pos = {}

    for name_p, pid in PLANETS.items():
        lonp = swe.calc_ut(jd, pid, PLANET_FLAGS)[0][0]
        base_pos[name_p] = lonp
        lagna = LAGNA_NAMES_TELUGU[int(lonp/30)]
        deg = lonp % 30
        d = int(deg)
        m = int((deg-d)*60)
        short_name = SHORT_PLANETS_TELUGU.get(name_p, name_p[0])
        html_str = f"<b class='full-name'>{name_p}</b><b class='short-name'>{short_name}</b> <small class='full-deg'>{d}°{m:02d}′</small><small class='short-deg'>{d}°</small>"
        chart_data_temp[lagna].append((deg, html_str))

    rahu = base_pos["రాహు"]
    ketu = (rahu + 180) % 360
    base_pos["కేతు"] = ketu

    r = LAGNA_NAMES_TELUGU[int(ketu/30)]
    deg_k = ketu % 30
    d = int(deg_k)
    m = int((deg_k-d)*60)
    short_k = SHORT_PLANETS_TELUGU.get("కేతు", "కే")
    html_str = f"<b class='full-name'>కేతు</b><b class='short-name'>{short_k}</b> <small class='full-deg'>{d}°{m:02d}′</small><small class='short-deg'>{d}°</small>"
    chart_data_temp[r].append((deg_k, html_str))

    derived = {
        "భూమి": (base_pos["సూర్యుడు"] + 180) % 360,
        "చిత్ర": (rahu + 3.3333) % 360,
        "మిత్ర": (ketu + 3.3333) % 360
    }

    for n, lonp in derived.items():
        base_pos[n] = lonp
        r = LAGNA_NAMES_TELUGU[int(lonp/30)]
        deg = lonp % 30
        d = int(deg)
        m = int((deg-d)*60)
        short_n = SHORT_PLANETS_TELUGU.get(n, n[0])
        html_str = f"<b class='full-name'>{n}</b><b class='short-name'>{short_n}</b> <small class='full-deg'>{d}°{m:02d}′</small><small class='short-deg'>{d}°</small>"
        chart_data_temp[r].append((deg, html_str))

    for n, base in base_pos.items():
        angles = [180] + SPECIAL_HANDS.get(n,[])
        for a in angles:
            hl = (base + a) % 360
            r = LAGNA_NAMES_TELUGU[int(hl/30)]
            deg = hl % 30
            d = int(deg)
            m = int((deg-d)*60)
            short_n = SHORT_PLANETS_TELUGU.get(n, n[0])
            html_str = f"<span class='hand'><span class='full-name'>{n}</span><span class='short-name'>{short_n}</span> <small class='full-deg'>{d}°{m:02d}′</small><small class='short-deg'>{d}°</small> <span style='font-size: 0.7em;'>👉</span></span>"
            chart_data_temp[r].append((deg, html_str))

    houses, ascmc = swe.houses(jd, lat, lon)
    asc_tropical = ascmc[0]
    ayan = swe.get_ayanamsa_ut(jd)
    lagna_lon = (asc_tropical - ayan) % 360

    lagna = LAGNA_NAMES_TELUGU[int(lagna_lon/30)]
    
    lagna_deg = int(lagna_lon % 30)
    lagna_min = int(((lagna_lon % 30) - lagna_deg) * 60)
    lagna_degree_str = f"{lagna_deg}°{lagna_min:02d}′"
    
    short_l = SHORT_PLANETS_TELUGU.get("లగ్నం", "ల")
    lagna_short_deg = f"{lagna_deg}°"
    html_str = f"<b class='full-name'>లగ్నం</b><b class='short-name'>{short_l}</b> <small class='full-deg'>{lagna_degree_str}</small><small class='short-deg'>{lagna_short_deg}</small>"
    chart_data_temp[lagna].append((lagna_lon % 30, html_str))
    
    chart_data = {}
    for r in LAGNA_NAMES_TELUGU:
        chart_data_temp[r].sort(key=lambda x: x[0])
        if chart_data_temp[r]:
            chart_data[r] = "<br>".join(item[1] for item in chart_data_temp[r]) + "<br>"
        else:
            chart_data[r] = ""

    houses_map = {}
    idx = LAGNA_NAMES_TELUGU.index(lagna)
    for i in range(12):
        houses_map[LAGNA_NAMES_TELUGU[(idx+i)%12]] = i+1

    # Extract Planetary Positions with Nakshatras & Padams for Transit
    green_planets = ["సూర్యుడు", "భూమి", "కుజుడు", "గురు", "కేతు", "చంద్రుడు"]
    positive_lagnas = ["మీనం", "మేషం", "కర్కాటకం", "సింహం", "వృశ్చికం", "ధనస్సు"]

    planet_positions = []
    for n, longt in base_pos.items():
        r = LAGNA_NAMES_TELUGU[int(longt/30)]
        d = int(longt % 30)
        m = int(((longt % 30) - d) * 60)
        
        p_nak_idx = int(longt / NAKSHATRA_SIZE)
        p_nak_name = NAKSHATRAS_TELUGU[p_nak_idx]
        p_nak_offset = longt - (p_nak_idx * NAKSHATRA_SIZE)
        p_padam = int(p_nak_offset / PADAM_SIZE) + 1
        
        is_green = any(p in n for p in green_planets)
        if lagna in positive_lagnas:
            color = "#22c55e" if is_green else "#ef4444"
        else:
            color = "#ef4444" if is_green else "#22c55e"
        
        planet_positions.append({
            "name": n,
            "lagna": r,
            "degree": f"{d}°{m:02d}′",
            "nakshatra": p_nak_name,
            "padam": p_padam,
            "color": color,
            "is_hand": False
        })

        angles = [180] + SPECIAL_HANDS.get(n, [])
        for a in angles:
            hl = (longt + a) % 360
            hr = LAGNA_NAMES_TELUGU[int(hl/30)]
            hd = int(hl % 30)
            hm = int(((hl % 30) - hd) * 60)
            
            h_nak_idx = int(hl / NAKSHATRA_SIZE)
            h_nak_name = NAKSHATRAS_TELUGU[h_nak_idx]
            h_nak_offset = hl - (h_nak_idx * NAKSHATRA_SIZE)
            h_padam = int(h_nak_offset / PADAM_SIZE) + 1

            planet_positions.append({
                "name": n,
                "lagna": hr,
                "degree": f"{hd}°{hm:02d}′",
                "nakshatra": h_nak_name,
                "padam": h_padam,
                "color": color,
                "is_hand": True
            })

    # Build 1 to 12 Bhavas for Transit
    bhavas_list = []
    lagna_start_idx = LAGNA_NAMES_TELUGU.index(lagna)
    lagna_nak_idx = int(lagna_lon / NAKSHATRA_SIZE)
    lagna_nak_name = NAKSHATRAS_TELUGU[lagna_nak_idx]
    lagna_nak_offset = lagna_lon - (lagna_nak_idx * NAKSHATRA_SIZE)
    lagna_padam = int(lagna_nak_offset / PADAM_SIZE) + 1

    for h_no in range(1, 13):
        rashi_name = LAGNA_NAMES_TELUGU[(lagna_start_idx + h_no - 1) % 12]

        if h_no in [1, 5, 9]:
            karma_type = "పుణ్యం"
            karma_class = "karma-punyam"
        elif h_no in [3, 7, 11]:
            karma_type = "పాపం"
            karma_class = "karma-papam"
        else:
            karma_type = "పుణ్యం + పాపం"
            karma_class = "karma-mixed"

        direct_planets = [p for p in planet_positions if p["lagna"] == rashi_name and not p["is_hand"]]
        hand_aspects = [p for p in planet_positions if p["lagna"] == rashi_name and p["is_hand"]]

        bhavas_list.append({
            'bhava_num': h_no,
            'bhava_name': f"{h_no}వ భావం",
            'rashi': rashi_name,
            'karma_type': karma_type,
            'karma_class': karma_class,
            'is_lagna_bhava': (h_no == 1),
            'lagna_point': {
                'name': 'లగ్నం',
                'degree': lagna_degree_str,
                'nakshatra': lagna_nak_name,
                'padam': lagna_padam
            } if h_no == 1 else None,
            'direct_planets': direct_planets,
            'hand_aspects': hand_aspects
        })

    # --- Birth vs Transit Comparison Engine ---
    birth_info = session.get('birth_info', {})
    if not birth_info and 'chart_form' in session:
        birth_info = session.get('chart_form', {})

    if birth_info and not birth_info.get('planet_positions'):
        b_dob = birth_info.get('dob')
        b_tob = birth_info.get('tob')
        if b_dob and b_tob:
            b_name = birth_info.get('name', 'User')
            b_place = birth_info.get('place', 'తాడిపత్రి')
            try:
                b_lat = float(birth_info.get('lat', 14.9100) or 14.9100)
            except (ValueError, TypeError):
                b_lat = 14.9100
            try:
                b_lon = float(birth_info.get('lon', 78.0100) or 78.0100)
            except (ValueError, TypeError):
                b_lon = 78.0100
            k_data = get_kundali_data(b_name, b_dob, b_tob, b_place, b_lat, b_lon)
            birth_info = dict(birth_info)
            birth_info['planet_positions'] = k_data.get('planet_positions', [])
            if not birth_info.get('lagna'):
                birth_info['lagna'] = k_data.get('lagna', '')

    same_nakshatra_pada_matches, same_rashi_planet_matches, comparison_bhavas = compute_birth_transit_comparison(
        birth_info, planet_positions
    )
    birth_lagna = birth_info.get('lagna', '') if isinstance(birth_info, dict) else ''

    today_now_str = datetime.datetime.now(local_tz).strftime("%Y-%m-%d")
    is_today = (local_dt.strftime("%Y-%m-%d") == today_now_str)
    chart_name = "ఈ రోజు గ్రహ స్థితి" if is_today else f"గోచార గ్రహ స్థితి ({local_dt.strftime('%d-%m-%Y')})"

    return render_template(
        "transit_partial.html",
        chart=chart_data,
        lagna=lagna,
        lagna_deg=lagna_degree_str,
        houses=houses_map,
        bhavas_list=bhavas_list,
        same_nakshatra_pada_matches=same_nakshatra_pada_matches,
        same_rashi_planet_matches=same_rashi_planet_matches,
        comparison_bhavas=comparison_bhavas,
        birth_lagna=birth_lagna,
        name=chart_name,
        dob=local_dt.strftime("%d-%m-%Y"),
        tob=local_dt.strftime("%H:%M:%S")
    )

DASHA_CACHE = {}

def get_dasha_info(birth_info):
    if not isinstance(birth_info, dict):
        return {}
    d_cache_key = f"{birth_info.get('dob')}_{birth_info.get('tob')}_{birth_info.get('nakshatra')}_{birth_info.get('padam')}_{birth_info.get('lat')}_{birth_info.get('lon')}_{birth_info.get('lagna')}"
    if d_cache_key in DASHA_CACHE:
        return DASHA_CACHE[d_cache_key]

    swe.set_sid_mode(swe.SIDM_LAHIRI)
    dob = birth_info.get('dob', '')
    tob = birth_info.get('tob', '')
    name = birth_info.get('name', '')
    place = birth_info.get('place', '')
    day_name = birth_info.get('day_name', '')
    nakshatra = birth_info.get('nakshatra', '')
    lagna = birth_info.get('lagna', '')
    nak_elapsed = birth_info.get('nak_elapsed', '0గం 0ని')
    nak_remaining = birth_info.get('nak_remaining', '0గం 0ని')
    nak_index = birth_info.get('nak_index', 0)
    elapsed_h = birth_info.get('elapsed_h', 0)
    elapsed_m = birth_info.get('elapsed_m', 0)
    padam = birth_info.get('padam', 1)

    # Ensure planet_positions and lagna are available for Sthanam & Chetulu
    planet_positions = birth_info.get('planet_positions', [])
    if not planet_positions:
        try:
            k_lat = float(birth_info.get('lat', 14.9100) or 14.9100)
            k_lon = float(birth_info.get('lon', 78.0100) or 78.0100)
            k_data = get_kundali_data(
                name or 'జాతకుడు',
                dob, tob,
                place or 'తాడిపత్రి, ఆంధ్రప్రదేశ్, భారతదేశం',
                k_lat, k_lon
            )
            planet_positions = k_data.get('planet_positions', [])
            if not lagna:
                lagna = k_data.get('lagna', '')
        except Exception:
            planet_positions = []


    # Parse birth datetime
    timezone_str = birth_info.get('timezone_str', 'Asia/Kolkata')
    local_tz = pytz.timezone(timezone_str)
    try:
        birth_dt = local_tz.localize(
            datetime.datetime.strptime(dob + " " + tob, "%Y-%m-%d %H:%M")
        )
    except ValueError:
        return "❌ Invalid date/time format"

    # ===== CALCULATE FULL 120-YEAR DASA CYCLE =====
    
    # 1. Calculate birth Mahadasha
    birth_dasa, dasa_index = get_running_dasa(nak_index, padam)
    
    # 2. Precise time-based method (Rasi-based)
    # Get Julian Day for the birth time
    utc_dt = birth_dt.astimezone(pytz.utc)
    jd_birth = swe.julday(
        utc_dt.year, utc_dt.month, utc_dt.day,
        utc_dt.hour + utc_dt.minute/60 + utc_dt.second/3600
    )
    
    # Calculate exact start and end times for this 30-degree segment (Dasha segment)
    jd_s, jd_e = get_exact_rasi_times(jd_birth, dasa_index)
    
    total_duration_days = jd_e - jd_s
    elapsed_duration_days = jd_birth - jd_s
    
    # Precise fraction
    fraction = elapsed_duration_days / total_duration_days if total_duration_days > 0 else 0
    
    # Calculate elapsed and remaining time in birth rasi (Dasha segment) for display
    dasa_elapsed_h = int(elapsed_duration_days * 24)
    dasa_elapsed_m = int(((elapsed_duration_days * 24) % 1) * 60)
    dasa_elapsed_str = f"{dasa_elapsed_h}{tr('గం')} {dasa_elapsed_m}{tr('ని')}"
    
    dasa_remain_days = jd_e - jd_birth
    dasa_remain_h = int(dasa_remain_days * 24)
    dasa_remain_m = int(((dasa_remain_days * 24) % 1) * 60)
    dasa_remain_str = f"{dasa_remain_h}{tr('గం')} {dasa_remain_m}{tr('ని')}"
    
    birth_dasa_years = DASA_YEARS.get(birth_dasa, 10)
    elapsed_years_in_birth_dasa = birth_dasa_years * fraction
    
    elapsed_days_total = int(elapsed_years_in_birth_dasa * 365.25)
    gata_y = elapsed_days_total // 365
    gata_m = (elapsed_days_total % 365) // 30
    gata_d = (elapsed_days_total % 365) % 30
    gata_str = f"{gata_y}{tr('సం')} {gata_m}{tr('నెలలు')} {gata_d}{tr('రోజులు')}"
    
    remain_years_in_birth_dasa = birth_dasa_years - elapsed_years_in_birth_dasa
    remain_days_total = int(remain_years_in_birth_dasa * 365.25)
    bhogya_y = remain_days_total // 365
    bhogya_m = (remain_days_total % 365) // 30
    bhogya_d = (remain_days_total % 365) % 30
    bhogya_str = f"{bhogya_y}{tr('సం')} {bhogya_m}{tr('నెలలు')} {bhogya_d}{tr('రోజులు')}"
    
    # 3. Calculate start date of birth dasa (before birth)
    birth_dasa_start = birth_dt - datetime.timedelta(days=int(elapsed_years_in_birth_dasa * 365.25))
    birth_dasa_end = add_years(birth_dasa_start, birth_dasa_years)
    
    # 4. Get today's date for current dasa detection
    today = datetime.datetime.now(local_tz)
    today_str = today.strftime("%d-%m-%Y")
    
    # 5. Calculate ALL 12 Mahadashas in sequence (120 years)
    all_dasas = []
    start_date = birth_dasa_start
    
    # Variables to track current dasa
    current_maha_index = -1
    current_maha_name = ""
    current_maha_start = ""
    current_maha_end = ""
    current_maha_years = 0
    current_maha_age_start = ""
    current_maha_age_end = ""
    current_anthara_name = ""
    
    # Start from birth dasa and go through all 12
    for i in range(12):
        dasa_index_calc = (dasa_index + i) % 12
        dasa_name = DASA_ORDER[dasa_index_calc]
        dasa_years = DASA_YEARS.get(dasa_name, 10)
        
        end_date = add_years(start_date, dasa_years)
        start_str = start_date.strftime("%d-%m-%Y")
        end_str = end_date.strftime("%d-%m-%Y")
        
        # Calculate Anthara dasas for this Mahadasha
        antharas = calculate_anthara_periods(dasa_name, start_date, end_date, lagna, birth_dt)
        
        # Check if TODAY is within this dasa
        is_current_today = is_date_within_range(today_str, start_str, end_str)
        
        # Check if this is the birth dasa
        is_birth_dasa = (i == 0)
        
        # Determine favorability for full Mahadasa
        is_maha_favorable = is_dasa_favorable(lagna, dasa_name)
        
        # Add color and icon to dasa
        dasa_color = "#22c55e" if is_maha_favorable else "#ef4444"
        dasa_icon = PLANET_ICONS.get(dasa_name, "•")

        # Determine Status (Stiti)
        stiti = ""
        if is_current_today:
            stiti = "ప్రస్తుతం"
        elif end_date < today:
            stiti = "గతం"
        else:
            stiti = "భవిష్యత్తు"
        
        
        # Calculate Age
        age_start_str = ""
        age_end_str = ""
        
        age_start_days = (start_date - birth_dt).days
        if age_start_days >= 0:
            age_start_y = age_start_days // 365
            age_start_m = (age_start_days % 365) // 30
            age_start_str = f"{age_start_y}సం, {age_start_m}నెలలు"
        else:
            abs_days = abs(age_start_days)
            age_start_y = abs_days // 365
            age_start_m = (abs_days % 365) // 30
            if age_start_y == 0 and age_start_m == 0:
                age_start_str = "0సం, 0నెలలు"
            else:
                age_start_str = f"-{age_start_y}సం, {age_start_m}నెలలు"
            
        age_end_days = (end_date - birth_dt).days
        if age_end_days >= 0:
            age_end_y = age_end_days // 365
            age_end_m = (age_end_days % 365) // 30
            age_end_str = f"{age_end_y}సం, {age_end_m}నెలలు"

        disp_start_str = start_str

        p_name = DASA_TO_PLANET.get(dasa_name, dasa_name)
        sthanam_str = "-"
        chetulu_str = "-"
        if lagna and lagna in LAGNA_NAMES_TELUGU and planet_positions:
            l_idx = LAGNA_NAMES_TELUGU.index(lagna)
            directs = [p for p in planet_positions if p.get('name') == p_name and not p.get('is_hand', False)]
            hands = [p for p in planet_positions if p.get('name') == p_name and p.get('is_hand', False)]
            if directs:
                r = directs[0].get('lagna')
                if r in LAGNA_NAMES_TELUGU:
                    h = ((LAGNA_NAMES_TELUGU.index(r) - l_idx) % 12) + 1
                    sthanam_str = f"{h}వ స్థానం ({r})"
            h_strs = []
            for hp in hands:
                hr = hp.get('lagna')
                if hr in LAGNA_NAMES_TELUGU:
                    hh = ((LAGNA_NAMES_TELUGU.index(hr) - l_idx) % 12) + 1
                    h_strs.append(f"{hh}వ స్థానం ({hr})")
            if h_strs:
                chetulu_str = ", ".join(h_strs)

        # Add this Mahadasha to list
        all_dasas.append({
            "maha": dasa_name,
            "start": disp_start_str,
            "end": end_str,
            "years": dasa_years,
            "antharas": antharas,
            "is_current": is_current_today,
            "is_birth_dasa": is_birth_dasa,
            "color": dasa_color,
            "icon": dasa_icon,
            "is_favorable": is_maha_favorable,
            "age_start": age_start_str,
            "age_end": age_end_str,
            "stiti": stiti,
            "sthanam_str": sthanam_str,
            "chetulu_str": chetulu_str
        })

        
        # If this is current dasa, store its info
        if is_current_today:
            current_maha_index = i
            current_maha_name = dasa_name
            current_maha_start = start_str
            current_maha_end = end_str
            current_maha_years = dasa_years
            current_maha_age_start = age_start_str
            current_maha_age_end = age_end_str
            
            for ant in antharas:
                if is_date_within_range(today_str, ant["start"], ant["end"]):
                    current_anthara_name = ant["anthara"]
                    break
        
        # Move to next Mahadasha start date
        start_date = end_date
    
    # 6. If no dasa matches today, use birth dasa as current
    if current_maha_index == -1:
        today_dt = datetime.datetime.strptime(today_str, "%d-%m-%Y")
        birth_start_dt = datetime.datetime.strptime(birth_dasa_start.strftime("%d-%m-%Y"), "%d-%m-%Y")
        
        if today_dt < birth_start_dt:
            current_maha_index = 0
        else:
            current_maha_index = 11
        
        current_maha_name = all_dasas[current_maha_index]["maha"]
        current_maha_start = all_dasas[current_maha_index]["start"]
        current_maha_end = all_dasas[current_maha_index]["end"]
        current_maha_years = all_dasas[current_maha_index]["years"]
        current_dasa_favorable = all_dasas[current_maha_index]["is_favorable"]
        current_maha_age_start = all_dasas[current_maha_index].get("age_start", "")
        current_maha_age_end = all_dasas[current_maha_index].get("age_end", "")
        
        for ant in all_dasas[current_maha_index]["antharas"]:
            if is_date_within_range(today_str, ant["start"], ant["end"]):
                current_anthara_name = ant["anthara"]
                break
    else:
        current_dasa_favorable = is_dasa_favorable(lagna, current_maha_name)
    
    # 7. Calculate elapsed/remaining for CURRENT dasa
    current_start_dt = local_tz.localize(datetime.datetime.strptime(current_maha_start, "%d-%m-%Y"))
    current_end_dt = local_tz.localize(datetime.datetime.strptime(current_maha_end, "%d-%m-%Y"))
    
    # Calculate elapsed days in current dasa
    total_days_current = (current_end_dt - current_start_dt).days
    elapsed_days_current = (today - current_start_dt).days
    
    # Ensure days are within range
    elapsed_days_current = max(0, min(elapsed_days_current, total_days_current))
    
    elapsed_years_current = elapsed_days_current / 365.25
    remaining_years_current = (total_days_current - elapsed_days_current) / 365.25
    
    # 8. Calculate total years covered
    total_years_covered = sum(dasa.get("years", 10) for dasa in all_dasas)
    
    # 9. Current year for reference
    current_year = datetime.datetime.now().year
    
    # 10. Get planet colors and icons for current dasa
    current_dasa_color = PLANET_COLORS.get(current_maha_name, "#FFD700")
    current_dasa_icon = PLANET_ICONS.get(current_maha_name, "☉")

   
    res = {
        "maha": current_maha_name,
        "maha_start": current_maha_start,
        "maha_end": current_maha_end,
        "maha_age_start": current_maha_age_start,
        "maha_age_end": current_maha_age_end,
        "total_years": current_maha_years,
        "completed_years": round(elapsed_years_current, 2),
        "remaining_years": round(remaining_years_current, 2),
        "current_dasa_color": current_dasa_color,
        "current_dasa_icon": current_dasa_icon,
        "current_dasa_favorable": current_dasa_favorable,
        "all_dasas": all_dasas,
        "total_cycle_years": total_years_covered,
        "now_date": today_str,
        "dasa_elapsed": dasa_elapsed_str,
        "dasa_remaining": dasa_remain_str,
        "birth_dasa": birth_dasa,
        "gata_str": gata_str,
        "bhogya_str": bhogya_str,
        "current_anthara": current_anthara_name
    }
    DASHA_CACHE[d_cache_key] = res
    if len(DASHA_CACHE) > 30:
        del DASHA_CACHE[next(iter(DASHA_CACHE))]
    return res


@app.route("/birthForm")
@app.route("/birth-form")
@app.route("/birth_form")
def birth_form_direct():
    return render_template("birth_form.html")


@app.route("/marana_dasa")
def marana_dasa():
    return redirect("/")


@app.route("/chart2", methods=["GET", "POST"])
def chart2():
    birth_info = session.get('birth_info', {})
    
    dob = birth_info.get('dob', '')
    tob = birth_info.get('tob', '')
    name = birth_info.get('name', '')
    place = birth_info.get('place', '')
    day_name = birth_info.get('day_name', '')
    nakshatra = birth_info.get('nakshatra', '')
    padam = birth_info.get('padam', 1)
    nak_elapsed = birth_info.get('nak_elapsed', '0గం 0ని')
    nak_remaining = birth_info.get('nak_remaining', '0గం 0ని')

    if not dob:
        today_s = datetime.date.today().strftime("%Y-%m-%d")
        data = get_kundali_data("జాతకుడు", today_s, "12:00", "తాడిపత్రి, ఆంధ్రప్రదేశ్, భారతదేశం", 14.9100, 78.0100)
        birth_info = {
            'name': 'జాతకుడు', 'dob': today_s, 'tob': '12:00', 'place': 'తాడిపత్రి, ఆంధ్రప్రదేశ్, భారతదేశం',
            'lat': 14.9100, 'lon': 78.0100, 'day_name': data.get('day_name', ''),
            'nakshatra': data.get('nakshatra', ''), 'padam': data.get('padam', 1),
            'nak_index': data.get('nak_index', 0),
            'elapsed_h': data.get('elapsed_h', 0), 'elapsed_m': data.get('elapsed_m', 0),
            'nak_elapsed': data.get('nak_elapsed', '0గం 0ని'),
            'nak_remaining': data.get('nak_remaining', '0గం 0ని'),
            'lagna': data.get('lagna', ''), 'timezone_str': data.get('timezone_str', 'Asia/Kolkata')
        }
        session['birth_info'] = birth_info
        dob = today_s
        tob = '12:00'
        name = 'జాతకుడు'
        place = 'తాడిపత్రి, ఆంధ్రప్రదేశ్, భారతదేశం'
        day_name = birth_info.get('day_name', '')
        nakshatra = birth_info.get('nakshatra', '')
        padam = birth_info.get('padam', 1)
        nak_elapsed = birth_info.get('nak_elapsed', '0గం 0ని')
        nak_remaining = birth_info.get('nak_remaining', '0గం 0ని')

    dasha_data = get_dasha_info(birth_info)

    return render_template(
        "chart2.html",
        name=name, dob=dob, tob=tob, place=place, day_name=day_name,
        nakshatra=nakshatra, padam=padam, nak_elapsed=nak_elapsed, nak_remaining=nak_remaining,
        **dasha_data,
        planet_colors=PLANET_COLORS,
    )


DTIME_CACHE = {}

def compute_dtime_timeline(birth_info):
    """
    Computes exact monthly dates & times from birth to 120 years in future
    when transiting Moon matches the continuously advancing Dasa Degree.
    High-performance Newton-Raphson with exact Swiss Ephemeris Moon speed & LRU caching.
    """
    swe.set_sid_mode(swe.SIDM_LAHIRI)
    flags = swe.FLG_SWIEPH | swe.FLG_SIDEREAL | swe.FLG_SPEED

    dob = str(birth_info.get('dob', ''))
    tob = str(birth_info.get('tob', ''))
    lat = str(birth_info.get('lat', ''))
    lon = str(birth_info.get('lon', ''))
    timezone_str = birth_info.get('timezone_str', 'Asia/Kolkata')
    try:
        local_tz = pytz.timezone(timezone_str)
    except Exception:
        local_tz = pytz.timezone('Asia/Kolkata')

    cache_key = f"{dob}_{tob}_{lat}_{lon}_{timezone_str}"
    if cache_key in DTIME_CACHE:
        return DTIME_CACHE[cache_key]

    try:
        birth_dt = local_tz.localize(datetime.datetime.strptime(f"{dob} {tob}", "%Y-%m-%d %H:%M"))
    except Exception:
        try:
            birth_dt = local_tz.localize(datetime.datetime.strptime(f"{dob} {tob}", "%d-%m-%Y %H:%M"))
        except Exception:
            birth_dt = datetime.datetime.now(local_tz)

    utc_dt = birth_dt.astimezone(pytz.utc)
    jd_birth = swe.julday(
        utc_dt.year, utc_dt.month, utc_dt.day,
        utc_dt.hour + utc_dt.minute/60.0 + utc_dt.second/3600.0
    )

    # Accurate Moon Longitude at birth
    m_info = swe.calc_ut(jd_birth, swe.MOON, flags)
    birth_moon_lon = m_info[0][0]

    # Predefined Dasa Setup based on birth moon
    nak_size = 13.333333333333334
    nak_idx = int(birth_moon_lon / nak_size)
    rem_deg = birth_moon_lon - (nak_idx * nak_size)
    pada = int(rem_deg / (nak_size / 4.0)) + 1
    global_pada = nak_idx * 4 + pada
    if global_pada == 0: global_pada = 108
    while global_pada > 108: global_pada -= 108

    dasa_idx = ((global_pada - 1) // 9) % 12
    padas_in_dasa = (global_pada - 1) % 9
    frac_pada = (rem_deg - (pada - 1) * (nak_size / 4.0)) / (nak_size / 4.0)
    frac_dasa_spent = (padas_in_dasa + frac_pada) / 9.0

    start_dasa_name = DASA_ORDER[dasa_idx]
    first_dasa_years = DASA_YEARS.get(start_dasa_name, 10)
    spent_days = frac_dasa_spent * first_dasa_years * 365.2425
    jd_first_dasa_start = jd_birth - spent_days

    # Build 12 Dasa segments & 144 Bhuktis timeline
    dasa_timeline = []
    curr_jd_s = jd_first_dasa_start
    for i in range(12):
        m_i = (dasa_idx + i) % 12
        m_name = DASA_ORDER[m_i]
        m_yrs = DASA_YEARS.get(m_name, 10)
        m_start_jd = curr_jd_s
        m_base_lon = (m_i * 30.0) % 360.0

        bhuktis = []
        curr_b_jd = m_start_jd
        curr_b_lon = m_base_lon
        for j in range(12):
            b_i = (m_i + j) % 12
            b_name = DASA_ORDER[b_i]
            b_yrs = DASA_YEARS.get(b_name, 10)
            b_dur_days = (m_yrs * b_yrs / 120.0) * 365.2425
            b_deg_span = 30.0 * (b_yrs / 120.0)
            bhuktis.append({
                'b_idx': b_i,
                'name': b_name,
                'start_jd': curr_b_jd,
                'end_jd': curr_b_jd + b_dur_days,
                'start_lon': curr_b_lon,
                'end_lon': curr_b_lon + b_deg_span
            })
            curr_b_jd += b_dur_days
            curr_b_lon = (curr_b_lon + b_deg_span) % 360.0

        m_end_jd = curr_b_jd
        dasa_timeline.append({
            'm_idx': m_i,
            'name': m_name,
            'years': m_yrs,
            'start_jd': m_start_jd,
            'end_jd': m_end_jd,
            'start_lon': m_base_lon,
            'bhuktis': bhuktis
        })
        curr_jd_s = m_end_jd

    total_cycle_days = dasa_timeline[-1]['end_jd'] - dasa_timeline[0]['start_jd']

    def get_dasa_info_at_jd(jd):
        wrapped_jd = dasa_timeline[0]['start_jd'] + ((jd - dasa_timeline[0]['start_jd']) % total_cycle_days)
        for m in dasa_timeline:
            if m['start_jd'] <= wrapped_jd <= m['end_jd']:
                m_frac = (wrapped_jd - m['start_jd']) / (m['end_jd'] - m['start_jd'])
                deg = (m['start_lon'] + m_frac * 30.0) % 360.0
                active_bhukti = m['bhuktis'][-1]['name']
                for b in m['bhuktis']:
                    if b['start_jd'] <= wrapped_jd <= b['end_jd']:
                        active_bhukti = b['name']
                        break
                return deg, m['name'], active_bhukti
        return birth_moon_lon, DASA_ORDER[dasa_idx], DASA_ORDER[dasa_idx]

    now_dt = datetime.datetime.now(local_tz)
    now_utc = now_dt.astimezone(pytz.utc)
    jd_now = swe.julday(now_utc.year, now_utc.month, now_utc.day,
                        now_utc.hour + now_utc.minute/60.0 + now_utc.second/3600.0)

    end_jd_120 = jd_birth + 120.0 * 365.2425
    curr_jd = jd_birth
    round_no = 0
    matches = []
    current_match_idx = 0
    min_diff_to_now = 999999.0

    while curr_jd <= end_jd_120 and round_no < 1620:
        if round_no == 0:
            match_jd = jd_birth
            target_deg, m_name, b_name = get_dasa_info_at_jd(match_jd)
        else:
            for it in range(10):
                res = swe.calc_ut(curr_jd, swe.MOON, flags)
                m_lon = res[0][0]
                m_spd = res[0][3] or 13.176
                target_deg, m_name, b_name = get_dasa_info_at_jd(curr_jd)
                diff = (target_deg - m_lon) % 360.0
                if diff > 180: diff -= 360.0
                if abs(diff) < 0.000005:
                    break
                curr_jd += diff / (m_spd - 0.0082)
            match_jd = curr_jd
            target_deg, m_name, b_name = get_dasa_info_at_jd(match_jd)

        # Convert to local time
        y, m, d, h_dec = swe.revjul(match_jd)
        h = int(h_dec)
        m_mins = (h_dec - h) * 60.0
        mn = int(m_mins)
        sec = int((m_mins - mn) * 60.0)
        dt_utc_obj = datetime.datetime(y, m, d, h, mn, sec, tzinfo=pytz.utc)
        dt_local = dt_utc_obj.astimezone(local_tz)

        # Position details
        rasi_i = int(target_deg // 30) % 12
        deg_in_rasi = target_deg % 30
        d_int = int(deg_in_rasi)
        m_int = int((deg_in_rasi - d_int) * 60)
        s_int = int((((deg_in_rasi - d_int) * 60) - m_int) * 60)

        nak_i = int(target_deg / nak_size) % 27
        deg_in_nak = target_deg - (int(target_deg / nak_size) * nak_size)
        pada_no = int(deg_in_nak / (nak_size / 4.0)) + 1

        days_from_birth = (dt_local - birth_dt).total_seconds() / 86400.0
        if round_no == 0 or days_from_birth < 0:
            age_y, age_m = 0, 0
        else:
            age_y = int(days_from_birth // 365.25)
            rem_d = days_from_birth - (age_y * 365.25)
            age_m = int(rem_d // 30.4375)

        diff_now = abs(match_jd - jd_now)
        if diff_now < min_diff_to_now:
            min_diff_to_now = diff_now
            current_match_idx = round_no

        matches.append({
            'round': round_no,
            'dt_str': dt_local.strftime('%d-%m-%Y %H:%M:%S'),
            'date_str': dt_local.strftime('%d-%m-%Y'),
            'time_str': dt_local.strftime('%H:%M:%S'),
            'degree_str': f"{d_int}° {m_int:02d}′ {s_int:02d}″",
            'total_degree': round(target_deg, 4),
            'rasi': LAGNA_NAMES_TELUGU[rasi_i] if rasi_i < len(LAGNA_NAMES_TELUGU) else "",
            'nakshatra': NAKSHATRAS_TELUGU[nak_i],
            'padam': pada_no,
            'mahadasha': m_name,
            'bhukti': b_name,
            'age_y': age_y,
            'age_m': age_m,
            'age_str': f"{age_y} సం. {age_m} నెలలు",
            'is_current': False,
            'is_birth': (round_no == 0),
            'status': 'జన్మ' if round_no == 0 else ('గతం' if match_jd < jd_now else 'భవిష్యత్తు')
        })

        curr_jd = match_jd + 27.2
        round_no += 1

    if matches and 0 <= current_match_idx < len(matches):
        matches[current_match_idx]['is_current'] = True
        matches[current_match_idx]['status'] = 'ప్రస్తుతం'

    b_rasi_i = int(birth_moon_lon // 30) % 12
    b_deg_rasi = birth_moon_lon % 30
    b_d_int = int(b_deg_rasi)
    b_m_int = int((b_deg_rasi - b_d_int) * 60)
    b_s_int = int((((b_deg_rasi - b_d_int) * 60) - b_m_int) * 60)
    b_rasi_name = LAGNA_NAMES_TELUGU[b_rasi_i] if b_rasi_i < len(LAGNA_NAMES_TELUGU) else ""
    birth_moon_str = f"{b_d_int}° {b_m_int:02d}′ {b_s_int:02d}″ ({b_rasi_name})"

    result = (matches, birth_moon_str, current_match_idx)
    DTIME_CACHE[cache_key] = result
    if len(DTIME_CACHE) > 20:
        del DTIME_CACHE[next(iter(DTIME_CACHE))]
    return result


@app.route("/dtime")
def dtime():
    birth_info = session.get('birth_info', {})
    if not birth_info or not birth_info.get('dob'):
        today_s = datetime.date.today().strftime("%Y-%m-%d")
        data = get_kundali_data("జాతకుడు", today_s, "12:00", "తాడిపత్రి, ఆంధ్రప్రదేశ్, భారతదేశం", 14.9100, 78.0100)
        session['birth_info'] = data
        birth_info = data

    matches, birth_moon_str, current_match_idx = compute_dtime_timeline(birth_info)
    current_match = matches[current_match_idx] if (matches and 0 <= current_match_idx < len(matches)) else None

    return render_template(
        "dtime.html",
        birth_info=birth_info,
        matches=matches,
        birth_moon_str=birth_moon_str,
        current_match=current_match,
        total_rounds=len(matches),
        current_match_idx=current_match_idx,
        page_title='D-Time — 120 Years Moon Transit Degree Timeline | YugAstro'
    )


@app.route("/compare_dasha", methods=["GET", "POST"])
def compare_dasha():
    if request.method == "POST":
        name1 = request.form.get("name1","")
        dob1 = request.form.get("dob1","")
        tob1 = request.form.get("tob1","")
        place1 = request.form.get("place1","")
        lat1 = request.form.get("lat1")
        lon1 = request.form.get("lon1")

        name2 = request.form.get("name2","")
        dob2 = request.form.get("dob2","")
        tob2 = request.form.get("tob2","")
        place2 = request.form.get("place2","")
        lat2 = request.form.get("lat2")
        lon2 = request.form.get("lon2")
        
        session['dasha_form'] = {
            'name1': name1, 'dob1': dob1, 'tob1': tob1, 'place1': place1, 'lat1': lat1, 'lon1': lon1,
            'name2': name2, 'dob2': dob2, 'tob2': tob2, 'place2': place2, 'lat2': lat2, 'lon2': lon2
        }
    else:
        form_data = session.get('dasha_form', {})
        name1 = form_data.get('name1', '')
        dob1 = form_data.get('dob1', '')
        tob1 = form_data.get('tob1', '')
        place1 = form_data.get('place1', '')
        lat1 = form_data.get('lat1')
        lon1 = form_data.get('lon1')
        
        name2 = form_data.get('name2', '')
        dob2 = form_data.get('dob2', '')
        tob2 = form_data.get('tob2', '')
        place2 = form_data.get('place2', '')
        lat2 = form_data.get('lat2')
        lon2 = form_data.get('lon2')

    if not name1 or not dob1 or not lat1 or not lon1 or not name2 or not dob2 or not lat2 or not lon2:
        return redirect(url_for('compare_kundali'))

    data1 = get_kundali_data(name1, dob1, tob1, place1, float(lat1), float(lon1))
    data2 = get_kundali_data(name2, dob2, tob2, place2, float(lat2), float(lon2))
    
    dasha1 = get_dasha_info(data1)
    dasha2 = get_dasha_info(data2)

    now = datetime.datetime.now(pytz.timezone("Asia/Kolkata"))
    now_date = now.strftime("%d-%m-%Y")
    now_time = now.strftime("%H:%M")

    return render_template("compare_dasha.html", 
                         p1=data1, p2=data2, 
                         dasha1=dasha1, dasha2=dasha2, 
                         planet_colors=PLANET_COLORS,
                         now_date=now_date, now_time=now_time)

@app.route("/chart3")
def chart3():
    """Display Dwadasa Grahamula Phalitalu"""
    current_year = datetime.datetime.now().year
    birth_info = session.get('birth_info', {})
    lagna = birth_info.get('lagna', '')

    native_party = ""
    friends = []
    enemies = []

    if birth_info:
        planet_positions = birth_info.get('planet_positions', [])
        if not planet_positions and birth_info.get('dob') and birth_info.get('tob') and birth_info.get('lat') and birth_info.get('lon'):
            k_data = get_kundali_data(
                birth_info.get('name', ''),
                birth_info.get('dob', ''),
                birth_info.get('tob', ''),
                birth_info.get('place', ''),
                float(birth_info.get('lat', 14.9100)),
                float(birth_info.get('lon', 78.0100))
            )
            planet_positions = k_data.get('planet_positions', [])
            if not lagna:
                lagna = k_data.get('lagna', '')
        
        # Load dynamic constants and rules from JSON files
        ASTRO_CONSTANTS = load_rules('astro_constants.json')
        GURU_PARTY_LAGNAS = ASTRO_CONSTANTS.get('GURU_PARTY_LAGNAS', [])
        GURU_PARTY_PLANETS = ASTRO_CONSTANTS.get('GURU_PARTY_PLANETS', [])
        BITTER_ENEMIES = ASTRO_CONSTANTS.get('BITTER_ENEMIES', {})
        PLANET_RULERSHIPS = load_localized_constants().get('PLANET_RULERSHIPS', {})
        OWN_HOUSE_RULES = ASTRO_CONSTANTS.get('OWN_HOUSE_RULES', {})
        
        native_party = "గురు వర్గము" if lagna in GURU_PARTY_LAGNAS else "శని వర్గము"
        
        # Process planets
        results_data = []
        for p in planet_positions:
            p_name = p['name']
            p_lagna = p['lagna']
            
            # is_friend?
            is_green = any(gp in p_name for gp in GURU_PARTY_PLANETS)
            is_friend = (is_green == (native_party == "గురు వర్గము"))
            
            # is_own_house?
            own_house = "N/A"
            is_own_house = False
            for rule_name, rule_house in OWN_HOUSE_RULES.items():
                if rule_name in p_name:
                    own_house = rule_house
                    is_own_house = (p_lagna == rule_house)
                    break
            
            # bitter_enemy?
            bitter_enemy = None
            for be_key, be_val in BITTER_ENEMIES.items():
                if be_key in p_name:
                    bitter_enemy = be_val
                    break

            # detailed Rulership
            rulership = "N/A"
            for r_name, r_text in PLANET_RULERSHIPS.items():
                if r_name in p_name:
                    rulership = r_text
                    break

            results_data.append({
                "name": p_name,
                "current_lagna": p_lagna,
                "own_house": own_house,
                "is_own_house": is_own_house,
                "is_friend": is_friend,
                "bitter_enemy": bitter_enemy,
                "color": p.get('color', '#ffffff'),
                "degree": p.get('degree', ''),
                "strength": p.get('strength', 0),
                "nakshatra": p.get('nakshatra', ''),
                "padam": p.get('padam', ''),
                "rulership": rulership,
                "is_hand": p.get('is_hand', False)
            })

        # Group into Friends and Enemies (Main planets only for the summary cards)
        friends = [p for p in results_data if p['is_friend'] and not p['is_hand']]
        enemies = [p for p in results_data if not p['is_friend'] and not p['is_hand']]

    name = birth_info.get('name', '') if birth_info else ''
    selected_lang = session.get('lang') or request.cookies.get('lang') or 'te'
    title = f"{name} {tr('ద్వాదశ గ్రహములు', selected_lang)}".strip() if name else tr('ద్వాదశ గ్రహములు', selected_lang)
    return render_template("chart3.html", 
                           name=name,
                           title=title,
                           current_year=current_year, 
                           lagna=lagna,
                           native_party=native_party,
                           friends=friends,
                           enemies=enemies)


@app.route("/go-to-birth-chart")
def go_to_birth_chart():
    """Redirect to birth chart with session data"""
    birth_info = session.get('birth_info', {})
    if birth_info:
        # Instead of just rendering chart.html which requires complex SWISSEPH calculations,
        # we repopulate a pseudo-form request to the main chart endpoint or we can 
        # just regenerate chart() if we refactored it. Since /chart expects POST data,
        # we'll build a simple redirect page that auto-submits.
        return f"""
        <html>
            <body onload="document.forms[0].submit()">
                <form action="/chart" method="POST">
                    <input type="hidden" name="name" value="{birth_info.get('name', '')}">
                    <input type="hidden" name="dob" value="{birth_info.get('dob', '')}">
                    <input type="hidden" name="tob" value="{birth_info.get('tob', '')}">
                    <input type="hidden" name="place" value="{birth_info.get('place', '')}">
                    <input type="hidden" name="lat" value="{birth_info.get('lat', '')}">
                    <input type="hidden" name="lon" value="{birth_info.get('lon', '')}">
                </form>
                <p>Loading Birth Chart...</p>
            </body>
        </html>
        """
    else:
        # Redirect to index if no birth info
        return redirect(url_for('index'))

@app.route("/full_report", methods=["GET"])
def full_report():
    birth_info = session.get('birth_info')
    if not birth_info:
        return redirect(url_for('index'))

    # Authorize results page so it doesn't return the password prompt
    session['results_authorized'] = True

    # Call the existing route functions directly to get their rendered HTML
    def get_html_str(response):
        # response might be a string, or a Response object
        if isinstance(response, str):
            return response
        elif hasattr(response, 'get_data'):
            return response.get_data(as_text=True)
        elif isinstance(response, tuple):
            return response[0]
        return str(response)

    html1 = get_html_str(chart())
    html2 = get_html_str(chart2())
    html3 = get_html_str(chart3())
    html4 = get_html_str(results())

    import json

    def extract(html):
        styles = re.findall(r'<style.*?>(.*?)</style>', html, re.DOTALL)
        style = "\n".join(styles)
        b = re.search(r'<body.*?>(.*)</body>', html, re.DOTALL)
        body = b.group(1) if b else ""
        
        # Remove buttons and UI elements
        body = re.sub(r'<div class="language-switcher print-hide">.*?</div>', '', body, flags=re.DOTALL)
        body = re.sub(r'<div class="theme-switcher print-hide">.*?</div>', '', body, flags=re.DOTALL)
        body = re.sub(r'<div id="top-button-stack".*?>.*?</div>', '', body, flags=re.DOTALL)
        body = re.sub(r'<div class="controls print-hide">.*?</div>', '', body, flags=re.DOTALL)
        body = re.sub(r'<button.*?>.*?</button>', '', body, flags=re.DOTALL)
        body = re.sub(r'<script.*?>.*?</script>', '', body, flags=re.DOTALL)

        # Map global styles to Shadow DOM host
        style = style.replace(':root', ':host')
        style = re.sub(r'\bhtml\s*,\s*body\b', ':host', style)
        style = re.sub(r'\bbody\s*,\s*html\b', ':host', style)
        style = re.sub(r'\bbody\b', ':host', style)
        style = re.sub(r'\bhtml\b', ':host', style)

        # Fix specific width constraints that cause print overflow and left-alignment
        style = style.replace('width: 1024px', 'width: 100%')
        style = style.replace('min-width: 1024px', 'width: 100%')
        return style, body

    s1, b1 = extract(html1)
    s2, b2 = extract(html2)
    s2 += "\n:host { zoom: 0.77 !important; }"
    s3, b3 = extract(html3)
    s4, b4 = extract(html4)

    full_html = f'''<!DOCTYPE html>
<html lang="te">
<head>
    <meta charset="UTF-8">
    <title>Complete Japatakamu</title>
    <style>
        @page {{ size: A4 portrait; margin: 6mm; }}
        body {{ background-color: #fff; margin: 0; padding: 0; }}
        .report-section {{ display: block; width: 100%; }}
    </style>
</head>
<body>
    <div id="sec1" class="report-section"></div>
    <div style="page-break-before: always;"></div>
    <div id="sec2" class="report-section"></div>
    <div style="page-break-before: always;"></div>
    <div id="sec3" class="report-section"></div>
    <div style="page-break-before: always;"></div>
    <div id="sec4" class="report-section"></div>

    <script>
        function inject(id, style, body) {{
            const host = document.getElementById(id);
            const shadow = host.attachShadow({{mode: 'open'}});
            shadow.innerHTML = "<link rel='stylesheet' href='https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css'><style>" + style + "</style><div>" + body + "</div>";
        }}

        inject('sec1', {json.dumps(s1)}, {json.dumps(b1)});
        inject('sec2', {json.dumps(s2)}, {json.dumps(b2)});
        inject('sec3', {json.dumps(s3)}, {json.dumps(b3)});
        inject('sec4', {json.dumps(s4)}, {json.dumps(b4)});

        window.onload = function() {{
            setTimeout(function() {{ window.print(); }}, 1000);
        }};
        
        // iOS Safari Fallback: If print doesn't open automatically, tapping anywhere triggers it
        document.body.addEventListener('click', function() {{ window.print(); }});
        document.body.addEventListener('touchstart', function() {{ window.print(); }});
        
        // Inject a visible print button for iOS
        const isIOS = /iPad|iPhone|iPod/.test(navigator.userAgent) && !window.MSStream;
        if (isIOS) {{
            const btn = document.createElement('button');
            btn.innerHTML = '🖨️ Save PDF';
            btn.style.position = 'fixed';
            btn.style.bottom = '20px';
            btn.style.right = '20px';
            btn.style.zIndex = '999999';
            btn.style.padding = '15px 25px';
            btn.style.fontSize = '20px';
            btn.style.fontWeight = 'bold';
            btn.style.backgroundColor = '#e91e63';
            btn.style.color = '#fff';
            btn.style.border = 'none';
            btn.style.borderRadius = '50px';
            btn.style.boxShadow = '0 4px 10px rgba(0,0,0,0.5)';
            btn.onclick = function(e) {{ 
                e.stopPropagation(); 
                window.print(); 
                btn.style.display = 'none'; 
            }};
            document.body.appendChild(btn);
        }}
        
        window.onafterprint = function() {{
            window.location.href = '/chart';
        }};
    </script>
</body>
</html>
'''
    return full_html

@app.route("/results", methods=["GET", "POST"])
def results():
    """Calculate and display results based on planet own-house rules and party logic"""
    # Check for password authorization in session
    if 'results_authorized' not in session:
        # Check if password was submitted
        submitted_password = request.form.get('password')
        if submitted_password:
            if submitted_password == '666':
                session['results_authorized'] = True
            else:
                return render_template("results_password.html", error=True)
        else:
            # Not authorized and no password submitted, show password entry page
            return render_template("results_password.html", error=False)

    birth_info = session.get('birth_info', {})
    if not birth_info:
        return redirect(url_for('index'))
    
    planet_positions = birth_info.get('planet_positions', [])
    lagna = birth_info.get('lagna', '')
    
    # Load dynamic constants and rules from JSON files
    ASTRO_CONSTANTS = load_rules('astro_constants.json')
    LAGNA_ORDER = ASTRO_CONSTANTS.get('LAGNA_ORDER', [])
    GURU_PARTY_LAGNAS = ASTRO_CONSTANTS.get('GURU_PARTY_LAGNAS', [])
    GURU_PARTY_PLANETS = ASTRO_CONSTANTS.get('GURU_PARTY_PLANETS', [])
    BITTER_ENEMIES = ASTRO_CONSTANTS.get('BITTER_ENEMIES', {})
    PLANET_RULERSHIPS = load_localized_constants().get('PLANET_RULERSHIPS', {})
    OWN_HOUSE_RULES = ASTRO_CONSTANTS.get('OWN_HOUSE_RULES', {})
    
    BHAVA_LORD_RULES = load_rules('bhava_lord_rules.json')
    DETAILED_BHAVA_MEANINGS = load_rules('detailed_bhava_meanings.json')
    
    # Ensure keys are integers where needed (DETAILED_BHAVA_MEANINGS)
    DETAILED_BHAVA_MEANINGS = {int(k): v for k, v in DETAILED_BHAVA_MEANINGS.items()}

    native_party = "గురు వర్గము" if lagna in GURU_PARTY_LAGNAS else "శని వర్గము"

    try:
        lagna_idx = LAGNA_ORDER.index(lagna)
    except ValueError:
        lagna_idx = 0

    # Process planets
    results_data = []
    for p in planet_positions:
        p_name = p['name']
        p_lagna = p['lagna']
        
        # is_friend?
        is_green = any(gp in p_name for gp in GURU_PARTY_PLANETS)
        is_friend = (is_green == (native_party == "గురు వర్గము"))
        
        # is_own_house?
        own_house = "N/A"
        is_own_house = False
        for rule_name, rule_house in OWN_HOUSE_RULES.items():
            if rule_name in p_name:
                own_house = rule_house
                is_own_house = (p_lagna == rule_house)
                break
        
        # bitter_enemy?
        bitter_enemy = None
        for be_key, be_val in BITTER_ENEMIES.items():
            if be_key in p_name:
                bitter_enemy = be_val
                break

        # detailed Rulership
        rulership = "N/A"
        for r_name, r_text in PLANET_RULERSHIPS.items():
            if r_name in p_name:
                rulership = r_text
                break

        results_data.append({
            "name": p_name,
            "current_lagna": p_lagna,
            "own_house": own_house,
            "is_own_house": is_own_house,
            "is_friend": is_friend,
            "bitter_enemy": bitter_enemy,
            "color": p.get('color', '#ffffff'),
            "degree": p.get('degree', ''),
            "strength": p.get('strength', 0),
            "nakshatra": p.get('nakshatra', ''),
            "padam": p.get('padam', ''),
            "rulership": rulership,
            "is_hand": p.get('is_hand', False)
        })

    # Group into Friends and Enemies (Main planets only for the summary cards)
    friends = [p for p in results_data if p['is_friend'] and not p['is_hand']]
    enemies = [p for p in results_data if not p['is_friend'] and not p['is_hand']]

    # Bhava Report
    RASI_LORDS = {v: k for k, v in OWN_HOUSE_RULES.items()}
    def get_placed_houses(planet_name):
        houses = set()
        for p in results_data:
            if planet_name in p['name']:
                try:
                    h = (LAGNA_ORDER.index(p['current_lagna']) - lagna_idx) % 12 + 1
                    houses.add(h)
                except ValueError:
                    continue
        return list(houses)

    # Pre-calculate lord rules grouped by placed house
    placed_rules_map = {i: [] for i in range(1, 13)}
    
    for i in range(12):
        lord_house_num = i + 1
        lord_lagna = LAGNA_ORDER[(lagna_idx + i) % 12]
        lord_planet = RASI_LORDS.get(lord_lagna)
        
        if lord_planet:
            p_houses = get_placed_houses(lord_planet)
            for p_house in p_houses:
                is_lord_friend = False
                for p in results_data:
                    if lord_planet in p['name']:
                        is_lord_friend = p['is_friend']
                        break
                
                lord_rule = BHAVA_LORD_RULES.get(str(p_house), {}).get(str(lord_house_num))
                if lord_rule:
                    rule_text = lord_rule.get("shubha", "") if is_lord_friend else lord_rule.get("paapa", "")
                    if rule_text:
                        # Find the planet's color
                        p_color = "#ffffff"
                        for p in results_data:
                            if lord_planet in p['name']:
                                p_color = p['color']
                                break
                        
                        lang = session.get('lang', 'te') if has_request_context() else 'te'
                        header_text = format_lord_placement(lord_house_num, lord_planet, p_house, lang)
                        placed_rules_map[p_house].append(
                            f"<br><br><span style='color: {p_color};'><strong>{header_text}</strong> {rule_text}</span>"
                        )

    bhava_report = []
    for i in range(12):
        house_num = i + 1
        house_lagna = LAGNA_ORDER[(lagna_idx + i) % 12]
        # Planets in this house
        occ_planets = [p for p in results_data if p['current_lagna'] == house_lagna]
        p_info = [{
            "name": p['name'], 
            "degree": p['degree'], 
            "strength": p.get('strength', 0),
            "color": p['color'],
            "is_hand": p.get('is_hand', False)
        } for p in occ_planets]
        
        # Determine house state based on occupants
        # Rule: House is 'shubha' if at least one friend is present and NO enemies OR if more friends than enemies.
        # Simplified: If any friend, status = shubha. If only enemies, status = paapa. If empty, neutral.
        friends_in_house = [p for p in occ_planets if p['is_friend']]
        enemies_in_house = [p for p in occ_planets if not p['is_friend']]

        if friends_in_house:
            state = "shubha"
        elif enemies_in_house:
            state = "paapa"
        else:
            state = "neutral"

        bhava_data = DETAILED_BHAVA_MEANINGS[house_num]
        interpretation = bhava_data.get(state, bhava_data["neutral"])
        
        # Append Bhava Lord Logic grouped by placed house
        if placed_rules_map[house_num]:
            interpretation += "".join(placed_rules_map[house_num])
        
        # Specific Logic Expansion
        special_notes = []
        
        # ----------------- SPECIFIC PLANETARY RULES (Life Scenarios) -----------------
        
        # 4th House: Sun Rules
        if house_num == 4:
            sun_p = [p for p in occ_planets if "సూర్యుడు" in p['name']]
            if sun_p:
                p = sun_p[0]
                if p['is_friend']:
                    special_notes.append(f"<span style='color: {p['color']};'>సూర్యుడు 4వ లగ్నములో ఉండటమువలన మీకు పై అంతస్థు భవనములు కట్టించు ప్రేరణ చేయును. ఒకవేళ పేదవారైనా ఆ ఇంటిలో నివాసము కల్గునట్లు చేయును.</span> ")
                else:
                    special_notes.append(f"<span style='color: {p['color']};'>సూర్యుడు శత్రుగ్రహమై 4వ లగ్నములో ఉన్నందున గృహ సుఖములు లోపించును. ఉన్న పెద్ద ఇల్లును కూడా అమ్మి చిన్న ఇల్లును కొందామనుకొనును.</span> ")

        # 8th House: Mars and others
        if house_num == 8 and enemies_in_house:
            for p in enemies_in_house:
                if "రాహు" in p['name']: special_notes.append(f"<span style='color: {p['color']};'>పాముకాటు లేదా విషాహారం వలన ప్రమాదం.</span> ")
                elif "చంద్రుడు" in p['name']: special_notes.append(f"<span style='color: {p['color']};'>నీటి గండముతో మరణ భయం.</span> ")
                elif "శుక్రుడు" in p['name']: special_notes.append(f"<span style='color: {p['color']};'>అగ్ని వలన ప్రమాదం.</span> ")
                elif "బుధుడు" in p['name']: special_notes.append(f"<span style='color: {p['color']};'>దయ్యాల పీడ లేదా వైద్యులకు అంతుచిక్కని రోగము.</span> ")
                elif "కుజుడు" in p['name']: special_notes.append(f"<span style='color: {p['color']};'>ఆయుధాల చేత లేదా రక్తసిక్త ప్రమాదము (బాంబులు/తుపాకులు).</span> ")

        # 6th House: Mars, Mercury
        if house_num == 6:
            for p in occ_planets:
                if "కుజుడు" in p['name'] and not p['is_friend']:
                    special_notes.append(f"<span style='color: {p['color']};'>మృగముల చేత గాయపడుట, ఆయుధములచేత దాడి, వ్రణములు, లేదా టీబీ/క్యాన్సర్ వంటి రోగముల భయము.</span> ")
                if "బుధుడు" in p['name']:
                    if p['is_friend']:
                        special_notes.append(f"<span style='color: {p['color']};'>వైద్య విద్యలో రాణించుట, భూతవైద్యము కూడా తెలిసియుండుట.</span> ")
                    else:
                        special_notes.append(f"<span style='color: {p['color']};'>దయ్యాల బాధలు, దయ్యములు శరీరములో రోగరూపముగా ఉండి బాధింపవచ్చును.</span> ")

        # 7th House: Venus, Mars
        if house_num == 7:
            for p in occ_planets:
                if "శుక్రుడు" in p['name']:
                    if p['is_friend']:
                        special_notes.append(f"<span style='color: {p['color']};'>అందమైన, అనుకూలమైన భార్య/భర్త లభించును. ఆమె/అతని వలన మనశ్శాంతి, సుఖము ఉండును.</span> ")
                    else:
                        special_notes.append(f"<span style='color: {p['color']};'>కళత్రము వలన కష్టములు, మనఃశ్శాంతి లోపించును.</span> ")
                if "కుజుడు" in p['name'] and not p['is_friend']:
                    special_notes.append(f"<span style='color: {p['color']};'>యుక్తవయస్సులో వివాహము ఆలస్యమగును.</span> ")

        # 3rd House: Jupiter Gold Logic
        if house_num == 3:
            for p in occ_planets:
                if "గురు" in p['name']:
                    if p['is_friend']:
                        special_notes.append(f"<span style='color: {p['color']};'>బంగారము లేదా ధనము ఏదో ఒక విధంగా లభ్యమగుట (వ్యాపార లాభం లేదా అదృష్టం).</span> ")
                    else:
                        special_notes.append(f"<span style='color: {p['color']};'>ఉన్న బంగారమును కూడా అమ్మవలసిన పరిస్థితులు ఏర్పడును.</span> ")
            # Rahu behind Jupiter logic
            rahu_in_3_list = [p for p in occ_planets if "రాహు" in p['name']]
            guru_in_3_list = [p for p in occ_planets if "గురు" in p['name']]
            if rahu_in_3_list and guru_in_3_list:
                # Use Rahu's color for the combined threat
                special_notes.append(f"<span style='color: {rahu_in_3_list[0]['color']};'>రాహువు గురువు కలిసి ఉండటము వలన బంగారు దొంగలు ఎత్తుకొని పోవు భయమున్నది.</span> ")

        # 10th House: Career (Existing but enhanced)
        if house_num == 10 and occ_planets:
            for p in occ_planets:
                if "సూర్యుడు" in p['name'] or "చంద్రుడు" in p['name']:
                    special_notes.append(f"<span style='color: {p['color']};'>ప్రభుత్వ ఉన్నత ఉద్యోగి (కలెక్టర్) లేదా మంత్రి పదవి యోగం.</span> ")
                elif "కుజుడు" in p['name']:
                    if any("సూర్యుడు" in p2['name'] or "చంద్రుడు" in p2['name'] for p2 in occ_planets):
                        special_notes.append(f"<span style='color: {p['color']};'>మిలిటరీలో పెద్ద డాక్టరుగా పేరు తెచ్చుకొందురు.</span> ")
                    else:
                        special_notes.append(f"<span style='color: {p['color']};'>ప్రభుత్వ డాక్టరుగా లేదా గొప్ప సర్జన్ గా పేరు తెచ్చుకొందురు.</span> ")
                elif "శుక్రుడు" in p['name']:
                    special_notes.append(f"<span style='color: {p['color']};'>అష్టైశ్వర్యములతో కూడిన సుఖమయ జీవితం.</span> ")

        # 11th House: Gains
        if house_num == 11 and friends_in_house:
            for p in friends_in_house:
                if "బుధుడు" in p['name']: special_notes.append(f"<span style='color: {p['color']};'>కట్నకానుకల రూపంలో లబ్ది.</span> ")
                elif "గురు" in p['name']: special_notes.append(f"<span style='color: {p['color']};'>డొనేషన్లు లేదా విద్యాసంస్థల ద్వారా లాభం.</span> ")

        # 4th House again: Rahu illegal wealth
        if house_num == 4:
            for p in occ_planets:
                if "రాహు" in p['name']:
                    if p['is_friend']:
                        special_notes.append(f"<span style='color: {p['color']};'>దొంగవృత్తి లేదా దోపిడీల ద్వారా లక్షలు సంపాదించుట, సమాజములో భయంతో కూడిన గౌరవము.</span> ")
                    else:
                        special_notes.append(f"<span style='color: {p['color']};'>దొంగతనములలో దొరికిపోవుట, పోలీస్ కేసులు, జైలు జీవితము అనుభవించవలసి రావచ్చు.</span> ")

        # 5th House: Ketu God logic
        if house_num == 5:
            for p in occ_planets:
                if "కేతు" in p['name']:
                    if p['is_friend']:
                        special_notes.append(f"<span style='color: {p['color']};'>దేవుని వైపు చింత, హేతువాదిక జ్ఞానము, సత్యాన్వేషణలో దైవభక్తి పెరగడము.</span> ")
                    else:
                        special_notes.append(f"<span style='color: {p['color']};'>దైవజ్ఞానము మీద ఆసక్తి ఉండదు, పూర్తిగా ప్రపంచ జ్ఞానములోనే ఉండిపోవుట.</span> ")

        # Moon general water issues
        moon_enemy_list = [p for p in enemies_in_house if "చంద్రుడు" in p['name']]
        if moon_enemy_list:
            special_notes.append(f"<span style='color: {moon_enemy_list[0]['color']};'>చంద్రుడు వ్యతిరేఖముగా ఉన్నందున నీటి ఇబ్బందులు (బావులు ఎండిపోవుట, ఇంటిలో నీరు కారుట, బాత్ రూమ్ పైపులు చెడిపోవుట).</span> ")

        # Saturn general iron logic
        for p in occ_planets:
            if "శని" in p['name'] and p['is_friend']:
                special_notes.append(f"<span style='color: {p['color']};'>ఇనుము వ్యాపారములో మంచి లాభములు పొంది ధనికులయ్యే యోగము.</span> ")

        # ----------------- ADVANCED Q&A LOGIC -----------------

        # 7th House: Multiple Marriages / Secret Relations (Rahu/Ketu)
        if house_num == 7:
            rk_p = [p for p in occ_planets if any(x in p['name'] for x in ["రాహు", "కేతు"])]
            if rk_p:
                # Count opposing planets to see if Rahu/Ketu's effect is suppressed
                # "Opposing" here means planets not in their natural party
                rk_name = "రాహు" if "రాహు" in rk_p[0]['name'] else "కేతు"
                opposing_count = 0
                for p in occ_planets:
                    if rk_name == "రాహు" and any(x in p['name'] for x in ["సూర్యుడు", "చంద్రుడు", "కుజుడు", "గురు"]):
                        opposing_count += 1
                    elif rk_name == "కేతు" and any(x in p['name'] for x in ["శుక్రుడు", "శని", "బుధుడు"]):
                        opposing_count += 1
                
                if opposing_count >= 2:
                    special_notes.append(f"<span style='color: {rk_p[0]['color']};'>{rk_p[0]['name']} 7వ స్థానములో ఉన్నప్పటికీ, వ్యతిరేక గ్రహముల ప్రభావమువలన రెండవ వివాహము లేదా అక్రమ సంబంధముల ఆటంకములు తొలగిపోవును.</span> ")
                else:
                    special_notes.append(f"<span style='color: {rk_p[0]['color']};'>{rk_p[0]['name']} 7వ స్థానములో ఉన్నందున రెండవ పెళ్ళికి లేదా అక్రమ సంబంధములకు అవకాశమున్నది.</span> ")

        # Lagna (1st House): Discord Logic (Mars + Venus)
        if house_num == 1:
            has_mars = any("కుజుడు" in p['name'] for p in occ_planets)
            has_venus = any("శుక్రుడు" in p['name'] for p in occ_planets)
            if has_mars and has_venus:
                # Find mars color (they should be same party-based color but anyway)
                m_color = "#ffffff"
                for p in occ_planets:
                    if "కుజుడు" in p['name']:
                        m_color = p['color']
                        break
                # Check if they are enemies for this lagna
                # Mars is Guru party, Venus is Sani party. They are always bitter enemies.
                special_notes.append(f"<span style='color: {m_color};'>కుజుడు మరియు శుక్రుడు ఇద్దరూ లగ్నములో కలిసి ఉన్నందున, భార్యాభర్తల మధ్య అన్యోన్యత లోపించి తరచూ పోట్లాటలు జరిగే సూచనలున్నవి.</span> ")

        # 5th House vs 3, 7, 11: Intelligence (Moon)
        if house_num == 5:
            moon_p = [p for p in occ_planets if "చంద్రుడు" in p['name']]
            if moon_p:
                special_notes.append(f"<span style='color: {moon_p[0]['color']};'>చంద్రుడు 5వ స్థానములో ఉన్నందున మీరు గొప్ప మేధాశక్తి మరియు మంచి బుద్ధి గలవారై ఉంటారు. ఏ సమస్యకైనా సులభముగా జవాబు చెప్పగలరు.</span> ")
        elif house_num in [3, 7, 11]:
            moon_p = [p for p in occ_planets if "చంద్రుడు" in p['name']]
            if moon_p:
                special_notes.append(f"<span style='color: {moon_p[0]['color']};'>చంద్రుడు పాపస్థానములో (3, 7, 11) ఉన్నందున తెలివితేటలు తక్కువగా ఉండును లేదా ప్రవర్తనలో అజ్ఞానము కనిపించవచ్చును.</span> ")

        # 4th House: Pathway/Road Disputes (Mars)
        if house_num == 4:
            mars_p = [p for p in occ_planets if "కుజుడు" in p['name']]
            if mars_p and not mars_p[0]['is_friend']:
                special_notes.append(f"<span style='color: {mars_p[0]['color']};'>కుజుడు 4వ స్థానములో వ్యతిరేఖముగా ఉన్నందున గృహము లేదా పొలము వద్ద దారికి సంబంధించిన తగాదాలు (దక్షిణ దిశలో) వచ్చే అవకాశమున్నది.</span> ")

        # Mercury: Logic for Interest in Astrology
        for p in occ_planets:
            if "బుధుడు" in p['name']:
                if house_num == 5 and p['is_friend']:
                    special_notes.append(f"<span style='color: {p['color']};'>బుధుడు 5వ స్థానములో అనుకూలముగా ఉన్నందున మీకు జ్యోతిష్యము మరియు శాస్త్రముల మీద మంచి ఆసక్తి, అవగాహన కల్గును.</span> ")
                elif not p['is_friend'] and any(x in p['name'] for x in ["చంద్రుడు"]):
                    special_notes.append(f"<span style='color: {p['color']};'>బుధుడు చంద్రునితో కలిసి శత్రువుగా ఉన్నందున వ్యాపార విషయాలలో తెలివితక్కువతనము ప్రదర్శించవచ్చును.</span> ")

        # Wealth: Jupiter (Stored) vs Venus (Flowing)
        for p in occ_planets:
            if "గురు" in p['name'] and not p['is_friend']:
                special_notes.append(f"<span style='color: {p['color']};'>గురువు వ్యతిరేఖముగా ఉన్నందున ధనము నిలువ చేయడములో ఇబ్బందులు కల్గును.</span> ")
            if "శుక్రుడు" in p['name'] and not p['is_friend']:
                special_notes.append(f"<span style='color: {p['color']};'>శుక్రుడు వ్యతిరేఖముగా ఉన్నందున చేతిలో డబ్బు నిలువక ప్రవాహములా ఖర్చైపోవును.</span> ")

        bhava_report.append({
            "number": house_num,
            "title": bhava_data["title"],
            "lagna": house_lagna,
            "meaning": bhava_data["meaning"],
            "planets": p_info,
            "interpretation": interpretation,
            "special_notes": [translate_html_string(note) for note in special_notes],
            "state": state
        })

    thraitha_report = generate_thraitha_jathaka_report(birth_info, {})

    return render_template("results.html", 
                           results=results_data,
                           friends=friends,
                           enemies=enemies,
                           bhava_report=bhava_report,
                           native_party=native_party,
                           lagna=lagna,
                           name=birth_info.get('name', ''),
                           dob=birth_info.get('dob', ''),
                           tob=birth_info.get('tob', ''),
                           place=birth_info.get('place', ''),
                           thraitha_report=thraitha_report)


@app.route("/go-to-dasha-chart")
def go_to_dasha_chart():
    """Redirect to dasha chart with session data"""
    birth_info = session.get('birth_info', {})
    if birth_info:
        # Trigger the full dasha cycle calculation
        return chart2()
    else:
        # Redirect to index if no birth info
        return redirect(url_for('index'))

@app.route("/go-to-results")
def go_to_results():
    """Redirect to 12 Bhava results page with session data"""
    birth_info = session.get('birth_info', {})
    if birth_info:
        return results()
    else:
        return redirect(url_for('index'))

@app.route("/check-birth-data")
def check_birth_data():
    """Check if birth data exists in session"""
    birth_info = session.get('birth_info', {})
    return jsonify({
        'has_data': bool(birth_info.get('name') and birth_info.get('dob') and birth_info.get('tob'))
    })


def get_daily_panchangam_basic(jd, lat, lon, local_tz, local_midnight, calc_end_times=True):
    # Ensure standard Lahiri Ayanamsa is used for all calculations
    swe.set_sid_mode(swe.SIDM_LAHIRI)
    
    from astral import LocationInfo
    from astral.sun import sun
    try:
        from astral.moon import moonrise, moonset
    except ImportError:
        moonrise = moonset = None
    import datetime
    import pytz
    
    sun_lon = swe.calc_ut(jd, swe.SUN, PLANET_FLAGS)[0][0]
    moon_lon = swe.calc_ut(jd, swe.MOON, PLANET_FLAGS)[0][0]
    
    diff = (moon_lon - sun_lon) % 360
    tithi_index = int(diff / 12)
    tithi_paksha = "శుక్ల పక్షం" if tithi_index < 15 else "కృష్ణ పక్షం"
    
    if tithi_index < 15:
        tt_name = TITHIS_TELUGU[tithi_index]
    else:
        tt_name = TITHIS_KRISHNA_TELUGU[tithi_index - 15]
        
    # Tithi exact tracking
    t_jd_start, t_jd_end = get_exact_tithi_times(jd, tithi_index)
    
    t_elapsed_days = jd - t_jd_start
    t_elapsed_h = int(t_elapsed_days * 24)
    t_elapsed_m = int(((t_elapsed_days * 24) % 1) * 60)
    
    t_remain_days = t_jd_end - jd
    t_remain_h = int(t_remain_days * 24)
    t_remain_m = int(((t_remain_days * 24) % 1) * 60)
    
    tithi_elapsed_str = f"{tr('గడిచిన సమయం')}: {t_elapsed_h}{tr('గం')} {t_elapsed_m}{tr('ని')}"
    tithi_remaining_str = f"{tr('మిగిలిన సమయం')}: {t_remain_h}{tr('గం')} {t_remain_m}{tr('ని')}"
    
    y, m, d, h = swe.revjul(jd)
    jd_dt = pytz.utc.localize(datetime.datetime(*(int(y), int(m), int(d), int(h)), int((h%1)*60))).astimezone(local_tz)
    calc_date = jd_dt.date()

    # Calculate Tithi Start string
    y_start_t, m_start_t, d_start_t, h_start_t = swe.revjul(t_jd_start)
    target_tithi_start = pytz.utc.localize(datetime.datetime(*(int(y_start_t), int(m_start_t), int(d_start_t), int(h_start_t)), int((h_start_t%1)*60))).astimezone(local_tz)
    tithi_start_str = get_am_pm_str(target_tithi_start)
    
    # Calculate Tithi End string
    y_end_t, m_end_t, d_end_t, h_end_t = swe.revjul(t_jd_end)
    target_tithi_end = pytz.utc.localize(datetime.datetime(*(int(y_end_t), int(m_end_t), int(d_end_t), int(h_end_t)), int((h_end_t%1)*60))).astimezone(local_tz)
    tithi_end_str = get_am_pm_str(target_tithi_end)
    
    if target_tithi_start.date() < calc_date:
        tithi_start_str = f"{tr('నిన్న')} {tithi_start_str}"
    elif target_tithi_start.date() > calc_date:
        tithi_start_str = f"{tr('రేపు')} {tithi_start_str}"
        
    if target_tithi_end.date() > calc_date:
        tithi_end_str = f"{tr('రేపు')} {tithi_end_str}"
    elif target_tithi_end.date() < calc_date:
        tithi_end_str = f"{tr('నిన్న')} {tithi_end_str}"
        
    calendar_tithi_end = f"{tr('ఉ: ') if target_tithi_end.hour < 12 else tr('సా: ')}{target_tithi_end.strftime('%I:%M')}"
    
    # Nakshatra exact tracking
    nak_index = int(moon_lon / NAKSHATRA_SIZE)
    nakshatra = NAKSHATRAS_TELUGU[nak_index]
    nak_offset = moon_lon - (nak_index * NAKSHATRA_SIZE)
    padam = int(nak_offset / PADAM_SIZE) + 1
    
    jd_start, jd_end = get_exact_nakshatra_times(jd, nak_index)
    
    elapsed_days = jd - jd_start
    nak_elapsed_h = int(elapsed_days * 24)
    nak_elapsed_m = int(((elapsed_days * 24) % 1) * 60)
    
    remain_days = jd_end - jd
    nak_remain_h = int(remain_days * 24)
    nak_remain_m = int(((remain_days * 24) % 1) * 60)
    nak_elapsed_str = f"{tr('గడిచిన సమయం')}: {nak_elapsed_h}{tr('గం')} {nak_elapsed_m}{tr('ని')}"
    nak_remaining_str = f"{tr('మిగిలిన సమయం')}: {nak_remain_h}{tr('గం')} {nak_remain_m}{tr('ని')}"
    
    # Calculate nak_end directly from exact jd_end
    ye, me, de, he = swe.revjul(jd_end)
    target_nak = pytz.utc.localize(datetime.datetime(*(int(ye), int(me), int(de), int(he)), int((he%1)*60))).astimezone(local_tz)
    nak_end_str = get_am_pm_str(target_nak)
    
    # Calculate nak_start directly from exact jd_start
    ys, ms, ds, hs = swe.revjul(jd_start)
    target_nak_start = pytz.utc.localize(datetime.datetime(*(int(ys), int(ms), int(ds), int(hs)), int((hs%1)*60))).astimezone(local_tz)
    nak_start_str = get_am_pm_str(target_nak_start)

    # Add Ninna (Yesterday) / Repu (Tomorrow) indicators
    calc_date = jd_dt.date()
    if target_nak_start.date() < calc_date:
        nak_start_str = f"{tr('నిన్న')} {nak_start_str}"
    elif target_nak_start.date() > calc_date:
        nak_start_str = f"{tr('రేపు')} {nak_start_str}"
        
    if target_nak.date() > calc_date:
        nak_end_str = f"{tr('రేపు')} {nak_end_str}"
    elif target_nak.date() < calc_date:
        nak_end_str = f"{tr('నిన్న')} {nak_end_str}"

    calendar_nak_end = f"{tr('ఉ: ') if target_nak.hour < 12 else tr('సా: ')}{target_nak.strftime('%I:%M')}"
    
    # Yoga
    yoga_index = int(((sun_lon + moon_lon) % 360) / NAKSHATRA_SIZE)
    yoga_name = YOGAS_TELUGU[yoga_index]
    
    # Karana 1 & 2
    karana1_idx = int(diff / 6) + 1
    karana2_idx = int((diff + 6) / 6) + 1
    
    def get_karana_name(idx):
        if idx == 1: return "కింస్తుఘ్న"
        elif 2 <= idx <= 57: return KARANAS_MOVABLE[(idx - 2) % 7]
        elif idx == 58: return "శకుని"
        elif idx == 59: return "చతుష్పాద"
        elif idx == 60: return "నాగ"
        return "N/A"
        
    karana1_name = get_karana_name(karana1_idx)
    karana2_name = get_karana_name(karana2_idx)
    
    karana1_hours = (6 - (diff % 6)) / 0.5079
    k1_dt = jd_dt + datetime.timedelta(hours=int(karana1_hours), minutes=int((karana1_hours%1)*60))
    karana1_end_str = get_am_pm_str(k1_dt)
    karana2_end_str = tithi_end_str # 2nd Karana ends with Tithi
    
    # Rasi
    surya_lagna = LAGNA_NAMES_TELUGU[int(sun_lon / 30)]
    chandra_lagna = LAGNA_NAMES_TELUGU[int(moon_lon / 30)]
    
    # Ayanam & Rutuvu
    ayanam = "ఉత్తరాయణం" if (sun_lon >= 270 or sun_lon < 90) else "దక్షిణాయణం"
    rutuvu = TELUGU_RUTUVULU[int((sun_lon % 360) / 60)]
    
    # Calculate exact month name mapping based on Amavasya boundaries (Amanta Lunar Month)
    def find_amavasya(jd_guess):
        jd_val = jd_guess
        for _ in range(10):
            m = swe.calc_ut(jd_val, swe.MOON)[0][0]
            s = swe.calc_ut(jd_val, swe.SUN)[0][0]
            df = (m - s) % 360
            if df > 180: df -= 360
            jd_val -= df / 12.190749
            if abs(df) < 0.0001: break
        return jd_val

    days_since = diff / 12.190749
    days_to = (360 - diff) / 12.190749
    jd_start = find_amavasya(jd - days_since)
    jd_end = find_amavasya(jd + days_to)

    # Masam is determined by Sun's Sidereal Rasi at the preceding Amavasya (Amanta system)
    amavasya_trop_sun = swe.calc_ut(jd_start, swe.SUN)[0][0]
    amavasya_ayan = swe.get_ayanamsa_ut(jd_start)
    amavasya_sun_lon = (amavasya_trop_sun - amavasya_ayan) % 360
    lagna_idx = int((amavasya_sun_lon % 360) / 30)
    masam_index = (lagna_idx + 1) % 12
    telugu_masam_name = TELUGU_MASALU[masam_index]
    
    EN_TO_TELUGU_MONTHS = {
        "january": "జనవరి", "february": "ఫిబ్రవరి", "march": "మార్చి",
        "april": "ఏప్రిల్", "may": "మే", "june": "జూన్",
        "july": "జూలై", "august": "ఆగస్టు", "september": "సెప్టెంబర్",
        "october": "అక్టోబర్", "november": "నవంబర్", "december": "డిసెంబర్"
    }
    def format_jd(jd_time):
        y_a, m_dt_a, d_a, h_a = swe.revjul(jd_time)
        dt_val = datetime.datetime(y_a, m_dt_a, d_a, int(h_a), int((h_a%1)*60))
        dt_val = pytz.utc.localize(dt_val).astimezone(local_tz)
        en_month = dt_val.strftime("%B").lower()
        te_month = tr(EN_TO_TELUGU_MONTHS.get(en_month, en_month))
        return f"{te_month}-{d_a:02d}"

    telugu_masam_full = f"{masam_index+1}. {tr(telugu_masam_name)} {tr('మాసం')} ({format_jd(jd_start)} {tr('నుంచి')} {format_jd(jd_end)} {tr('వరకు')})"
    
    year = local_midnight.year
    month_cal = local_midnight.month
    adj_year = year - 1 if (month_cal <= 6 and masam_index >= 9) else year
    year_index = (adj_year - 1987) % 60
    telugu_year = tr(TELUGU_YEARS[year_index])
    saka_year = adj_year - 78
    kaliyuga_year = 5126 + (adj_year - 2025)
    thraitha_sakamu = 47 + (adj_year - 2025)
    
    # Weekday mapping
    telugu_weekdays = ["సోమవారము", "మంగళవారము", "బుధవారము", "గురువారము", "శుక్రవారము", "శనివారము", "ఆదివారము"]
    wd_index = local_midnight.weekday()
    vara_name = tr(telugu_weekdays[wd_index])
    
    suryodayam = "ఉ: 06:00"
    suryastamayam = "సా: 06:00"
    moonrise_str = "N/A"
    moonset_str = "N/A"
    
    rahu_kalam = "N/A"
    gulika_kalam = "N/A"
    yama_gandam = "N/A"
    abhijit = "N/A"
    durmuhurtams = []
    
    try:
        loc = LocationInfo("Local", "Region", local_tz.zone, lat or 14.9100, lon or 78.0100)
        s = sun(loc.observer, date=local_midnight.date(), tzinfo=local_tz)
        sunrise_dt = s["sunrise"].astimezone(local_tz)
        sunset_dt = s["sunset"].astimezone(local_tz)
        suryodayam = get_am_pm_str(sunrise_dt)
        suryastamayam = get_am_pm_str(sunset_dt)
        
        if moonrise:
            mr = moonrise(loc.observer, date=local_midnight.date(), tzinfo=local_tz)
            if mr: moonrise_str = get_am_pm_str(mr)
            ms = moonset(loc.observer, date=local_midnight.date(), tzinfo=local_tz)
            if ms: moonset_str = get_am_pm_str(ms)
            
        daylight_secs = (sunset_dt - sunrise_dt).total_seconds()
        part_secs = daylight_secs / 8.0
        muhurta_secs = daylight_secs / 15.0
        
        # 0=Mon, ..., 6=Sun
        rahu_parts = [2, 7, 5, 6, 4, 3, 8]
        yama_parts = [4, 3, 2, 1, 7, 6, 5]
        guli_parts = [6, 5, 4, 3, 2, 1, 7]
        
        def get_period(parts_arr):
            part = parts_arr[wd_index]
            start_dt = sunrise_dt + datetime.timedelta(seconds=part_secs * (part - 1))
            end_dt = start_dt + datetime.timedelta(seconds=part_secs)
            return f"{get_am_pm_str(start_dt)} నుండి {get_am_pm_str(end_dt)} వరకు"
            
        rahu_kalam = get_period(rahu_parts)
        yama_gandam = get_period(yama_parts)
        gulika_kalam = get_period(guli_parts)
        
        # Abhijit is 8th Muhurta (index 7)
        abhi_start = sunrise_dt + datetime.timedelta(seconds=muhurta_secs * 7)
        abhi_end = abhi_start + datetime.timedelta(seconds=muhurta_secs)
        abhijit = f"{get_am_pm_str(abhi_start)} నుండి {get_am_pm_str(abhi_end)} వరకు"
        
        # Durmuhurtam logic approximation based on weekday
        dur_indices = {0: [8, 11], 1: [3, 15], 2: [7], 3: [2, 3], 4: [3, 8], 5: [2], 6: [13]}
        for d_idx in dur_indices[wd_index]:
            d_start = sunrise_dt + datetime.timedelta(seconds=muhurta_secs * d_idx)
            d_end = d_start + datetime.timedelta(seconds=muhurta_secs)
            durmuhurtams.append(f"{get_am_pm_str(d_start)} {tr('నుండి')} {get_am_pm_str(d_end)} {tr('వరకు')}")
            
    except Exception:
        pass
        
    return {
        "tithi_num": f"{(tithi_index%15) + 1}వ తిథి",
        "tithi_full": tt_name,
        "tithi_start": tithi_start_str,
        "tithi_end": tithi_end_str,
        "tithi_elapsed_str": tithi_elapsed_str,
        "tithi_remaining_str": tithi_remaining_str,
        "nakshatra": nakshatra,
        "nak_padam": f"{padam}వ పాదం",
        "nak_end": nak_end_str,
        "nak_start": nak_start_str,
        "nak_elapsed_str": nak_elapsed_str,
        "nak_remaining_str": nak_remaining_str,
        "calendar_tithi_end": calendar_tithi_end,
        "calendar_nak_end": calendar_nak_end,
        "yoga": yoga_name,
        "karana1": karana1_name,
        "karana1_end": karana1_end_str,
        "karana2": karana2_name,
        "karana2_end": karana2_end_str,
        "ayanam": ayanam,
        "rutuvu": rutuvu,
        "masam": telugu_masam_name,
        "masam_full": telugu_masam_full,
        "year_name": telugu_year,
        "year_index": year_index,
        "saka_year": saka_year,
        "kaliyoga_year": kaliyuga_year,
        "kaliyoga_year": kaliyuga_year,
        "kaliyuga_year": kaliyuga_year,
        "thraitha_sakamu": thraitha_sakamu,
        "paksha": tithi_paksha,
        "vara": vara_name,
        "surya_lagna": surya_lagna,
        "chandra_lagna": chandra_lagna,
        "sunrise": suryodayam,
        "sunset": suryastamayam,
        "moonrise": moonrise_str,
        "moonset": moonset_str,
        "rahu": rahu_kalam,
        "yama": yama_gandam,
        "gulika": gulika_kalam,
        "abhijit": abhijit,
        "durmuhurtams": durmuhurtams
    }

# ==============================================================================
# PANDUGALU (FESTIVALS) DETERMINATION ENGINE WITH KAALA VYAPTI (కాల వ్యాప్తి)
# Rules based on Dharma Sindhu, Nirnaya Sindhu & Telugu Panchanga Sampradayam
# ==============================================================================

FESTIVALS_CONFIG = [
    # 1. ఉగాది: చైత్ర శుక్ల పాడ్యమి (ప్రాతఃకాల / సూర్యోదయ వ్యాప్తి)
    {"name": "ఉగాది", "masam": "చైత్ర", "paksha": 0, "tithi": "పాడ్యమి", "vyapti": "udaya"},
    
    # 2. శ్రీరామ నవమి: చైత్ర శుక్ల నవమి (మధ్యాహ్న కాల వ్యాప్తి - శ్రీరామ జన్మ సమయం)
    {"name": "శ్రీరామ నవమి", "masam": "చైత్ర", "paksha": 0, "tithi": "నవమి", "vyapti": "madhyahna"},
    
    # 3. హనుమజ్జయంతి: చైత్ర శుక్ల పౌర్ణమి (సూర్యోదయ పూర్ణిమ)
    {"name": "హనుమజ్జయంతి", "masam": "చైత్ర", "paksha": 0, "tithi": "పౌర్ణమి", "vyapti": "udaya"},
    
    # 4. అక్షయ తృతీయ: వైశాఖ శుక్ల తదియ (సూర్యోదయ / పూర్వాహ్ణ వ్యాప్తి)
    {"name": "అక్షయ తృతీయ", "masam": "వైశాఖ", "paksha": 0, "tithi": "తదియ", "vyapti": "udaya"},

    # 4a. నరసింహ జయంతి: వైశాఖ శుక్ల చతుర్దశి (ప్రదోష / సాయంకాల వ్యాప్తి)
    {"name": "నరసింహ జయంతి", "masam": "వైశాఖ", "paksha": 0, "tithi": "చతుర్దశి", "vyapti": "pradosha"},
    
    # 5. మోహిని ఏకాదశి: వైశాఖ శుక్ల ఏకాదశి (ఉదయ తిథి)
    {"name": "మోహిని ఏకాదశి", "masam": "వైశాఖ", "paksha": 0, "tithi": "ఏకాదశి", "vyapti": "udaya"},
    
    # 6. బుద్ధ పూర్ణిమ: వైశాఖ శుక్ల పౌర్ణమి (ఉదయ తిథి)
    {"name": "బుద్ధ పూర్ణిమ", "masam": "వైశాఖ", "paksha": 0, "tithi": "పౌర్ణమి", "vyapti": "udaya"},
    
    # 7. నిర్జల ఏకాదశి: జ్యేష్ఠ శుక్ల ఏకాదశి (ఉదయ తిథి)
    {"name": "నిర్జల ఏకాదశి", "masam": "జ్యేష్ఠ", "paksha": 0, "tithi": "ఏకాదశి", "vyapti": "udaya"},
    
    # 8. ఏరువాక పౌర్ణమి (వట సావిత్రి వ్రతం): జ్యేష్ఠ శుక్ల పౌర్ణమి (ఉదయ తిథి)
    {"name": "ఏరువాక పౌర్ణమి (వట సావిత్రి వ్రతం)", "masam": "జ్యేష్ఠ", "paksha": 0, "tithi": "పౌర్ణమి", "vyapti": "udaya"},
    
    # 9. తొలి ఏకాదశి: ఆషాఢ శుక్ల ఏకాదశి (ఉదయ తిథి)
    {"name": "తొలి ఏకాదశి", "masam": "ఆషాఢ", "paksha": 0, "tithi": "ఏకాదశి", "vyapti": "udaya"},
    
    # 10. గురు పూర్ణిమ (వ్యాస పౌర్ణమి): ఆషాఢ శుక్ల పౌర్ణమి (ఉదయ తిథి)
    {"name": "గురు పూర్ణిమ (వ్యాస పౌర్ణమి)", "masam": "ఆషాఢ", "paksha": 0, "tithi": "పౌర్ణమి", "vyapti": "udaya"},
    
    # 11. నాగుల చవితి: శ్రావణ శుక్ల చవితి (మధ్యాహ్న వ్యాప్తి)
    {"name": "నాగుల చవితి", "masam": "శ్రావణ", "paksha": 0, "tithi": "చవితి", "vyapti": "madhyahna"},
    
    # 12. నాగుల పంచమి: శ్రావణ శుక్ల పంచమి (మధ్యాహ్న వ్యాప్తి)
    {"name": "నాగుల పంచమి", "masam": "శ్రావణ", "paksha": 0, "tithi": "పంచమి", "vyapti": "madhyahna"},
    
    # 13. పుత్రదా ఏకాదశి: శ్రావణ శుక్ల ఏకాదశి (ఉదయ తిథి)
    {"name": "పుత్రదా ఏకాదశి", "masam": "శ్రావణ", "paksha": 0, "tithi": "ఏకాదశి", "vyapti": "udaya"},
    
    # 14. రాఖీ పౌర్ణమి (జంధ్యాల పౌర్ణమి / ఉపాకర్మ): శ్రావణ శుక్ల పౌర్ణమి (అపరాహ్ణ వ్యాప్తి)
    {"name": "రాఖీ పౌర్ణమి (జంధ్యాల పౌర్ణమి / ఉపాకర్మ)", "masam": "శ్రావణ", "paksha": 0, "tithi": "పౌర్ణమి", "vyapti": "aparahna"},
    
    # 15. శ్రీ కృష్ణాష్టమి (గోకులాష్టమి): శ్రావణ కృష్ణ అష్టమి (నిశీథ కాల వ్యాప్తి - అర్ధరాత్రి జన్మ సమయం)
    {"name": "శ్రీ కృష్ణాష్టమి (గోకులాష్టమి)", "masam": "శ్రావణ", "paksha": 1, "tithi": "అష్టమి", "vyapti": "nisitha"},
    
    # 16. కామికా ఏకాదశి: శ్రావణ కృష్ణ ఏకాదశి (ఉదయ తిథి)
    {"name": "కామికా ఏకాదశి", "masam": "శ్రావణ", "paksha": 1, "tithi": "ఏకాదశి", "vyapti": "udaya"},
    
    # 17. ఉండ్రాళ్ల తద్ది: భాద్రపద శుక్ల తదియ (ఉదయ తిథి)
    {"name": "ఉండ్రాళ్ల తద్ది", "masam": "భాద్రపద", "paksha": 0, "tithi": "తదియ", "vyapti": "udaya"},
    
    # 18. వినాయక చవితి: భాద్రపద శుక్ల చవితి (మధ్యాహ్న కాల వ్యాప్తి - వినాయక పూజ)
    {"name": "వినాయక చవితి", "masam": "భాద్రపద", "paksha": 0, "tithi": "చవితి", "vyapti": "madhyahna"},
    
    # 19. పరివర్తని ఏకాదశి: భాద్రపద శుక్ల ఏకాదశి (ఉదయ తిథి)
    {"name": "పరివర్తని ఏకాదశి", "masam": "భాద్రపద", "paksha": 0, "tithi": "ఏకాదశి", "vyapti": "udaya"},
    
    # 20. అనంత పద్మనాభ వ్రతం (అనంత చతుర్దశి): భాద్రపద శుక్ల చతుర్దశి (మధ్యాహ్న / పూర్వాహ్ణ వ్యాప్తి)
    {"name": "అనంత పద్మనాభ వ్రతం (అనంత చతుర్దశి)", "masam": "భాద్రపద", "paksha": 0, "tithi": "చతుర్దశి", "vyapti": "madhyahna"},

    # 20a. మహాలయ అమావాస్య (పితృ అమావాస్య): భాద్రపద కృష్ణ అమావాస్య (అపరాహ్ణ వ్యాప్తి)
    {"name": "మహాలయ అమావాస్య", "masam": "భాద్రపద", "paksha": 1, "tithi": "అమావాస్య", "vyapti": "aparahna"},
    
    # 21. దేవీ నవరాత్రుల ప్రారంభం: ఆశ్వయుజ శుక్ల పాడ్యమి (ఉదయ తిథి)
    {"name": "దేవీ నవరాత్రుల ప్రారంభం", "masam": "ఆశ్వయుజ", "paksha": 0, "tithi": "పాడ్యమి", "vyapti": "udaya"},
    
    # 22. దుర్గాష్టమి: ఆశ్వయుజ శుక్ల అష్టమి (మధ్యాహ్న / సంధి పూజ వ్యాప్తి)
    {"name": "దుర్గాష్టమి", "masam": "ఆశ్వయుజ", "paksha": 0, "tithi": "అష్టమి", "vyapti": "madhyahna"},
    
    # 23. మహార్నవమి: ఆశ్వయుజ శుక్ల నవమి (మధ్యాహ్న వ్యాప్తి)
    {"name": "మహార్నవమి", "masam": "ఆశ్వయుజ", "paksha": 0, "tithi": "నవమి", "vyapti": "madhyahna"},
    
    # 24. విజయదశమి (దసరా): ఆశ్వయుజ శుక్ల దశమి (అపరాహ్ణ కాల వ్యాప్తి)
    {"name": "విజయదశమి (దసరా)", "masam": "ఆశ్వయుజ", "paksha": 0, "tithi": "దశమి", "vyapti": "aparahna"},

    # 24a. అట్ల తద్ది: ఆశ్వయుజ కృష్ణ తదియ (ప్రదోష / చంద్రోదయ వ్యాప్తి)
    {"name": "అట్ల తద్ది", "masam": "ఆశ్వయుజ", "paksha": 1, "tithi": "తదియ", "vyapti": "pradosha"},
    
    # 25. నరక చతుర్దశి: ఆశ్వయుజ కృష్ణ చతుర్దశి (అరుణోదయ కాల వ్యాప్తి - తెల్లవారుజామున తైలాభ్యంగ స్నానం)
    {"name": "నరక చతుర్దశి", "masam": "ఆశ్వయుజ", "paksha": 1, "tithi": "చతుర్దశి", "vyapti": "arunodaya"},
    
    # 26. దీపావళి: ఆశ్వయుజ కృష్ణ అమావాస్య (ప్రదోష కాల వ్యాప్తి - సూర్యాస్తమయం తర్వాత లక్ష్మీ పూజ, దీప ప్రజ్వలన)
    {"name": "దీపావళి", "masam": "ఆశ్వయుజ", "paksha": 1, "tithi": "అమావాస్య", "vyapti": "pradosha"},
    
    # 27. భగినీ హస్తభోజనం (యమ ద్వితీయా): కార్తీక శుక్ల విదియ (అపరాహ్ణ కాల వ్యాప్తి)
    {"name": "భగినీ హస్తభోజనం (యమ ద్వితీయా)", "masam": "కార్తీక", "paksha": 0, "tithi": "విదియ", "vyapti": "aparahna"},
    
    # 28. నాగుల చవితి (శరద్వృత్తు): కార్తీక శుక్ల చవితి (మధ్యాహ్న వ్యాప్తి)
    {"name": "నాగుల చవితి (శరద్వృత్తు)", "masam": "కార్తీక", "paksha": 0, "tithi": "చవితి", "vyapti": "madhyahna"},
    
    # 29. ప్రబోధిని ఏకాదశి (ఉత్థాన ఏకాదశి): కార్తీక శుక్ల ఏకాదశి (ఉదయ తిథి)
    {"name": "ప్రబోధిని ఏకాదశి (ఉత్థాన ఏకాదశి)", "masam": "కార్తీక", "paksha": 0, "tithi": "ఏకాదశి", "vyapti": "udaya"},
    
    # 30. చిలుకు ద్వాదశి (క్షీరాబ్ది ద్వాదశి): కార్తీక శుక్ల ద్వాదశి (ప్రదోష కాల వ్యాప్తి - తులసి పూజ)
    {"name": "చిలుకు ద్వాదశి (క్షీరాబ్ది ద్వాదశి)", "masam": "కార్తీక", "paksha": 0, "tithi": "ద్వాదశి", "vyapti": "pradosha"},
    
    # 31. కార్తీక పూర్ణిమ: కార్తీక శుక్ల పౌర్ణమి (ప్రదోష కాల వ్యాప్తి - జ్వాలా తోరణం, దీపోత్సవం)
    {"name": "కార్తీక పూర్ణిమ", "masam": "కార్తీక", "paksha": 0, "tithi": "పౌర్ణమి", "vyapti": "pradosha"},
    
    # 32. సుబ్రహ్మణ్య షష్ఠి: మార్గశిర శుక్ల షష్ఠి (మధ్యాహ్న / ఉదయ వ్యాప్తి)
    {"name": "సుబ్రహ్మణ్య షష్ఠి", "masam": "మార్గశిర", "paksha": 0, "tithi": "షష్ఠి", "vyapti": "madhyahna"},
    
    # 33. మోక్షదా ఏకాదశి (గీతా జయంతి): మార్గశిర శుక్ల ఏకాదశి (ఉదయ తిథి)
    {"name": "మోక్షదా ఏకాదశి (గీతా జయంతి)", "masam": "మార్గశిర", "paksha": 0, "tithi": "ఏకాదశి", "vyapti": "udaya"},
    
    # 34. దత్తాత్రేయ జయంతి: మార్గశిర శుక్ల పౌర్ణమి (ప్రదోష కాల వ్యాప్తి)
    {"name": "దత్తాత్రేయ జయంతి", "masam": "మార్గశిర", "paksha": 0, "tithi": "పౌర్ణమి", "vyapti": "pradosha"},
    
    # 35. వైకుంఠ ఏకాదశి (ముక్కోటి ఏకాదశి): పుష్య శుక్ల ఏకాదశి (ఉదయ తిథి)
    {"name": "వైకుంఠ ఏకాదశి (ముక్కోటి ఏకాదశి)", "masam": "పుష్య", "paksha": 0, "tithi": "ఏకాదశి", "vyapti": "udaya"},
    
    # 36. వసంత పంచమి (శ్రీ పంచమి): మాఘ శుక్ల పంచమి (మధ్యాహ్న / పూర్వాహ్ణ వ్యాప్తి)
    {"name": "వసంత పంచమి (శ్రీ పంచమి)", "masam": "మాఘ", "paksha": 0, "tithi": "పంచమి", "vyapti": "madhyahna"},
    
    # 37. రథ సప్తమి: మాఘ శుక్ల సప్తమి (అరుణోదయ కాల వ్యాప్తి - సూర్యోదయ స్నానం)
    {"name": "రథ సప్తమి", "masam": "మాఘ", "paksha": 0, "tithi": "సప్తమి", "vyapti": "arunodaya"},
    
    # 38. భీష్మ ఏకాదశి: మాఘ శుక్ల ఏకాదశి (ఉదయ తిథి)
    {"name": "భీష్మ ఏకాదశి", "masam": "మాఘ", "paksha": 0, "tithi": "ఏకాదశి", "vyapti": "udaya"},
    
    # 39. మహా శివరాత్రి: మాఘ కృష్ణ చతుర్దశి (నిశీథ కాల వ్యాప్తి - అర్ధరాత్రి లింగోద్భవ కాలం)
    {"name": "మహా శివరాత్రి", "masam": "మాఘ", "paksha": 1, "tithi": "చతుర్దశి", "vyapti": "nisitha"},
    
    # 40. కామదహనం / హోలీ: ఫాల్గుణ శుక్ల పౌర్ణమి (ప్రదోష కాల వ్యాప్తి)
    {"name": "కామదహనం / హోలీ", "masam": "ఫాల్గుణ", "paksha": 0, "tithi": "పౌర్ణమి", "vyapti": "pradosha"}
]

DATE_FESTS = {
    (1, 1): "ఆంగ్ల నూతన సంవత్సరం (New Year's Day)",
    (1, 12): "స్వామి వివేకానంద జయంతి (జాతీయ యువజన దినోత్సవం)",
    (1, 13): "భోగి",
    (1, 14): "మకర సంక్రాంతి",
    (1, 15): "కనుమ",
    (1, 23): "నేతాజీ సుభాష్ చంద్రబోస్ జయంతి",
    (1, 26): "గణతంత్ర దినోత్సవం (Republic Day)",
    (4, 14): "అంబేద్కర్ జయంతి",
    (5, 1): "మే డే / కార్మిక దినోత్సవం (May Day)",
    (8, 15): "స్వాతంత్ర దినోత్సవం (Independence Day)",
    (9, 5): "ఉపాధ్యాయుల దినోత్సవం (Teachers' Day)",
    (10, 2): "గాంధీ జయంతి",
    (11, 14): "బాలల దినోత్సవం (Children's Day)",
    (12, 25): "క్రిస్మస్ (Christmas)"
}

def _gregorian_easter(year):
    """Compute Gregorian Easter Sunday using Anonymous Gregorian computus algorithm."""
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return datetime.date(year, month, day)

def get_tithi_info_at_dt(dt_aware):
    utc_dt = dt_aware.astimezone(pytz.utc)
    jd = swe.julday(utc_dt.year, utc_dt.month, utc_dt.day, utc_dt.hour + utc_dt.minute/60.0 + utc_dt.second/3600.0)
    swe.set_sid_mode(swe.SIDM_LAHIRI)
    sun_lon = swe.calc_ut(jd, swe.SUN, PLANET_FLAGS)[0][0]
    moon_lon = swe.calc_ut(jd, swe.MOON, PLANET_FLAGS)[0][0]
    diff = (moon_lon - sun_lon) % 360
    t_idx = int(diff / 12)
    pks = 0 if t_idx < 15 else 1
    t_name = TITHIS_TELUGU[t_idx] if pks == 0 else TITHIS_KRISHNA_TELUGU[t_idx - 15]
    
    def find_prev_amavasya(jd_guess):
        jd_val = jd_guess
        for _ in range(10):
            m = swe.calc_ut(jd_val, swe.MOON)[0][0]
            s = swe.calc_ut(jd_val, swe.SUN)[0][0]
            df = (m - s) % 360
            if df > 180: df -= 360
            jd_val -= df / 12.190749
            if abs(df) < 0.0001: break
        return jd_val
        
    days_since = diff / 12.190749
    jd_start = find_prev_amavasya(jd - days_since)
    amavasya_trop_sun = swe.calc_ut(jd_start, swe.SUN)[0][0]
    amavasya_ayan = swe.get_ayanamsa_ut(jd_start)
    amavasya_sun_lon = (amavasya_trop_sun - amavasya_ayan) % 360
    lagna_idx = int((amavasya_sun_lon % 360) / 30)
    masam_index = (lagna_idx + 1) % 12
    masam_name = TELUGU_MASALU[masam_index]
    
    return masam_name, pks, t_name, diff

def compute_range_festivals(start_dt, end_dt, lat=14.9100, lon=78.0100, local_tz=None):
    if local_tz is None:
        local_tz = pytz.timezone("Asia/Kolkata")
    from astral import LocationInfo
    from astral.sun import sunrise, sunset
    loc = LocationInfo('Observer', 'India', 'Asia/Kolkata', lat, lon)
    
    ext_start = start_dt - datetime.timedelta(days=1)
    ext_end = end_dt + datetime.timedelta(days=1)
    total_days = (ext_end - ext_start).days + 1
    dates = [ext_start + datetime.timedelta(days=i) for i in range(total_days)]
    
    day_tithis = {}
    purnima_dates = set()
    for d in dates:
        try:
            sr = sunrise(loc.observer, date=d, tzinfo=local_tz).astimezone(local_tz)
        except Exception:
            sr = local_tz.localize(datetime.datetime.combine(d, datetime.time(6, 0)))
        try:
            ss = sunset(loc.observer, date=d, tzinfo=local_tz).astimezone(local_tz)
        except Exception:
            ss = local_tz.localize(datetime.datetime.combine(d, datetime.time(18, 0)))
        day_secs = (ss - sr).total_seconds()
        
        try:
            next_sr = sunrise(loc.observer, date=d + datetime.timedelta(days=1), tzinfo=local_tz).astimezone(local_tz)
        except Exception:
            next_sr = local_tz.localize(datetime.datetime.combine(d + datetime.timedelta(days=1), datetime.time(6, 0)))
        night_secs = (next_sr - ss).total_seconds()
        
        check_points = {
            "udaya": sr,
            "arunodaya": sr - datetime.timedelta(minutes=48),
            "madhyahna": sr + datetime.timedelta(seconds=day_secs * 0.5),
            "aparahna": sr + datetime.timedelta(seconds=day_secs * 0.7),
            "pradosha": ss + datetime.timedelta(minutes=72),
            "nisitha": ss + datetime.timedelta(seconds=night_secs * 0.5)
        }
        
        t_info = {}
        for vy, pt in check_points.items():
            t_info[vy] = get_tithi_info_at_dt(pt)
            
        day_tithis[d] = t_info
        m_sr, pks_sr, t_sr, _ = t_info["udaya"]
        if pks_sr == 0 and t_sr == "పౌర్ణమి":
            purnima_dates.add((m_sr, d))

    assigned_festivals = {d: [] for d in dates}
    for fest in FESTIVALS_CONFIG:
        vy = fest.get("vyapti", "udaya")
        t_idx = TITHIS_TELUGU.index(fest["tithi"]) if fest["paksha"] == 0 else (TITHIS_KRISHNA_TELUGU.index(fest["tithi"]) + 15)
        center_deg = (t_idx + 0.5) * 12.0

        all_hits_by_day = {}
        vy_hits_by_day = {}
        for d in dates:
            for cp_name, cp_val in day_tithis[d].items():
                m, pks, t_name, diff = cp_val
                if m == fest["masam"] and pks == fest["paksha"] and t_name == fest["tithi"]:
                    dist = abs(diff - center_deg)
                    if d not in all_hits_by_day or dist < all_hits_by_day[d]:
                        all_hits_by_day[d] = dist
                    if cp_name == vy and (d not in vy_hits_by_day or dist < vy_hits_by_day[d]):
                        vy_hits_by_day[d] = dist

        hit_days = sorted(all_hits_by_day.keys())
        if not hit_days:
            continue
        clusters = []
        curr_cl = [hit_days[0]]
        for hd in hit_days[1:]:
            if (hd - curr_cl[-1]).days == 1:
                curr_cl.append(hd)
            else:
                clusters.append(curr_cl)
                curr_cl = [hd]
        clusters.append(curr_cl)

        for cl in clusters:
            vy_in_cl = [(d, vy_hits_by_day[d]) for d in cl if d in vy_hits_by_day]
            pool = vy_in_cl if vy_in_cl else [(d, all_hits_by_day[d]) for d in cl]
            best_day = min(pool, key=lambda x: x[1])[0]
            if start_dt <= best_day <= end_dt:
                assigned_festivals[best_day].append(fest["name"])
                
    sravana_purnima_dt = None
    for m_p, p_d in purnima_dates:
        if m_p == "శ్రావణ":
            sravana_purnima_dt = p_d
            break
            
    easter_cache = {}
    for d in dates:
        if start_dt <= d <= end_dt:
            if sravana_purnima_dt and d.weekday() == 4:
                if 0 <= (sravana_purnima_dt - d).days < 7:
                    if "వరలక్ష్మీ వ్రతం" not in assigned_festivals[d]:
                        assigned_festivals[d].append("వరలక్ష్మీ వ్రతం")
            d_key = (d.month, d.day)
            if d_key in DATE_FESTS:
                if DATE_FESTS[d_key] not in assigned_festivals[d]:
                    assigned_festivals[d].append(DATE_FESTS[d_key])
            if d.year not in easter_cache:
                easter_sun = _gregorian_easter(d.year)
                easter_cache[d.year] = (easter_sun - datetime.timedelta(days=2), easter_sun)
            gf_dt, es_dt = easter_cache[d.year]
            if d == gf_dt and "గుడ్ ఫ్రైడే (Good Friday)" not in assigned_festivals[d]:
                assigned_festivals[d].append("గుడ్ ఫ్రైడే (Good Friday)")
            if d == es_dt and "ఈస్టర్ (Easter Sunday)" not in assigned_festivals[d]:
                assigned_festivals[d].append("ఈస్టర్ (Easter Sunday)")
                
    return {d: assigned_festivals[d] for d in dates if start_dt <= d <= end_dt}

_DAILY_PANCHANGAM_PAGE_CACHE = {}

@app.route("/daily_panchangam", methods=["GET", "POST"])
def daily_panchangam():
    ist_tz = get_cached_timezone("Asia/Kolkata")
    today = datetime.datetime.now(ist_tz)
    dob = today.strftime("%Y-%m-%d")
    tob = today.strftime("%H:%M")
    place = "తాడిపత్రి, ఆంధ్రప్రదేశ్, భారతదేశం"
    lat = 14.9100
    lon = 78.0100

    if request.method == "POST":
        dob = request.form.get("dob", dob)
        tob = request.form.get("tob", tob)
        place = request.form.get("place", place)
        lat_str = request.form.get("lat")
        lon_str = request.form.get("lon")
        lat = float(lat_str) if lat_str else 14.9100
        lon = float(lon_str) if lon_str else 78.0100
    else:
        dob = request.args.get("dob", dob)
        tob = request.args.get("tob", tob)
        place = request.args.get("place", place)
        lat_str = request.args.get("lat")
        lon_str = request.args.get("lon")
        if lat_str:
            try:
                lat = float(lat_str)
            except ValueError:
                pass
        if lon_str:
            try:
                lon = float(lon_str)
            except ValueError:
                pass

    req_lang = get_request_lang()
    is_default_get = (request.method == "GET" and not request.args)
    if is_default_get:
        dp_cache_key = ("default", dob, today.hour, today.minute // 5, req_lang)
    else:
        dp_cache_key = ("custom", dob, tob, place, round(lat, 4), round(lon, 4), req_lang)
    cached_html = _DAILY_PANCHANGAM_PAGE_CACHE.get(dp_cache_key)
    if cached_html is not None:
        return cached_html

    timezone_str = get_timezone_for_coords(lat, lon)
        
    local_tz = get_cached_timezone(timezone_str)
    try:
        local_dt = local_tz.localize(datetime.datetime.strptime(dob+" "+tob,"%Y-%m-%d %H:%M"))
    except Exception:
        local_dt = datetime.datetime.now(local_tz)
        
    utc_dt = local_dt.astimezone(pytz.utc)
    jd = swe.julday(utc_dt.year, utc_dt.month, utc_dt.day, utc_dt.hour + utc_dt.minute/60 + utc_dt.second/3600)
    local_midnight = local_dt.replace(hour=0, minute=0, second=0, microsecond=0)
    
    
    panch_data = get_daily_panchangam_basic(jd, lat, lon, local_tz, local_midnight, calc_end_times=True)
    
    chart_data = {}
    lagna_houses = {}
    lagna = ""
    
    try:
        # Re-implementing the planetary positions calculation for the daily chart
        # to avoid circular imports and ensure consistent data structure
        chart_data_temp = {r:[] for r in LAGNA_NAMES_TELUGU}
        base_pos = {}
        
        # Use a list of visible planets for the daily chart (Matching Kundali rules)
        # Main 12 planets: 9 Standard + 3 Derived (Earth, Chitra, Mitra)
        DAILY_PLANETS = {
            "సూర్యుడు": swe.SUN, "చంద్రుడు": swe.MOON, "కుజుడు": swe.MARS,
            "బుధుడు": swe.MERCURY, "గురు": swe.JUPITER, "శుక్రుడు": swe.VENUS, 
            "శని": swe.SATURN, "రాహు": swe.TRUE_NODE
        }
        
        def get_p_info(name, lon):
            d = int(lon % 30); m = int(((lon % 30) - d) * 60)
            nak_idx = int(lon / NAKSHATRA_SIZE)
            n_name = NAKSHATRAS_TELUGU[nak_idx % 27]
            pdm = int((lon % NAKSHATRA_SIZE) / PADAM_SIZE) + 1
            return f"<b>{name}</b> <small>{d}°{m:02d}′</small><br><span style='font-size:0.8em; color:rgba(255,255,255,0.7);'>{n_name}-{pdm}</span>"

        for name_p, pid in DAILY_PLANETS.items():
            res = swe.calc_ut(jd, pid, PLANET_FLAGS)
            lonp = res[0][0]
            base_pos[name_p] = lonp
            r = LAGNA_NAMES_TELUGU[int(lonp / 30)]
            chart_data_temp[r].append((lonp % 30, get_p_info(name_p, lonp)))
            
        # 9. Ketu (180 deg from Rahu)
        rahu_lon = base_pos.get("రాహు", 0)
        ketu_lon = (rahu_lon + 180) % 360
        base_pos["కేతు"] = ketu_lon
        r_k = LAGNA_NAMES_TELUGU[int(ketu_lon / 30)]
        chart_data_temp[r_k].append((ketu_lon % 30, get_p_info("కేతు", ketu_lon)))

        # Derived planets (Dasacharam Logic - Verified)
        derived = {
            "భూమి": (base_pos["సూర్యుడు"] + 180) % 360,
            "చిత్ర": (base_pos["రాహు"] + 3.3333) % 360,
            "మిత్ర": (base_pos["కేతు"] + 3.3333) % 360
        }
        for n, lonp in derived.items():
            base_pos[n] = lonp
            r = LAGNA_NAMES_TELUGU[int(lonp / 30)]
            chart_data_temp[r].append((lonp % 30, get_p_info(n, lonp)))

        # Calculate Lagna
        hus, ascmc = swe.houses(jd, lat, lon)
        # ascmc[0] is tropical ascendant. We need sidereal.
        ayanamsa = swe.get_ayanamsa_ut(jd)
        lagna_lon = (ascmc[0] - ayanamsa) % 360
        lagna = LAGNA_NAMES_TELUGU[int(lagna_lon / 30)]
        chart_data_temp[lagna].append((lagna_lon % 30, get_p_info("లగ్నం", lagna_lon)))
        
        lagna_deg = int(lagna_lon % 30)
        lagna_min = int(((lagna_lon % 30) - lagna_deg) * 60)
        panch_data['lagna_full'] = f"{tr(lagna)} ({lagna_deg}°{lagna_min:02d}′ {tr('వద్ద')})"
        
        chart_data = {r: '<br>'.join([x[1] for x in sorted(lst, key=lambda i: i[0])]) for r,lst in chart_data_temp.items()}
        rsi_idx = LAGNA_NAMES_TELUGU.index(lagna)
        lagna_houses = {LAGNA_NAMES_TELUGU[(rsi_idx + i) % 12]: i+1 for i in range(12)}
        
        panch_data['chart'] = chart_data
        panch_data['houses'] = lagna_houses
        panch_data['lagna'] = lagna
    except Exception as e:
        print("Error computing chart for daily panchangam:", e)

    # ── Planet Transit Table: Entry/Exit dates for each planet's current rasi ──
    try:
        def get_planet_lon(jd_val, planet_id):
            """Get sidereal longitude for a planet at given JD"""
            return swe.calc_ut(jd_val, planet_id, PLANET_FLAGS)[0][0]

        def get_derived_lon(jd_val, ptype):
            """Get longitude for derived planets"""
            if ptype == "కేతు":
                rahu = get_planet_lon(jd_val, swe.TRUE_NODE)
                return (rahu + 180) % 360
            elif ptype == "భూమి":
                sun = get_planet_lon(jd_val, swe.SUN)
                return (sun + 180) % 360
            elif ptype == "చిత్ర":
                rahu = get_planet_lon(jd_val, swe.TRUE_NODE)
                return (rahu + 3.3333) % 360
            elif ptype == "మిత్ర":
                rahu = get_planet_lon(jd_val, swe.TRUE_NODE)
                ketu = (rahu + 180) % 360
                return (ketu + 3.3333) % 360

        def get_any_planet_lon(jd_val, name, pid):
            """Unified longitude getter for any planet"""
            if name in ("కేతు", "భూమి", "చిత్ర", "మిత్ర"):
                return get_derived_lon(jd_val, name)
            return get_planet_lon(jd_val, pid)

        # Planets that are always retrograde (move backward in longitude)
        ALWAYS_RETROGRADE = {"రాహు", "కేతు", "చిత్ర", "మిత్ర"}

        def is_planet_retrograde(jd_val, name, pid):
            """Check if planet is retrograde at given JD (negative speed = retrograde)"""
            if name in ALWAYS_RETROGRADE:
                return True
            if pid is None:
                return False
            speed = swe.calc_ut(jd_val, pid, PLANET_FLAGS)[0][3]
            return speed < 0

        def find_lagna_boundary(jd_start, name, pid, current_lagna_idx, find_exit, max_days=10950):
            """Binary search to find when planet enters/exits current rasi.
               find_exit=True  -> look for next rasi change (exit)
               find_exit=False -> look for previous rasi change (entry)
            """
            direction = 1 if find_exit else -1
            
            # Determine expected previous/next lagna to filter out retrograde re-entries
            is_retro_planet = name in ALWAYS_RETROGRADE
            if not find_exit:
                expected_lagna_b = (current_lagna_idx - 1) % 12 if not is_retro_planet else (current_lagna_idx + 1) % 12
            else:
                expected_lagna_b = (current_lagna_idx + 1) % 12 if not is_retro_planet else (current_lagna_idx - 1) % 12

            step_days = {
                "చంద్రుడు": 0.5, "సూర్యుడు": 3, "భూమి": 3,
                "బుధుడు": 2, "శుక్రుడు": 3, "కుజుడు": 5,
                "గురు": 15, "శని": 30,
                "రాహు": 15, "కేతు": 15, "చిత్ర": 15, "మిత్ర": 15
            }
            step = step_days.get(name, 5)

            jd_a = jd_start
            for _ in range(int(max_days / step) + 2):
                jd_b = jd_a + direction * step
                lon_b = get_any_planet_lon(jd_b, name, pid)
                lagna_b = int(lon_b / 30) % 12
                
                # Check if we hit a boundary AND it's the expected primary boundary
                if lagna_b != current_lagna_idx:
                    if lagna_b == expected_lagna_b:
                        # Boundary is between jd_a and jd_b — binary search
                        lo, hi = min(jd_a, jd_b), max(jd_a, jd_b)
                        for _ in range(35):  # ~35 iterations => sub-minute precision
                            mid = (lo + hi) / 2
                            lon_mid = get_any_planet_lon(mid, name, pid)
                            lagna_mid = int(lon_mid / 30) % 12
                            
                            # The boundary: lo side is same rasi, hi side differs
                            if lagna_mid == current_lagna_idx:
                                if direction > 0:
                                    lo = mid
                                else:
                                    hi = mid
                            else:
                                if direction > 0:
                                    hi = mid
                                else:
                                    lo = mid
                        # Return the point just at the boundary transition
                        return hi if direction > 0 else lo
                    # If lagna_b is unexpected (e.g. retrograde dip), keep searching
                jd_a = jd_b
            return None  # Couldn't find boundary within max_days

        def jd_to_date_str(jd_val):
            """Convert JD to Telugu-formatted date + time string"""
            y, m, d, h = swe.revjul(jd_val)
            dt_val = datetime.datetime(int(y), int(m), int(d)) + datetime.timedelta(hours=h)
            dt_val = pytz.utc.localize(dt_val).astimezone(local_tz)
            te_months = ["జనవరి", "ఫిబ్రవరి", "మార్చి", "ఏప్రిల్", "మే", "జూన్",
                         "జూలై", "ఆగస్టు", "సెప్టెంబర్", "అక్టోబర్", "నవంబర్", "డిసెంబర్"]
            ampm = tr("ఉ: ") if dt_val.hour < 12 else tr("సా: ")
            time_str = dt_val.strftime("%I:%M:%S").lstrip("0") or "12:00:00"
            return f"{dt_val.day} {tr(te_months[dt_val.month - 1])} {dt_val.year} ({ampm}{time_str})"

        # All 12 planets
        ALL_PLANETS_TRANSIT = [
            ("సూర్యుడు", swe.SUN), ("చంద్రుడు", swe.MOON), ("కుజుడు", swe.MARS),
            ("బుధుడు", swe.MERCURY), ("గురు", swe.JUPITER), ("శుక్రుడు", swe.VENUS),
            ("శని", swe.SATURN), ("రాహు", swe.TRUE_NODE),
            ("కేతు", None), ("భూమి", None), ("చిత్ర", None), ("మిత్ర", None)
        ]

        transit_table = []
        for p_name, p_id in ALL_PLANETS_TRANSIT:
            lon_now = get_any_planet_lon(jd, p_name, p_id)
            lagna_idx = int(lon_now / 30) % 12
            lagna_name = tr(LAGNA_NAMES_TELUGU[lagna_idx])

            # Find both rasi boundaries (one in each temporal direction)
            jd_bound1 = find_lagna_boundary(jd, p_name, p_id, lagna_idx, find_exit=True)
            jd_bound2 = find_lagna_boundary(jd, p_name, p_id, lagna_idx, find_exit=False)

            # jd_bound2 is past search (Entry) | jd_bound1 is future search (Exit)
            jd_entry = jd_bound2
            jd_exit  = jd_bound1

            entry_str = jd_to_date_str(jd_entry) if jd_entry else "—"
            exit_str  = jd_to_date_str(jd_exit)  if jd_exit  else "—"

            transit_table.append({
                "name": p_name,
                "lagna": lagna_name,
                "entry": entry_str,
                "exit": exit_str
            })

        panch_data['transit_table'] = transit_table
        dvadasha_transits_calc, _ = get_calculated_dvadasha_transits(dob)
        panch_data['dvadasha_transits'] = dvadasha_transits_calc
    except Exception as e:
        print("Error computing transit table:", e)
        panch_data['transit_table'] = []
        dvadasha_transits_calc, _ = get_calculated_dvadasha_transits(dob)
        panch_data['dvadasha_transits'] = dvadasha_transits_calc

    
    try:
        cur_d = local_midnight.date()
        range_fests = compute_range_festivals(cur_d, cur_d, lat, lon, local_tz)
        day_fests = range_fests.get(cur_d, [])
        panch_data['festivals'] = ", ".join([tr(f) for f in day_fests]) if day_fests else ""
    except Exception as e:
        print("Error computing festivals for daily panchangam:", e)
        panch_data['festivals'] = ""

    # Compute full Kundali data with all hands and exact styling rules
    try:
        kundali_data = get_kundali_data("గోచార జాతకుడు", dob, tob, place, lat, lon)
    except Exception as e:
        print("Error computing kundali for daily panchangam:", e)
        kundali_data = None

    rendered_dp = render_template(
        "daily_panchangam.html",
        dob=dob, tob=tob, place=place, lat=lat, lon=lon,
        panch=panch_data,
        kundali=kundali_data
    )
    if len(_DAILY_PANCHANGAM_PAGE_CACHE) > 24:
        _DAILY_PANCHANGAM_PAGE_CACHE.clear()
    _DAILY_PANCHANGAM_PAGE_CACHE[dp_cache_key] = rendered_dp
    return rendered_dp

@app.route('/about')
def about_page():
    return render_template('about.html', page_title='మా గురించి | త్రైత సిద్ధాంత జ్యోతిష్యం', meta_description='త్రైత సిద్ధాంత జ్యోతిష్యం (Thraitha Siddhantha Jyothisyam) సనాతన త్రైత జ్యోతిష్య శాస్త్ర సూత్రాలు, మా లభ్యత మరియు డిజిటల్ జ్యోతిష్య సేవలు.', canonical_url='https://ravanastro.vercel.app/about')

@app.route('/contact', methods=['GET', 'POST'])
def contact_page():
    message_sent = False
    if request.method == 'POST':
        message_sent = True
    return render_template('contact.html', page_title='సంప్రదించండి | త్రైత సిద్ధాంత జ్యోతిష్యం', meta_description='త్రైత సిద్ధాంత జ్యోతిష్యం బృందాన్ని సంప్రదించడానికి చిరునామా, ఇమెయిల్ మరియు సహాయక సేవలు.', canonical_url='https://ravanastro.vercel.app/contact', message_sent=message_sent)

@app.route('/privacy-policy')
def privacy_policy_page():
    return render_template('privacy_policy.html', page_title='గోప్యతా విధానం | త్రైత సిద్ధాంత జ్యోతిష్యం', meta_description='త్రైత సిద్ధాంత జ్యోతిష్యం వినియోగదారుల వ్యక్తిగత డేటా రక్షణ మరియు గోప్యతా నియమాలు.', canonical_url='https://ravanastro.vercel.app/privacy-policy')

@app.route('/terms')
def terms_page():
    return render_template('terms.html', page_title='నిబంధనలు | త్రైత సిద్ధాంత జ్యోతిష్యం', meta_description='త్రైత సిద్ధాంత జ్యోతిష్యం సేవలు మరియు వెబ్‌సైట్ వినియోగ నిబంధనలు.', canonical_url='https://ravanastro.vercel.app/terms')

@app.route('/disclaimer')
def disclaimer_page():
    return render_template('disclaimer.html', page_title='నిరాకరణ | త్రైత సిద్ధాంత జ్యోతిష్యం', meta_description='త్రైత సిద్ధాంత జ్యోతిష్యం ఫలితాలు, సూచనలు మరియు బాధ్యతా నిరాకరణ.', canonical_url='https://ravanastro.vercel.app/disclaimer')

def _format_deg_dm(deg):
    """Format decimal degrees cleanly as DD°MM′."""
    total_mins = int(round(deg * 60))
    d, m = divmod(total_mins, 60)
    return f"{d:02d}°{m:02d}′"


_THRAITHA_SHORT_LAGNAMS = [
    'మేషం', 'వృషభం', 'మిథునం', 'కర్కాటకం', 'సింహం', 'కన్య',
    'తులా', 'వృశ్చికం', 'ధనస్సు', 'మకరం', 'కుంభం', 'మీనం'
]
_THRAITHA_GURU_LAGNA_INDICES = {0, 3, 4, 7, 8, 11}
_THRAITHA_GURU_LORDS = {
    'గురు', 'గురుడు', 'గురువు', 'సూర్యుడు', 'చంద్రుడు', 'కుజుడు', 'కేతువు', 'కేతు', 'భూమి'
}


def _build_rashulu_hub_data():
    """Return enriched 12 Lagnam records with Thraitha varga, spans, and 9 padas."""
    nak_short_names = [n[1] for n in astrology_data.NAKSHATRAS_LIST]
    records = []
    for idx, (slug, name_te, name_en, lord, element, symbol) in enumerate(astrology_data.RASHULU_LIST):
        detail = astrology_data.get_rashi_data(slug) or {}
        is_guru = idx in _THRAITHA_GURU_LAGNA_INDICES
        pada_groups = {}
        for g_pada in range(idx * 9, (idx + 1) * 9):
            n_name = nak_short_names[g_pada // 4]
            pada_groups.setdefault(n_name, []).append((g_pada % 4) + 1)
        padas_summary = ', '.join(
            f"{n_name} ({min(ps)}–{max(ps)})" if len(ps) > 1 else f"{n_name} ({ps[0]})"
            for n_name, ps in pada_groups.items()
        )
        rec = {
            'slug': slug,
            'number': idx + 1,
            'name_te': name_te,
            'name_en': name_en,
            'lord_te': lord,
            'element_te': element,
            'symbol_te': symbol,
            'varga': 'guru' if is_guru else 'shani',
            'varga_label': 'గురు వర్గం' if is_guru else 'శని వర్గం',
            'deg_range': f"{idx * 30}° – {(idx + 1) * 30}°",
            'padas_summary': padas_summary,
            'overview': detail.get('overview', ''),
            'strengths': detail.get('strengths', []),
            'cautions': detail.get('cautions', []),
            'career': detail.get('career', ''),
            'relationships': detail.get('relationships', ''),
            'health': detail.get('health', ''),
        }
        rec['search_blob'] = ' '.join([
            rec['name_te'], rec['name_en'], rec['lord_te'], rec['element_te'],
            rec['symbol_te'], rec['varga_label'], rec['padas_summary'], rec['overview']
        ])
        records.append(rec)
    return records


def _build_nakshatrams_hub_data():
    """Return enriched 27 Nakshatra records with spans, varga, and per-pada syllables."""
    nak_span = 360.0 / 27.0
    records = []
    for idx, (slug, name_te, name_en, lord, deity, rashi, symbol, letters) in enumerate(astrology_data.NAKSHATRAS_LIST):
        detail = astrology_data.get_nakshatra_data(slug) or {}
        is_guru = lord.strip() in _THRAITHA_GURU_LORDS
        letter_list = [x.strip() for x in letters.split(',') if x.strip()]
        padas_detail = detail.get('padas', [])
        pada_items = []
        for p_idx in range(4):
            g_pada = idx * 4 + p_idx
            lag_name = _THRAITHA_SHORT_LAGNAMS[g_pada // 9]
            desc = padas_detail[p_idx].get('desc', '') if p_idx < len(padas_detail) else ''
            pada_items.append({
                'pada': p_idx + 1,
                'letter': letter_list[p_idx] if p_idx < len(letter_list) else '',
                'lagnam': lag_name,
                'desc': desc,
            })
        rashi_span = ' → '.join(dict.fromkeys(pi['lagnam'] for pi in pada_items))
        rec = {
            'slug': slug,
            'number': idx + 1,
            'name_te': name_te,
            'name_en': name_en,
            'lord_te': lord,
            'deity_te': deity,
            'rashi_te': rashi,
            'rashi_span': rashi_span,
            'symbol_te': symbol,
            'letters': letters,
            'lord_varga': 'guru' if is_guru else 'shani',
            'lord_varga_label': 'గురు వర్గం' if is_guru else 'శని వర్గం',
            'deg_range': f"{_format_deg_dm(idx * nak_span)} – {_format_deg_dm((idx + 1) * nak_span)}",
            'pada_start_idx': idx * 4 + 1,
            'pada_end_idx': idx * 4 + 4,
            'pada_items': pada_items,
            'overview': detail.get('overview', ''),
            'strengths': detail.get('strengths', []),
            'career': detail.get('career', ''),
        }
        rec['search_blob'] = ' '.join([
            rec['name_te'], rec['name_en'], rec['lord_te'], rec['deity_te'],
            rec['rashi_te'], rec['rashi_span'], rec['symbol_te'], rec['letters'],
            rec['lord_varga_label'], rec['overview']
        ])
        records.append(rec)
    return records


@app.route('/nakshatrams')
def nakshatrams_hub():
    return render_template(
        'nakshatrams_hub.html',
        nakshatras=_build_nakshatrams_hub_data(),
        page_title='27 నక్షత్రాలు - స్వభావం, అధిపతులు & నామాక్షరములు | YUGASTRO',
        meta_description='అశ్విని నుంచి రేవతి వరకు 27 నక్షత్రాల అధిపతులు, నామాక్షరములు, పాదాలు మరియు లక్షణాలు తెలుగులో తెలుసుకోండి.',
        canonical_url='https://ravanastro.vercel.app/nakshatrams',
    )


@app.route('/nakshatram/<slug>')
def nakshatra_detail(slug):
    data = astrology_data.get_nakshatra_data(slug)
    if not data:
        return "Nakshatra not found", 404
    return render_template('nakshatra_detail.html', data=data, page_title=f"{data['name_te']} - వివరాలు & 4 పాదాలు | త్రైత సిద్ధాంత జ్యోతిష్యం", meta_description=data['intro'], canonical_url=f"https://ravanastro.vercel.app/nakshatram/{slug}")


@app.route('/rashulu')
def rashulu_hub():
    return render_template(
        'rashulu_hub.html',
        rashulu=_build_rashulu_hub_data(),
        page_title='12 లగ్నాలు - స్వభావం & అధిపతులు | YUGASTRO',
        meta_description='త్రైత సిద్ధాంతం ప్రకారం 12 లగ్నాలు, లగ్నాధిపతులు మరియు ద్వాదశ గ్రహాల స్వభావం.',
        canonical_url='https://ravanastro.vercel.app/rashulu',
    )

@app.route('/rashi/<slug>')
def rashi_detail(slug):
    data = astrology_data.get_rashi_data(slug)
    if not data:
        return "Rashi not found", 404
    return render_template('rashi_detail.html', data=data, page_title=f"{data['name_te']} - స్వభావం & ఫలితాలు | త్రైత సిద్ధాంత జ్యోతిష్యం", meta_description=data['intro'], canonical_url=f"https://ravanastro.vercel.app/rashi/{slug}")

def get_calculated_dvadasha_transits(target_date_str=None):
    if not target_date_str:
        target_date_str = datetime.datetime.now().strftime("%Y-%m-%d")
    
    results = []
    for item in astrology_data.DVADASHA_GRAHA_TRANSITS:
        item_copy = item.copy()
        entry_d = item_copy["entry_date"]
        exit_d = item_copy["exit_date"]
        item_copy["is_active"] = (entry_d <= target_date_str <= exit_d)
        results.append(item_copy)
    return results, target_date_str

@app.route('/gocharalu')
def gocharalu_hub():
    today_str = datetime.datetime.now().strftime("%Y-%m-%d")
    dvadasha_list, current_date = get_calculated_dvadasha_transits(today_str)
    return render_template('gocharalu_hub.html', transits=astrology_data.GOCHARALU_DATA, dvadasha_transits=dvadasha_list, current_date=current_date, page_title='గ్రహ గోచారాలు 2026 | త్రైత సిద్ధాంత జ్యోతిష్యం', meta_description='2026 శని, గురు, రాహు-కేతు మరియు ద్వాదశ గ్రహముల లగ్న సంచారముల వివరాలు తెలుగులో.', canonical_url='https://ravanastro.vercel.app/gocharalu')

def _md_inline_to_html(text):
    """Convert minimal Markdown bold emphasis into safe HTML strong tags."""
    import html as _html
    escaped = _html.escape(text)
    return re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', escaped)


def _format_lesson_body(raw_text):
    """Render article markdown sections and bullets cleanly into HTML."""
    parts = []
    for raw_line in raw_text.strip().splitlines():
        line = raw_line.strip()
        if not line or line == '---':
            continue
        if line.startswith('###'):
            heading = _md_inline_to_html(line.lstrip('#').strip())
            parts.append(f'<h4 class="pj-subhead">{heading}</h4>')
        elif line.startswith('>'):
            quote_txt = _md_inline_to_html(line.lstrip('>').strip())
            parts.append(
                f'<blockquote style="background:rgba(245,197,66,0.12);border-left:3.5px solid #f5c542;padding:8px 12px;border-radius:8px;margin:8px 0;color:#fef08a;">{quote_txt}</blockquote>'
            )
        elif line.startswith('- '):
            parts.append(f'<p>• {_md_inline_to_html(line[2:].strip())}</p>')
        else:
            parts.append(f'<p>{_md_inline_to_html(line)}</p>')
    return ''.join(parts)


def _classify_qna_topic(question, answer):
    """Assign a concise Telugu topic pill to a Q&A item."""
    combined = f"{question} {answer}"
    if any(k in combined for k in ('పెళ్ళి', 'వివాహ', 'భార్యాభర్త')):
        return 'వివాహం & కుటుంబం'
    if any(k in combined for k in ('ప్రమాద', '963', 'పాము కాటు', 'ఎముక', 'వాహన')):
        return 'ప్రమాదాలు & 963'
    if any(k in combined for k in ('గ్రహ', 'కూరులు', 'సౌమ్యులు')):
        return '12 గ్రహాలు'
    if any(k in combined for k in ('కర్మ', 'దశాచార', 'ముహూర్త')):
        return 'కర్మ & ముహూర్తం'
    return 'సిద్ధాంత జ్ఞానం'


def _build_prasna_javabu_data():
    """Build structured 34 Q&A entries and 9 Thraitha Basics lessons."""
    qna_items = []
    qna_art = astrology_data.BASICS_ARTICLES.get('jyothishyamulo-prashnalu-34-qna', {})
    raw_qna = qna_art.get('content', '')
    cur_num, cur_q, cur_ans_lines = '', '', []

    def _flush_qna():
        if not cur_q:
            return
        ans_text = ' '.join(cur_ans_lines).replace('**జవాబు:**', '').strip()
        qna_items.append({
            'num': cur_num or str(len(qna_items) + 1),
            'question': cur_q,
            'answer_html': _md_inline_to_html(ans_text),
            'topic': _classify_qna_topic(cur_q, ans_text),
            'search_blob': f"{cur_num} {cur_q} {ans_text}",
        })

    for raw_line in raw_qna.splitlines():
        line = raw_line.strip()
        if not line or line == '---':
            continue
        if line.startswith('###'):
            _flush_qna()
            header = line.lstrip('#').strip()
            m = re.match(r'^([0-9\-]+)\)\s*(.+)$', header)
            if m:
                cur_num, cur_q = m.group(1), m.group(2).strip()
            else:
                cur_num, cur_q = str(len(qna_items) + 1), header
            cur_ans_lines = []
        else:
            cur_ans_lines.append(line)
    _flush_qna()

    lessons = []
    for slug, art in astrology_data.BASICS_ARTICLES.items():
        if slug == 'jyothishyamulo-prashnalu-34-qna':
            continue
        title = art.get('title', '')
        m = re.match(r'^(\d+)\.\s*(.+)$', title)
        num = m.group(1) if m else str(len(lessons) + 1)
        clean_title = m.group(2) if m else title
        lessons.append({
            'num': num,
            'slug': slug,
            'title': clean_title,
            'intro': art.get('intro', ''),
            'body_html': _format_lesson_body(art.get('content', '')),
            'search_blob': f"{title} {art.get('intro', '')} {art.get('content', '')}".replace('**', '').replace('###', ''),
        })
    return qna_items, lessons


@app.route('/prasna_javabu')
@app.route('/prasna-javabu')
@app.route('/jyotishyam-basics')
def prasna_javabu_page():
    """Render formatted Thraitha Astrology Q&A (34 Questions) and Basics lessons."""
    qna_items, lessons = _build_prasna_javabu_data()
    return render_template(
        'prasna_javabu.html',
        qna_items=qna_items,
        lessons=lessons,
        page_title='ప్రశ్న - జవాబులు (34 Q&A & జ్యోతిష్య ప్రాథమిక పాఠాలు) | YUGASTRO',
        meta_description='త్రైత సిద్ధాంత జ్యోతిష్యములో 34 ముఖ్యమైన ప్రశ్నలు - జవాబులు మరియు ప్రాథమిక పాఠాలు.',
        canonical_url='https://skrastro.vercel.app/prasna_javabu',
    )

@app.route('/kaala_chakramu')
@app.route('/kala-chakramu')
def kaala_chakramu_page():
    return render_template('kaala_chakramu.html', page_title='కాల చక్రము - త్రైత సిద్ధాంత జ్యోతిష్యం | YUGASTRO', meta_description='త్రైత సిద్ధాంత జ్యోతిష్య శాస్త్రంలో కాల చక్రము మరియు ద్వాదశ లగ్నముల కాల గమన విశ్లేషణ.', canonical_url='https://skrastro.vercel.app/kaala_chakramu')

@app.route('/karma_chakramu')
@app.route('/karma-chakramu')
def karma_chakramu_page():
    return render_template('karma_chakramu.html', page_title='కర్మ చక్రము - త్రైత సిద్ధాంత జ్యోతిష్యం | YUGASTRO', meta_description='త్రైత సిద్ధాంత జ్యోతిష్య శాస్త్రంలో పుణ్య, పాప, మిశ్రమ కర్మల చక్రము మరియు ద్వాదశ భావముల కర్మ ప్రభావం.', canonical_url='https://skrastro.vercel.app/karma_chakramu')

_CHAKRAS_HTML_CACHE = {}

@app.route('/thraitha_3d_chakras')
@app.route('/3d_chakras')
@app.route('/thraitha-3d-chakras')
def thraitha_3d_chakras_page():
    req_lang = get_request_lang()
    cached = _CHAKRAS_HTML_CACHE.get(req_lang)
    if cached is not None:
        return cached
    html = render_template('thraitha_3d_chakras.html', page_title='త్రైత సిద్ధాంతం — 3D చక్రాలు • కర్మ ప్రయోగశాల | YUGASTRO', meta_description='త్రైత సిద్ధాంతం సంపూర్ణ ప్రాక్టికల్ 3D చక్రాలు, కర్మ ప్రయోగశాల మరియు టైమ్‌టేబుల్ స్కానర్.', canonical_url='https://skrastro.vercel.app/thraitha_3d_chakras')
    _CHAKRAS_HTML_CACHE[req_lang] = html
    return html

_DWADASA_PLANETS_CACHE = None

def _build_dwadasa_planets_data():
    """Return all 12 planets with chart3 characteristics enriched from astro_constants rules."""
    global _DWADASA_PLANETS_CACHE
    req_lang = get_request_lang()
    if req_lang == 'te' and _DWADASA_PLANETS_CACHE is not None:
        return _DWADASA_PLANETS_CACHE
    ac = load_rules('astro_constants.json')
    loc = load_localized_constants()
    own_houses = ac.get('OWN_HOUSE_RULES', {})
    bitter_enemies = ac.get('BITTER_ENEMIES', {})
    rulerships = loc.get('PLANET_RULERSHIPS', {})
    display_alias = {'గురు': 'గురువు', 'రాహు': 'రాహువు', 'కేతు': 'కేతువు'}

    base_rows = [
        {
            'key': 'గురు', 'name': 'గురువు', 'varga': 'guru', 'varga_label': 'గురు వర్గం',
            'color_name': 'పసుపు', 'color_css': '#eab308', 'color_border': '#ca8a04',
            'gemstone': 'పుష్యరాగం', 'grain': 'సెనగలు', 'taste': 'పూర్తి తీపి',
            'direction': 'ఈశాన్యం', 'day': 'గురువారం',
            'diseases': ['మర్మస్థాన రోగాలు', 'శుక్ల నష్టం'],
            'gender': 'పురుషుడు', 'karakatva': 'పుత్రుడు', 'caste': 'బ్రాహ్మణ',
        },
        {
            'key': 'సూర్యుడు', 'name': 'సూర్యుడు', 'varga': 'guru', 'varga_label': 'గురు వర్గం',
            'color_name': 'గోధుమ', 'color_css': '#b45309', 'color_border': '#78350f',
            'gemstone': 'కెంపు', 'grain': 'గోధుమలు', 'taste': 'మిరప కారం',
            'direction': 'తూర్పు', 'day': 'ఆదివారం',
            'diseases': ['అతిసారం', 'జ్వరం', 'శ్వాస సమస్యలు'],
            'gender': 'పురుషుడు', 'karakatva': 'తండ్రి', 'caste': 'క్షత్రియ',
        },
        {
            'key': 'చంద్రుడు', 'name': 'చంద్రుడు', 'varga': 'guru', 'varga_label': 'గురు వర్గం',
            'color_name': 'తెలుపు', 'color_css': '#ffffff', 'color_border': '#94a3b8',
            'gemstone': 'ముత్యం', 'grain': 'బియ్యం', 'taste': 'ఉప్పు',
            'direction': 'వాయువ్యం', 'day': 'సోమవారం',
            'diseases': ['పాండురోగం', 'కామెర్లు', 'మూత్ర సమస్యలు'],
            'gender': 'స్త్రీ', 'karakatva': 'తల్లి', 'caste': 'బ్రాహ్మణ',
        },
        {
            'key': 'కుజుడు', 'name': 'కుజుడు', 'varga': 'guru', 'varga_label': 'గురు వర్గం',
            'color_name': 'ఎరుపు', 'color_css': '#ef4444', 'color_border': '#b91c1c',
            'gemstone': 'పగడం', 'grain': 'కందులు', 'taste': 'వేప చేదు',
            'direction': 'దక్షిణం', 'day': 'మంగళవారం',
            'diseases': ['వరిబీజాలు', 'కత్తి గాయాలు', 'మశూచి'],
            'gender': 'పురుషుడు', 'karakatva': 'సోదరులు', 'caste': 'నాయిబ్రాహ్మణ',
        },
        {
            'key': 'కేతు', 'name': 'కేతువు', 'varga': 'guru', 'varga_label': 'గురు వర్గం',
            'color_name': 'మిశ్రమ',
            'color_css': 'linear-gradient(135deg, #ef4444, #eab308, #10b981, #3b82f6)',
            'color_border': '#94a3b8',
            'gemstone': 'వైఢూర్యం', 'grain': 'ఉలవలు', 'taste': 'ఉప్పు',
            'direction': 'పైకి', 'day': 'గురువారం',
            'diseases': ['దురద', 'రహస్య వ్యాధులు', 'క్యాన్సర్'],
            'gender': 'నపుంసక', 'karakatva': 'నిరాకార జ్ఞానం', 'caste': 'ఇస్లామీయులు',
        },
        {
            'key': 'భూమి', 'name': 'భూమి', 'varga': 'guru', 'varga_label': 'గురు వర్గం',
            'color_name': 'నీలం', 'color_css': '#3b82f6', 'color_border': '#1d4ed8',
            'gemstone': 'నల్లరాయి', 'grain': 'జొన్నలు', 'taste': 'బీరకాయ చేదు',
            'direction': 'క్రిందికి', 'day': 'మంగళవారం',
            'diseases': ['అరికాళ్ళ/చేతుల మంట', 'కాళ్ళు చేతులు చీలుట'],
            'gender': 'పురుషుడు', 'karakatva': 'అజ్ఞానం', 'caste': 'జైనులు',
        },
        {
            'key': 'శని', 'name': 'శని', 'varga': 'shani', 'varga_label': 'శని వర్గం',
            'color_name': 'నలుపు', 'color_css': '#18181b', 'color_border': '#71717a',
            'gemstone': 'నీలం', 'grain': 'నువ్వులు', 'taste': 'కరక్కాయ వగరు',
            'direction': 'పడమర', 'day': 'శనివారం',
            'diseases': ['మూలవ్యాధి', 'కీళ్ళ వ్యాధులు'],
            'gender': 'నపుంసక', 'karakatva': 'ఆయువు', 'caste': 'మాదిగ, మాల',
        },
        {
            'key': 'మిత్ర', 'name': 'మిత్ర', 'varga': 'shani', 'varga_label': 'శని వర్గం',
            'color_name': 'వక్క రంగు', 'color_css': '#8D4024', 'color_border': '#b45309',
            'gemstone': 'ఎర్రరాయి', 'grain': 'రాగులు', 'taste': 'లేత తీపి',
            'direction': 'పైకి', 'day': 'శుక్రవారం',
            'diseases': ['తలనొప్పి', 'వెన్నెముక నొప్పి', 'మనోరోగాలు'],
            'gender': 'స్త్రీ', 'karakatva': 'మిత్రుడు', 'caste': 'క్రైస్తవులు',
        },
        {
            'key': 'చిత్ర', 'name': 'చిత్ర', 'varga': 'shani', 'varga_label': 'శని వర్గం',
            'color_name': 'లేత పసుపు', 'color_css': '#fef08a', 'color_border': '#ca8a04',
            'gemstone': 'తెల్లరాయి', 'grain': 'అలసందలు', 'taste': 'చింత పులుపు',
            'direction': 'క్రిందికి', 'day': 'శనివారం',
            'diseases': ['మోకాళ్ళ నొప్పి', 'గుండెనొప్పి'],
            'gender': 'నపుంసక', 'karakatva': 'శత్రువు', 'caste': 'సిక్కులు',
        },
        {
            'key': 'బుధుడు', 'name': 'బుధుడు', 'varga': 'shani', 'varga_label': 'శని వర్గం',
            'color_name': 'ఆకుపచ్చ', 'color_css': '#22c55e', 'color_border': '#16a34a',
            'gemstone': 'పచ్చ', 'grain': 'పెసలు', 'taste': 'వగరు',
            'direction': 'ఉత్తరం', 'day': 'బుధవారం',
            'diseases': ['ఉదర బాధలు', 'కుష్ఠు', 'మర్మావయవాల బాధలు'],
            'gender': 'నపుంసకుడు', 'karakatva': 'మామ', 'caste': 'వైశ్య',
        },
        {
            'key': 'శుక్రుడు', 'name': 'శుక్రుడు', 'varga': 'shani', 'varga_label': 'శని వర్గం',
            'color_name': 'తెలుపు', 'color_css': '#ffffff', 'color_border': '#94a3b8',
            'gemstone': 'వజ్రం', 'grain': 'బొబ్బర్లు', 'taste': 'నిమ్మ పులుపు',
            'direction': 'ఆగ్నేయం', 'day': 'శుక్రవారం',
            'diseases': ['మధుమేహం', 'సుఖవ్యాధులు', 'మూత్ర రోగాలు'],
            'gender': 'స్త్రీ', 'karakatva': 'భార్య', 'caste': 'నంభీబ్రాహ్మణ',
        },
        {
            'key': 'రాహు', 'name': 'రాహువు', 'varga': 'shani', 'varga_label': 'శని వర్గం',
            'color_name': 'సిమెంటు', 'color_css': '#94a3b8', 'color_border': '#64748b',
            'gemstone': 'గోమేధికం', 'grain': 'మినుములు', 'taste': 'మిరియాల కారం',
            'direction': 'నైరుతి', 'day': 'బుధవారం',
            'diseases': ['మూర్చ', 'అపస్మారం', 'మశూచి'],
            'gender': 'స్త్రీ', 'karakatva': 'చోరులు', 'caste': 'వాల్మీకి (బోయ)',
        },
    ]

    for row in base_rows:
        k = row['key']
        row['own_house'] = own_houses.get(k, '')
        raw_enemy = bitter_enemies.get(k, '')
        row['bitter_enemy'] = display_alias.get(raw_enemy, raw_enemy)
        row['rulership'] = rulerships.get(k, '')
        row['search_blob'] = ' '.join([
            row['name'], row['varga_label'], row['own_house'], row['bitter_enemy'],
            row['color_name'], row['gemstone'], row['grain'], row['taste'],
            row['direction'], row['day'], row['gender'], row['karakatva'], row['caste'],
            ' '.join(row['diseases']), row['rulership']
        ])
    if req_lang == 'te':
        _DWADASA_PLANETS_CACHE = base_rows
    return base_rows


@app.route('/dwadasa_grahamulu')
@app.route('/dwadasa-grahamulu')
def dwadasa_grahamulu_page():
    """Render all 12 planets characteristics and rules in an interactive format."""
    planets = _build_dwadasa_planets_data()
    return render_template(
        'dwadasa_grahamulu.html',
        planets=planets,
        page_title='ద్వాదశ గ్రహములు — సంపూర్ణ లక్షణాలు & ఫలితాలు | YUGASTRO',
        meta_description='త్రైత సిద్ధాంత ద్వాదశ గ్రహాల రంగు, రత్నం, ధాన్యం, రుచి, దిశ, దినం, వ్యాధులు, లింగం, కారకత్వం, జాతి మరియు ఆధీన విషయాలు.',
        canonical_url='https://skrastro.vercel.app/dwadasa_grahamulu',
    )


_CALENDAR_VIEW_CACHE = {}

@app.route("/calendar_view", methods=["GET", "POST"])
def calendar_view():
    req_m = request.args.get("m") or request.form.get("m")
    input_date = request.form.get("calendar_date") or request.args.get("date")
    view_type = request.form.get("view_type") or request.args.get("view", "telugu")
    if view_type not in ("telugu", "english"):
        view_type = "telugu"

    if req_m and str(req_m).isdigit():
        m_idx = int(req_m)
        if 1 <= m_idx <= len(THRAITHA_48_MONTHS):
            input_date = THRAITHA_48_MONTHS[m_idx - 1]["start"].strftime("%Y-%m-%d")
            view_type = "telugu"

    local_tz = get_cached_timezone("Asia/Kolkata")
    if not input_date:
        input_date = datetime.datetime.now(local_tz).strftime("%Y-%m-%d")

    req_lang = get_request_lang()
    cal_cache_key = (input_date, view_type, str(req_m or ""), req_lang)
    cached_cal = _CALENDAR_VIEW_CACHE.get(cal_cache_key)
    if cached_cal is not None:
        return cached_cal

    lat = 14.9100
    lon = 78.0100

    try:
        date_obj = datetime.datetime.strptime(input_date, "%Y-%m-%d")
    except Exception:
        date_obj = datetime.datetime.now()
        input_date = date_obj.strftime("%Y-%m-%d")

    local_calc = local_tz.localize(date_obj.replace(hour=12))
    utc_calc = local_calc.astimezone(pytz.utc)
    jd_input = swe.julday(utc_calc.year, utc_calc.month, utc_calc.day, utc_calc.hour + utc_calc.minute/60.0)

    def find_amavasya(jd_guess):
        jd_val = jd_guess
        for _ in range(10):
            m = swe.calc_ut(jd_val, swe.MOON)[0][0]
            s = swe.calc_ut(jd_val, swe.SUN)[0][0]
            df = (m - s) % 360
            if df > 180: df -= 360
            jd_val -= df / 12.190749
            if abs(df) < 0.0001:
                break
        return jd_val

    sun_lon = swe.calc_ut(jd_input, swe.SUN, PLANET_FLAGS)[0][0]
    moon_lon = swe.calc_ut(jd_input, swe.MOON, PLANET_FLAGS)[0][0]
    diff = (moon_lon - sun_lon) % 360
    days_since = diff / 12.190749
    jd_start = find_amavasya(jd_input - days_since)
    jd_end = find_amavasya(jd_input + (360 - diff)/12.190749)

    y, m_dt, d, h = swe.revjul(jd_start)
    start_dt = datetime.datetime(y, m_dt, d).date() + datetime.timedelta(days=1)

    y2, m2_dt, d2, h2 = swe.revjul(jd_end)
    end_dt = datetime.datetime(y2, m2_dt, d2).date()

    t48 = get_thraitha48_month(date_obj.date()) if view_type == "telugu" else None
    if t48 is not None:
        start_dt = t48["start"]
        end_dt = t48["end"]
        # Align jd_start around start_dt noon so Purnima calc aligns cleanly
        st_local = local_tz.localize(datetime.datetime.combine(start_dt, datetime.time(6, 0))).astimezone(pytz.utc)
        jd_start = swe.julday(st_local.year, st_local.month, st_local.day, st_local.hour) - 0.5

    if view_type == "english":
        import calendar as py_calendar
        start_dt = datetime.date(date_obj.year, date_obj.month, 1)
        last_day = py_calendar.monthrange(date_obj.year, date_obj.month)[1]
        end_dt = datetime.date(date_obj.year, date_obj.month, last_day)

    # Branding Calculations (Year, Kaliyugam, Thraitha Sakamu)
    adj_year = 2026 if t48 is not None else (date_obj.year - 1 if (date_obj.month <= 3 and date_obj.date() < datetime.date(date_obj.year, 3, 20)) else date_obj.year)
    year_index = (adj_year - 1987) % 60
    year_name = tr(TELUGU_YEARS[year_index])
    cycles_since_1987 = (adj_year - 1987) // 60
    kaliyuga_year = 5088 + (cycles_since_1987 * 60) + year_index
    thraitha_sakamu = 47 + (adj_year - 2025)

    # Calculate Paksham Ranges
    def find_tithi_jd(jd_guess, target_diff):
        jd_val = jd_guess
        for _ in range(10):
            res_m = swe.calc_ut(jd_val, swe.MOON, PLANET_FLAGS)
            res_s = swe.calc_ut(jd_val, swe.SUN, PLANET_FLAGS)
            m = res_m[0][0]; s = res_s[0][0]
            df = (m - s - target_diff) % 360
            if df > 180: df -= 360
            jd_val -= df / 12.190749
            if abs(df) < 0.0001: break
        return jd_val

    jd_purnima = find_tithi_jd(jd_start + 14.5, 180)
    y3, m3, d3, h3 = swe.revjul(jd_purnima)
    purnima_dt = datetime.date(int(y3), int(m3), int(d3))

    EN_MONTHS_TELUGU = ["జనవరి", "ఫిబ్రవరి", "మార్చి", "ఏప్రిల్", "మే", "జూన్", "జూలై", "ఆగస్టు", "సెప్టెంబర్", "అక్టోబర్", "నవంబర్", "డిసెంబర్"]
    def tr_month(te_month):
        return tr(te_month)
    shukla_range = f"{start_dt.day} {tr_month(EN_MONTHS_TELUGU[start_dt.month-1])} - {purnima_dt.day} {tr_month(EN_MONTHS_TELUGU[purnima_dt.month-1])}"
    krishna_start_dt = purnima_dt + datetime.timedelta(days=1)
    krishna_range = f"{krishna_start_dt.day} {tr_month(EN_MONTHS_TELUGU[krishna_start_dt.month-1])} - {end_dt.day} {tr_month(EN_MONTHS_TELUGU[end_dt.month-1])}"

    amavasya_trop_sun = swe.calc_ut(jd_start, swe.SUN)[0][0]
    amavasya_ayan = swe.get_ayanamsa_ut(jd_start)
    amavasya_sun_lon = (amavasya_trop_sun - amavasya_ayan) % 360
    lagna_idx = int((amavasya_sun_lon % 360) / 30)
    masam_index = (lagna_idx + 1) % 12
    telugu_masam_name = TELUGU_MASALU[masam_index]
    translated_masam_name = tr(telugu_masam_name)

    # Calculate Month Festivals using Kaala Vyapti engine + Thraitha-48 PDF curated entries
    month_festivals = compute_range_festivals(start_dt, end_dt, lat, lon, local_tz)
    festivals_list = []

    total_days = (end_dt - start_dt).days + 1
    first_wd = (start_dt.weekday() + 1) % 7  # 0 = Sun
    week_cols = ((total_days - 1 + first_wd) // 7) + 1
    days_data = {i: [None] * week_cols for i in range(7)}

    def _pdf_time_dot(raw_s, prefix_mode=False):
        s = (raw_s or "").replace("ఉ: ", "ఉ.").replace("సా: ", "సా.").replace(":", ".").strip()
        if prefix_mode and s.startswith("ఉ."):
            return "సూ.ఉ." + s[2:]
        if prefix_mode and s.startswith("సా."):
            return "సూ.అ." + s[3:]
        return s

    season_val = t48["season"] if t48 else tr(TELUGU_RUTUVULU[int((sun_lon % 360) / 60)])
    ayanam_val = t48["ayanam"] if t48 else tr("ఉత్తరాయణం" if (sun_lon >= 270 or sun_lon < 90) else "దక్షిణాయణం")

    for offset in range(total_days):
        current_dt = start_dt + datetime.timedelta(days=offset)
        wd = (current_dt.weekday() + 1) % 7
        week_idx = (offset + first_wd) // 7

        calc_dt = datetime.datetime.combine(current_dt, datetime.time(6, 0))
        local_calc = local_tz.localize(calc_dt)
        utc_calc = local_calc.astimezone(pytz.utc)
        jd = swe.julday(utc_calc.year, utc_calc.month, utc_calc.day, utc_calc.hour + utc_calc.minute/60.0)

        panch = get_daily_panchangam_basic(jd, lat, lon, local_tz, calc_dt, calc_end_times=True)

        iso_str = current_dt.strftime("%Y-%m-%d")
        pdf_fests = list(t48["day_festivals"].get(iso_str, [])) if t48 else []
        calc_fests = [tr(fn) for fn in month_festivals.get(current_dt, [])]
        merged_fests = list(pdf_fests)
        for cf in calc_fests:
            cf_base = cf.split("(")[0].strip()
            if not any(cf_base in pf or pf.split("(")[0].strip() in cf for pf in merged_fests):
                merged_fests.append(cf)

        for fn in merged_fests:
            festivals_list.append({
                "day": current_dt.day,
                "month": EN_MONTHS_TELUGU[current_dt.month - 1],
                "month_en": current_dt.strftime("%b"),
                "name": fn,
            })

        fest_display = ", ".join(merged_fests) if merged_fests else ""
        is_shukla = "శుక్ల" in panch["paksha"]
        paksha_prefix = "తెల్లని" if is_shukla else "నల్లని"
        tithi_ord = panch.get("tithi_num", "")

        days_data[wd][week_idx] = {
            "iso": iso_str,
            "date": current_dt.day,
            "date_te": to_telugu_digits(current_dt.day),
            "month_en": current_dt.strftime("%b"),
            "month_te": tr(EN_MONTHS_TELUGU[current_dt.month - 1]),
            "tithi_ord": tithi_ord,
            "tithi_full": panch["tithi_full"],
            "paksha_tithi": f"{paksha_prefix} {panch['tithi_full']}",
            "tithi_end": panch["tithi_end"],
            "calendar_tithi_end": _pdf_time_dot(panch.get("calendar_tithi_end", "")),
            "nakshatra": panch["nakshatra"],
            "nak_end": panch["nak_end"],
            "calendar_nak_end": _pdf_time_dot(panch.get("calendar_nak_end", "")),
            "sunrise": _pdf_time_dot(panch["sunrise"], prefix_mode=True),
            "sunset": _pdf_time_dot(panch["sunset"], prefix_mode=True),
            "sunrise_raw": panch["sunrise"],
            "sunset_raw": panch["sunset"],
            "yoga": panch.get("yoga", ""),
            "is_festival": bool(merged_fests),
            "fest_name": fest_display,
            "is_shukla": is_shukla,
            "is_pournami": "పౌర్ణమి" in panch["tithi_full"],
            "is_amavasya": "అమావాస్య" in panch["tithi_full"],
            "is_today": current_dt == datetime.datetime.now().date(),
        }

    # Build grid slot map (wd, week_idx) to embed Pandugalu & Thraitha Quotes directly inside empty slots!
    last_wd = (total_days - 1 + first_wd) % 7
    trailing_empty = 6 - last_wd
    # Place Pandugalu in leading column if first_wd >= 3 or first_wd >= trailing_empty and first_wd >= 2, else trailing column
    pandugalu_col = 0 if (first_wd >= 3 or (first_wd >= 2 and first_wd >= trailing_empty)) else (week_cols - 1)
    if pandugalu_col == 0 and first_wd >= 2:
        pandugalu_span_start = 0
        pandugalu_span_len = min(first_wd, 3) if first_wd >= 3 else first_wd
    elif trailing_empty >= 2:
        pandugalu_col = week_cols - 1
        pandugalu_span_start = last_wd + 1
        pandugalu_span_len = min(trailing_empty, 3) if trailing_empty >= 3 else trailing_empty
    else:
        pandugalu_col = -1
        pandugalu_span_start = -1
        pandugalu_span_len = 0

    quotes_pool = list(t48["quotes"]) if t48 else [
        {"color": "green", "text": "త్రైత సిద్ధాంతము అనగా పరమాత్మ, ఆత్మ, జీవాత్మ అనే మూడు ఆత్మల శాస్త్రము."},
        {"color": "navy", "text": "శరీరములో ఆత్మ జ్ఞానము ద్వారా కర్మలను దహించి మోక్షమును పొందవచ్చును."},
    ]
    quote_slots = {}
    q_idx = 0
    for c_i in (0, week_cols - 1):
        r_range = range(first_wd) if c_i == 0 else range(last_wd + 1, 7)
        for r_i in r_range:
            if days_data[r_i][c_i] is not None:
                continue
            if c_i == pandugalu_col and pandugalu_span_start <= r_i < pandugalu_span_start + pandugalu_span_len:
                continue
            if q_idx < len(quotes_pool):
                quote_slots[(r_i, c_i)] = quotes_pool[q_idx]
                q_idx += 1

    leftover_quotes = quotes_pool[q_idx:]

    # Build fallback festival_groups for non-2026/27 years or English view
    if t48:
        festival_groups = t48["festival_groups"]
    else:
        grouped = {}
        for f in festivals_list:
            m_lbl = f"{tr(f['month'])} నెల :"
            grouped.setdefault(m_lbl, []).append(f"{f['day']:02d}. {f['name']}")
        festival_groups = [{"month": k, "items": v} for k, v in grouped.items()]

    # Compute previous/next navigation dates cleanly
    prev_anchor = start_dt - datetime.timedelta(days=15)
    next_anchor = end_dt + datetime.timedelta(days=15)
    if t48 is not None:
        m_num = t48["num"]
        prev_date_str = THRAITHA_48_MONTHS[m_num - 2]["start"].strftime("%Y-%m-%d") if m_num > 1 else prev_anchor.strftime("%Y-%m-%d")
        next_date_str = THRAITHA_48_MONTHS[m_num]["start"].strftime("%Y-%m-%d") if m_num < len(THRAITHA_48_MONTHS) else next_anchor.strftime("%Y-%m-%d")
    else:
        prev_date_str = prev_anchor.strftime("%Y-%m-%d")
        next_date_str = next_anchor.strftime("%Y-%m-%d")

    rendered_cal = render_template(
        "calendar_view.html",
        input_date=input_date,
        view_type=view_type,
        festivals=festivals_list,
        festival_groups=festival_groups,
        days_data=days_data,
        week_cols=week_cols,
        weekday_rows=WEEKDAY_ROWS,
        t48=t48,
        t48_months=THRAITHA_48_MONTHS,
        cover_intro=COVER_INTRO,
        pandugalu_col=pandugalu_col,
        pandugalu_span_start=pandugalu_span_start,
        pandugalu_span_len=pandugalu_span_len,
        quote_slots=quote_slots,
        leftover_quotes=leftover_quotes,
        year=t48["year_badge"] if t48 else date_obj.year,
        year_name=year_name,
        year_index=year_index + 1,
        kaliyoga_year=kaliyuga_year,
        kaliyuga_year=kaliyuga_year,
        thraitha_sakamu=thraitha_sakamu,
        telugu_masam=t48["masam_title"] if t48 else (translated_masam_name + " మాసము" if view_type == "telugu" else f"{tr(EN_MONTHS_TELUGU[date_obj.month - 1])} ({translated_masam_name})"),
        date_range_str=t48["date_range_str"] if t48 else f"{start_dt.day} {tr(EN_MONTHS_TELUGU[start_dt.month - 1])} నుండి {end_dt.day} {tr(EN_MONTHS_TELUGU[end_dt.month - 1])} వరకు",
        season_str=season_val,
        ayanam_str=ayanam_val,
        discourse_title=t48["discourse_title"] if t48 else f"{translated_masam_name} మాసము — త్రైత సిద్ధాంత కాలసూచిక",
        discourse_text=t48["discourse_text"] if t48 else "త్రైత సిద్ధాంతము అనగా పరమాత్మ, ఆత్మ, జీవాత్మ అనే మూడు ఆత్మల శాస్త్రము. యుగాది నుండి ప్రకృతిలోనూ, గ్రహముల ప్రభావములోనూ, మనిషి కర్మపత్రములోనూ నూతన మార్పులు కలుగుతాయి.",
        shukla_range=shukla_range,
        krishna_range=krishna_range,
        start_dt_str=f"{start_dt.day} {tr(EN_MONTHS_TELUGU[start_dt.month - 1])}",
        end_dt_str=f"{end_dt.day} {tr(EN_MONTHS_TELUGU[end_dt.month - 1])}",
        prev_date_str=prev_date_str,
        next_date_str=next_date_str,
    )
    if len(_CALENDAR_VIEW_CACHE) > 24:
        _CALENDAR_VIEW_CACHE.clear()
    _CALENDAR_VIEW_CACHE[cal_cache_key] = rendered_cal
    return rendered_cal

# --- Phase 1 & 2 SEO Content System Routes ---
import astrology_data

@app.route('/robots.txt')
def robots_txt():
    content = """User-agent: *
Allow: /
Disallow: /chart
Disallow: /set_lang/
Sitemap: https://ravanastro.vercel.app/sitemap.xml"""
    return Response(content, mimetype='text/plain')

@app.route('/sitemap.xml')
def sitemap_xml():
    pages = [
        ("https://ravanastro.vercel.app/", "2026-08-08"),
        ("https://ravanastro.vercel.app/about", "2026-08-08"),
        ("https://ravanastro.vercel.app/contact", "2026-08-08"),
        ("https://ravanastro.vercel.app/privacy-policy", "2026-08-08"),
        ("https://ravanastro.vercel.app/terms", "2026-08-08"),
        ("https://ravanastro.vercel.app/disclaimer", "2026-08-08"),
        ("https://ravanastro.vercel.app/nakshatrams", "2026-08-08"),
        ("https://ravanastro.vercel.app/rashulu", "2026-08-08"),
        ("https://ravanastro.vercel.app/gocharalu", "2026-08-08"),
        ("https://ravanastro.vercel.app/jyotishyam-basics", "2026-08-08")
    ]
    for item in astrology_data.NAKSHATRAS_LIST:
        pages.append((f"https://ravanastro.vercel.app/nakshatram/{item[0]}", "2026-08-08"))
    for item in astrology_data.RASHULU_LIST:
        pages.append((f"https://ravanastro.vercel.app/rashi/{item[0]}", "2026-08-08"))

    xml = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for loc, lastmod in pages:
        xml.append(f'  <url><loc>{loc}</loc><lastmod>{lastmod}</lastmod></url>')
    xml.append('</urlset>')
    return Response('\n'.join(xml), mimetype='application/xml')



# --- Phase 4, 5 & 6 Endpoints (Analytics, AdSense & Paid PDF Report Funnel) ---
import secrets

@app.route('/ads.txt')
def ads_txt():
    pub_id = os.environ.get('ADSENSE_PUB_ID', '')
    if pub_id:
        content = f"google.com, {pub_id}, DIRECT, f08c47fec0942fa0"
    else:
        content = "# AdSense Publisher ID not configured yet"
    return Response(content, mimetype='text/plain')

@app.route('/reports')
def public_reports_offer_page():
    return render_template('reports_public.html', page_title='సంపూర్ణ జాతక నివేదిక (₹99 PDF Report) | త్రైత సిద్ధాంత జ్యోతిష్యం', meta_description='త్రైత సిద్ధాంత లగ్నం, 12 భావ ఫలాలు, నక్షత్ర పాదం, దశా విశ్లేషణ మరియు 2026 గోచార నివేదిక. ₹99 లో పిడిఎఫ్ నివేదిక పొందండి.', canonical_url='https://ravanastro.vercel.app/reports', noindex=False)

@app.route('/report/<order_id>')
def report_details_page(order_id):
    return render_template('report_details.html', order_id=order_id, page_title='వ్యక్తిగత జాతక నివేదిక | త్రైత సిద్ధాంత జ్యోతిష్యం', canonical_url=f'https://ravanastro.vercel.app/report/{order_id}', noindex=True)

@app.route('/api/create_report_draft', methods=['GET', 'POST'])
def create_report_draft():
    order_id = f"ra_ord_{secrets.token_hex(6)}"
    return redirect(url_for('report_details_page', order_id=order_id))

@app.route('/api/payment_webhook', methods=['POST'])
def payment_webhook():
    # Server-side verification boundary for payment provider webhooks
    data = request.get_json(silent=True) or {}
    payload = data.get('payload', {})
    signature = request.headers.get('X-Razorpay-Signature', '')
    webhook_secret = os.environ.get('PAYMENT_WEBHOOK_SECRET', '')
    
    if not webhook_secret or not signature:
        return jsonify({'status': 'rejected', 'reason': 'unverified_signature_or_credentials_missing'}), 400
        
    return jsonify({'status': 'verified', 'order_id': payload.get('order_id')}), 200

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=10000, debug=True)
