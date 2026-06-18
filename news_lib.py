from google import genai
import json
from newsapi import NewsApiClient
from datetime import datetime, timedelta
import sqlite3
from urllib.parse import urlparse
import requests
from datetime import timezone
import re
import textstat
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer
import pandas as pd
from bs4 import BeautifulSoup
import os

GEMINI_KEY_EXPANSION = ''
GEMINI_KEY_EVALUATION = '' 
NEWS_API_KEY = ''

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(CURRENT_DIR, "DATABASE", "multimedia.db")


nlp = None
analyzer = None

def get_semantic_anchor(keywords_list, age_group, emotion):
    """
    Naudoja Gemini, kad suformuluotų 'Semantinį Inkarą' – visiškai abstraktų ir universalų.
    """
    sorted_keywords = sorted(keywords_list, key=lambda x: x['priority'], reverse=True)
    prio_details = ", ".join([f"{k['word']}" for k in sorted_keywords])
    
    prompt = f"""You are a master of semantic analysis and human psychology.
Your task is to synthesize a single, strict "Semantic Anchor" sentence. This anchor will serve as the absolute baseline for evaluating whether a news article is perfectly suited for a specific user.

Context:
- User Keywords: "{prio_details}"
- User Demographic (Age/Gender): "{age_group}"
- User Emotion: "{emotion}"

Instructions for your thought process (Internal Logic):
1. Core Subject: Distill the literal factual topic from the User Keywords. What is the actual real-world entity, industry, or concept?
2. Demographic Resonance: Filter this topic through the lens of the User Demographic. How does this specific demographic typically interact with or find value in this topic?
3. Emotional Alignment: Adjust the angle to match the User Emotion. What tone or perspective satisfies this emotional state?
4. Threat Detection (Exclusion): Anticipate the most likely ways a basic search engine would misinterpret these keywords (e.g., confusing a brand with a common noun, fiction with reality, or delivering a depressing angle when the user wants a positive one).

Output Requirement:
Write exactly ONE descriptive sentence that defines the perfect article for this user context. 
The sentence MUST explicitly state what to FOCUS ON (the intersection of topic, demographic, and emotion) and what to STRICTLY EXCLUDE (the anticipated misinterpretations, irrelevant noise, or conflicting tones).

Return ONLY the anchor sentence. Do not include your internal logic, explanations, or any other text.
"""

    try:
        client = genai.Client(api_key=GEMINI_KEY_EXPANSION)
        response = client.models.generate_content(model='gemini-2.5-pro', contents=prompt)
        ai_anchor = response.text.strip()
        print(f"\n[AI Inkaras Sukurtas]: {ai_anchor}")
        return ai_anchor
    except Exception as e:
        print(f"Klaida generuojant Semantini Inkara: {e}")
        return "Looking for articles strictly matching the keywords and emotional state."

def calculate_complexity(text, user_group):
    if not text: return 5.0
    target_levels = {
        "Child Boy": 5, "Child Girl": 5, "Family": 8,
        "Teenager Boy": 9, "Teenager Girl": 9,
        "Grandfather": 10, "Grandmother": 10,
        "Man": 11, "Woman": 11
    }
    target_level = target_levels.get(user_group, 8) 
    try:
        real_level = textstat.flesch_kincaid_grade(text)
        diff = abs(real_level - target_level)
        score = 10 - diff
        return max(0.0, min(10.0, round(score, 1)))
    except Exception:
        return 5.0

def calculate_certainty(text):
    if not text: return 5.0
    doubt_words = ['maybe', 'probably', 'likely', 'might', 'could', 'perhaps', 'unsure', 'unclear', 'guess', 'assume']
    score = 10.0
    text_lower = text.lower()
    words_in_text = text_lower.split()
    for word in doubt_words:
        count = words_in_text.count(word)
        score -= (1.5 * count)
        
    facts_count = 0
    numbers = re.findall(r'\b\d+\b', text)
    facts_count += len(numbers)
    months_pattern = r'\b(?:January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\b'
    months = re.findall(months_pattern, text, re.IGNORECASE)
    facts_count += len(months)
    proper_nouns = re.findall(r'(?<![.?!]\s)\b[A-Z][a-z]+\b', text)
    facts_count += len(proper_nouns)
    score += (0.5 * facts_count)
    return max(0.0, min(10.0, round(score, 1)))

def calculate_sentiment(text):
    global analyzer
    if not text: return 5.0
    if analyzer is None:
        analyzer = SentimentIntensityAnalyzer()
    sentiment_dict = analyzer.polarity_scores(text)
    compound = sentiment_dict['compound'] 
    score = (compound + 1) * 5
    return round(score, 1)

def get_user_location_by_ip():
    try:
        response = requests.get('http://ip-api.com/json/', timeout=5)
        data = response.json()
        if data['status'] == 'success':
            return data['country'], data['city']
        else: return None, None
    except Exception:
        return None, None

import requests
import urllib3
from bs4 import BeautifulSoup

def extract_full_text(url):
    """Ištraukia tikrąjį straipsnio tekstą, išvalydamas svetainės 'šiukšles'."""
    # Išjungiame saugumo įspėjimus konsolėje, kurie atsiranda naudojant verify=False
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
    
    try:
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
        }
        # Pridedame verify=False, kad būtų ignoruojama SSL sertifikato klaida
        response = requests.get(url, headers=headers, timeout=10, verify=False)
        soup = BeautifulSoup(response.content, 'html.parser')
        
        # Toliau seka jūsų turimas valymo kodas...
        for tech_stuff in soup(['script', 'style', 'nav', 'header', 'footer', 'aside', 'form']):
            tech_stuff.decompose()

        paragraphs = soup.find_all('p')
        cleaned_paragraphs = []
        noise_keywords = ['cookie', 'privacy policy', 'terms of service', 'subscribe', 'follow us']

        for p in paragraphs:
            txt = p.get_text().strip()
            if len(txt) > 60:
                if not any(noise.lower() in txt.lower() for noise in noise_keywords):
                    if txt[0].isupper():
                        cleaned_paragraphs.append(txt)
        
        return "\n\n".join(cleaned_paragraphs)
        
    except Exception as e:
        print(f"Klaida valant tekstą iš {url}: {e}")
        return ""

def calculate_urgency(published_at_str):
    if not published_at_str: return 5  
    try:
        published_time = datetime.strptime(published_at_str, '%Y-%m-%dT%H:%M:%SZ')
        published_time = published_time.replace(tzinfo=timezone.utc)
        now = datetime.now(timezone.utc)
        diff = now - published_time
        hours_diff = diff.total_seconds() / 3600

        if hours_diff <= 1: return 10
        elif hours_diff <= 4: return 9
        elif hours_diff <= 12: return 8
        elif hours_diff <= 24: return 7
        elif hours_diff <= 48: return 5
        elif hours_diff <= 168: return 3
        else: return 1
    except Exception:
        return 5

def calculate_proximity(text, user_country, user_city):
    if not text: return 3 
    text_lower = text.lower()
    if user_country and user_country.lower() in text_lower: return 10
    if user_city and user_city.lower() in text_lower: return 10
    regional_keywords = ['baltic', 'europe', 'eu', 'latvia', 'estonia', 'poland']
    for keyword in regional_keywords:
        if keyword in text_lower: return 7
    return 3

def get_authority_score(url):
    parsed_url = urlparse(url)
    domain = parsed_url.netloc.replace('www.', '')
    
    # Apibrėžiame naują kelią iki multimedia.db
    # 'r' raidė prieš kabutes padeda Windows sistemai teisingai suprasti pasviruosius brūkšnius
    # db_path = r'DATABASE\multimedia.db' 
    
    # Naudojame naują kintamąjį jungiantis
    conn = sqlite3.connect(DB_PATH) 
    cursor = conn.cursor()
    
    cursor.execute('SELECT authority_score, is_verified FROM Sources WHERE domain = ?', (domain,))
    result = cursor.fetchone()
    
    if result:
        score, is_verified = result[0], result[1]
    else:
        score = 5
        is_verified = 0
        cursor.execute('INSERT INTO Sources (domain, authority_score, is_verified) VALUES (?, ?, ?)', 
                       (domain, score, is_verified))
        conn.commit()
        print(f"  [DB] Naujas šaltinis užregistruotas multimedia.db: {domain}")
        
    conn.close()
    return score, domain, is_verified

def evaluate_semantics_with_llm(top_articles, semantic_anchor):
    articles_to_evaluate = top_articles[:30]
    articles_text = ""
    for idx, article in enumerate(articles_to_evaluate):
        description = article.get('description') or 'No description available'
        articles_text += f"ID: {idx}\nTitle: {article['title']}\nDescription: {description}\n\n"

    prompt = f"""
You are an expert news analyst acting as a strict gatekeeper. 

Here is the "Semantic Anchor" (the golden rule) for the user's current needs:
"{semantic_anchor}"

Evaluate the following articles on a scale of 0 to 10 based on these parameters. 
CRITICAL RULE: If an article violates the core essence of the Semantic Anchor (e.g., it is about tech companies like Apple when the user wants pure fashion), its 'cognitive_match' score MUST BE 0.

Parameters:
1. Impact: Real-world consequences.
2. Novelty: How new or unique the information is.
3. Human Interest: Emotional appeal and relatability.
4. Conflict/Resolution: Presence of tension or path to a solution.
5. Longevity: How long this story will remain relevant.
6. Visual/Narrative Strength: How easily the story translates into a narrative.
7. Cognitive Match: How perfectly the story aligns with the Semantic Anchor (0 if it's a completely wrong industry/context).

Articles to evaluate:
{articles_text}

Return ONLY a valid JSON array of objects. Format exactly like this:
[
  {{"id": 0, "impact": 7, "novelty": 5, "human_interest": 8, "conflict": 6, "longevity": 4, "visual_strength": 7, "cognitive_match": 9}}
]
"""
    try:
        client = genai.Client(api_key=GEMINI_KEY_EVALUATION)
        response = client.models.generate_content(model='gemini-2.5-pro', contents=prompt)
        clean_text = response.text.strip().removeprefix('```json').removesuffix('```').strip()
        return json.loads(clean_text)
    except Exception as e:
        print(f"Klaida vertinant semantika: {e}")
        return None

def search_english_news(keywords_list, user_group, emotion="Happy"):
    print(f"\nPerduota amžiaus grupė: {user_group}")
    newsapi = NewsApiClient(api_key=NEWS_API_KEY)
    words = [item['word'] for item in keywords_list]
    
    if not words: 
        return [], pd.DataFrame()

    # SUKURIAME SEMANTINĮ INKARĄ
    semantic_anchor = get_semantic_anchor(keywords_list, user_group, emotion)
    
    user_words_str = ", ".join([f"{k['word']} ({k['priority']})" for k in keywords_list])
    print(f"\nVartotojo įvesti raktažodžiai: {user_words_str}")
    print("=" * 100 + "\n")

    # PAPRASTA PAIEŠKA TIK PAGAL VARTOTOJO ŽODŽIUS
    base_query = " AND ".join([f'"{k["word"]}"' if " " in k["word"] else k["word"] for k in keywords_list])
    base_query_or = " OR ".join([f'"{k["word"]}"' if " " in k["word"] else k["word"] for k in keywords_list])
    query = base_query
    
    end_date = datetime.now()
    # (Toliau kodas lieka toks pat, koks buvo...)
    start_date = end_date - timedelta(days=30)
    from_date_str = start_date.strftime('%Y-%m-%d')
    to_date_str = end_date.strftime('%Y-%m-%d')

    user_country, user_city = get_user_location_by_ip()

    try:
        response = newsapi.get_everything(
            q=query, language='en', sort_by='relevancy',
            from_param=from_date_str, to=to_date_str, page_size=30
        )
        articles = response.get('articles', [])

        # ATSARGINĖ PAIEŠKA (jei AND sąlyga neranda rezultatų, bandome OR)
        if len(articles) < 3:
            print(f"LOG: Per mazai rezultatu ({len(articles)}). Bandome svelnesne paieska su OR...")
            response = newsapi.get_everything(
                q=base_query_or, language='en', sort_by='relevancy',
                from_param=from_date_str, to=to_date_str, page_size=10
            )
            articles = response.get('articles', [])

        if not articles: 
            return [], pd.DataFrame()

        # --- PATAISYMAS 2: Jei straipsnių nerasta, grąžiname tuščius objektus ---
        if not articles: 
            return [], pd.DataFrame()

        processed_articles = []
        for article in articles:
            title = article.get('title', '')
            url = article.get('url', '')
            published_at = article.get('publishedAt', '')
            description = article.get('description', '')
            full_text = f"{title} {description}"

            auth_score, domain, _ = get_authority_score(url)
            urgency_score = calculate_urgency(published_at)
            proximity_score = calculate_proximity(full_text, user_country, user_city)
            complexity_score = calculate_complexity(full_text, user_group)
            certainty_score = calculate_certainty(full_text)
            sentiment_score = calculate_sentiment(full_text)

            total_score = auth_score + urgency_score + proximity_score + complexity_score + certainty_score + sentiment_score

            processed_articles.append({
                'title': title,
                'description': description, 
                'url': url,
                'auth_score': auth_score,
                'urgency_score': urgency_score,
                'proximity_score': proximity_score,
                'complexity_score': complexity_score,
                'certainty_score': certainty_score,
                'sentiment_score': sentiment_score,
                'total_base_score': round(total_score, 1)
            })

        llm_results = evaluate_semantics_with_llm(processed_articles, semantic_anchor)
        llm_dict = {item['id']: item for item in llm_results} if llm_results else {}

        df_data = []
        for idx, article in enumerate(processed_articles):
            row = {
                'Title': article['title'],
                'URL': article['url'],
                'Summary': article['description'],
                'Base_Aut': article['auth_score'],
                'Base_Urg': article['urgency_score'],
                'Base_Prx': article['proximity_score'],
                'Base_Cmp': article['complexity_score'],
                'Base_Crt': article['certainty_score'],
                'Base_Snt': article['sentiment_score'],
                'Total_Base': article['total_base_score']
            }
            
            llm_data = llm_dict.get(idx, {})
            row['AI_Imp'] = llm_data.get('impact', 0)
            row['AI_Nov'] = llm_data.get('novelty', 0)
            row['AI_Hum'] = llm_data.get('human_interest', 0)
            row['AI_Con'] = llm_data.get('conflict', 0)
            row['AI_Lon'] = llm_data.get('longevity', 0)
            row['AI_Vis'] = llm_data.get('visual_strength', 0)
            row['AI_Cog'] = llm_data.get('cognitive_match', 0)
            
            ai_sum = sum([row['AI_Imp'], row['AI_Nov'], row['AI_Hum'], row['AI_Con'], row['AI_Lon'], row['AI_Vis'], row['AI_Cog']])
            row['AI_Total'] = ai_sum
            
            # 1. Pirmiausia paskaičiuojame standartinį reitingą
            row['Final_Rating'] = round(article['total_base_score'] + ai_sum, 1)
            
            # 2. Uždėdame VETO: jei AI sako, kad tema neatitinka (balas 0, 1 ar 2), reitingas anuliuojamas
            if row['AI_Cog'] < 3:
                row['Final_Rating'] = 0.0
            
            df_data.append(row)

        df = pd.DataFrame(df_data)
        
        # --- ŠIUKŠLIADĖŽĖ: Fiziškai ištriname visus atmestus straipsnius ---
        df = df[df['Final_Rating'] > 0.0]
        
        # Surikiuojame likusius (gerus) straipsnius
        df = df.sort_values(by='Final_Rating', ascending=False).reset_index(drop=True)
        
        # Saugiklis: Jei po valymo neliko NĖ VIENO gero straipsnio
        if df.empty:
            print("LOG: Visi rasti straipsniai buvo atmesti AI vertintojo kaip šiukšlės.")
            return [], df

        print("\nTraukiami TOP 5 naujienų pilni tekstai...")
        top_5_news = []
        for index, row in df.head(5).iterrows():
            extracted_text = extract_full_text(row['URL'])
            
            # Saugus teksto apdorojimas (apsauga nuo 'int' klaidų)
            full_text_str = str(extracted_text).strip() if extracted_text is not None else ""
            
            if not full_text_str or len(full_text_str) < 150:
                final_content = (f"Nepavyko užkrauti pilno straipsnio teksto.\n\n"
                                 f"SANTRAUKA:\n{row['Summary']}\n\n"
                                 f"SKAITYTI ŠALTINYJE:\n{row['URL']}")
            else:
                final_content = full_text_str

            top_5_news.append({
                'Title': row['Title'],
                'URL': row['URL'],
                'Summary': row['Summary'],
                'Final_Rating': row['Final_Rating'],
                'Full_Text': final_content
            })
            
        return top_5_news, df

    except Exception as e:
        # --- PATAISYMAS 3: Net ir klaidos atveju grąžiname tai, ko tikisi main.py ---
        print(f"KLAIDA PAIEŠKOS CIKLE: {e}")
        return [], pd.DataFrame()


def get_article_text_safe(url, fallback_snippet=""):
    """
    Saugus straipsnio teksto ištraukimas su apsauga nuo tuščių langų.
    Jei pilno teksto nėra, grąžinamas atsarginis aprašymas (snippet).
    """
    try:
        # Pridedame headers, kad serveris mus matytų kaip standartinę naršyklę, o ne botą
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
        }
        response = requests.get(url, headers=headers, timeout=10)
        response.raise_for_status()
        
        # Naudojame BeautifulSoup HTML analizei
        soup = BeautifulSoup(response.content, 'html.parser')
        
        # Ištraukiame tekstą iš visų <p> (paragrafų) žymų
        paragraphs = soup.find_all('p')
        article_text = " ".join([p.get_text().strip() for p in paragraphs if p.get_text().strip()])
        
        # Turinio patikra: ar surinkome bent 200 simbolių?
        if len(article_text) < 200:
            # Jei tekstas per trumpas (paywall, lazy load ir pan.), naudojame snippet'ą
            if fallback_snippet and len(fallback_snippet) > 10:
                return f"{fallback_snippet}\n\n[Daugiau informacijos šaltinyje: {url}]"
            else:
                return f"Nepavyko automatiškai užkrauti pilno teksto (gali būti mokamas turinys arba apsaugotas puslapis).\n\nNuoroda į straipsnį: {url}"
        
        return article_text

    except Exception as e:
        print(f"Klaida traukiant naujieną iš {url}: {e}")
        # Apsauga nuo programos lūžimo tinklo klaidos atveju
        if fallback_snippet:
            return f"{fallback_snippet}\n\n[Skaityti šaltinyje: {url}]"
        return f"Svetainė nepasiekiama.\nNuoroda: {url}"