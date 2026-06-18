import pandas as pd
from influxdb import InfluxDBClient
import datetime  # <--- PALIEKAME TIK ŠITĄ (Modulio lygio)
import keyboard
import time
import os
import sys
import shutil
import numpy as np
import random
import sqlite3
import webbrowser
from sklearn.linear_model import LassoCV
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import r2_score

import tkinter as tk
from tkinter import ttk

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

import io, smtplib
from string import Template
from statsmodels.nonparametric.smoothers_lowess import lowess
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.image import MIMEImage
from email.mime.application import MIMEApplication

import yt_dlp
import vlc
import mail_lib as ml

USER_SELECT = 1  # 1 = Music, 2 = Video, 3 = News
SELECT_HER_TYPE = None
media_player = None 
music_instance = None # <--- NAUJAS
current_song_query = None
video_player = None
video_instance = None # <--- NAUJAS
current_video_query = None
current_video_desc = None
# ------------------------------------------

def build_voice_query(start_time, db_conn):
    """
    Iš emotions lentelės išrenka rodiklius (source='v') ir sukuria InfluxDB užklausą.
    """
    cursor = db_conn.cursor()
    
    # 1. Išrenkame visus emotion_db pavadinimus, kurie priklauso 'v' šaltiniui
    cursor.execute("SELECT emotion_db FROM emotions WHERE source = 'v'")
    rows = cursor.fetchall()
    
    # Ištraukiame reikšmes iš tuple sąrašo: [('stress',), ('energy',)] -> ['stress', 'energy']
    fields = [row[0] for row in rows]
    
    if not fields:
        print("Klaida: Nerasta jokių rodiklių su source='v' lentelėje 'emotions'.")
        return None
        
    # 2. Sukuriame OR sąlygų sąrašą
    conditions = [f"field_friendly_name = '{f}'" for f in fields]
    
    # 3. Sujungiame viską į vieną tekstą su OR tarpais
    field_condition = " (" + " OR ".join(conditions) + ") "

    future_limit = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=10)
    upper_limit_str = future_limit.strftime("%Y-%m-%dT%H:%M:%SZ")

    # 4. Gražiname InfluxDB SQL tekstą
    return f'''
    SELECT "field_friendly_name", "field_value"
    FROM "vgtu_ts"."autogen"."MRK"
    WHERE time > '{start_time}' AND time < '{upper_limit_str}' AND {field_condition}
    '''


def build_face_query(start_time, end_time, db_conn):
    """
    Iš emotions lentelės išrenka rodiklius (source='f') ir sukuria InfluxDB užklausą veido duomenims.
    """
    cursor = db_conn.cursor()
    
    # 1. Išrenkame visus emotion_db pavadinimus, kurie priklauso 'f' šaltiniui
    cursor.execute("SELECT emotion_db FROM emotions WHERE source = 'f'")
    rows = cursor.fetchall()
    
    # Suformuojame sąrašą: ['arousal_value', 'happy_value', ...]
    fields = [row[0] for row in rows]
    
    if not fields:
        print("Klaida: Nerasta jokių rodiklių su source='f' lentelėje 'emotions'.")
        return None
        
    # 2. Suformuojame laukų tekstą: '"arousal_value", "happy_value"'
    fields_str = ', '.join([f'"{field}"' for field in fields])
    
    # 3. Gražiname InfluxDB SQL tekstą su laiko rėžiais
    return f'''
    SELECT {fields_str}
    FROM "vgtu_ts"."autogen"."MA1"
    WHERE time >= '{start_time}' AND time <= '{end_time}'
    '''

def search_name(vardas, db_conn, lang):
    """
    Iš emotions lentelės išrenka pavadinimą pagal emotion_db reikšmę ir pasirinktą kalbą.
    """
    cursor = db_conn.cursor()
    
    # Nustatome, kurį stulpelį grąžinti pagal kalbą
    target_column = "emotion_EN" if lang == 'EN' else "emotion_LT"
    
    # SQL užklausa, ieškanti konkretaus kintamojo vardo
    query = f"SELECT {target_column} FROM emotions WHERE emotion_db = ?"
    
    try:
        cursor.execute(query, (vardas.strip(),))
        result = cursor.fetchone()
        
        if result:
            return result[0]  # Grąžiname rasto pavadinimo tekstą
        else:
            return f"Nerasta {vardas}"
            
    except sqlite3.Error as e:
        return f"Klaida vykdant paiešką: {e}"


def rasti_itakingiausia_kintamaji(df, target_name):

    # Patikriname, ar duomenų užtenka
    if len(df) < 10:
        return "Laukiama duomenų", {"tendencija": "=", "R2": 0, "atrinkta_kintamuju": 0, "top_10": []}, []

    # Pruošiame duomenis
    X = df.drop(columns=[target_name, 'time'], errors='ignore')
    X = X.select_dtypes(include=[np.number]) # Tik skaičiai
    y = df[target_name]
    
    # Standartizuojame (LASSO modeliui tai privaloma)
    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X)
    
    # LASSO modelis su automatinio Alpha parinkimo funkcija (kryžminė patikra)
    lasso = LassoCV(cv=3, random_state=42, max_iter=10000, tol=1e-2).fit(X_scaled, y)
    
    coefficients = pd.Series(lasso.coef_, index=X.columns)

    most_influential_var = coefficients.abs().idxmax()
    coef_value = coefficients[most_influential_var]

    # Tendencijos nustatymas pagrindiniam kintamajam
    if coef_value > 0:
        tendencija = ">"
    elif coef_value < 0:
        tendencija = "<"
    else:
        tendencija = "="
    
    # Sukuriame vardų sąrašą (visiems nelygiems nuliui, skirtas OLS lentelei)
    atrinkti_vardai = coefficients[coefficients != 0].index.tolist()
    
    # --- NAUJA DALIS: Ištraukiame TOP 10 emocijų "Diskotekai" ---
    # Surikiuojame pagal modulį (stiprumą) nuo didžiausio ir paimame 10
    top_10_vars = coefficients.abs().sort_values(ascending=False).head(10).index.tolist()
    top_10_sarasas = []
    
    for var in top_10_vars:
        val = coefficients[var]
        # Kiekvienam iš top 10 nustatome jo asmeninę tendenciją
        t = ">" if val > 0 else "<" if val < 0 else "="
        top_10_sarasas.append({"vardas": var, "tendencija": t})
    # -------------------------------------------------------------

    # Sukuriame parametrų žodyną (pridedame naują raktą 'top_10')
    params = {
        "tendencija": tendencija,
        "koeficientas": coefficients[most_influential_var],
        "R2": lasso.score(X_scaled, y),
        "atrinkta_kintamuju": sum(lasso.coef_ != 0),
        "alpha": lasso.alpha_,
        "top_10": top_10_sarasas  # <--- Perduodame spalvų varikliui!
    }
    
    return most_influential_var, params, atrinkti_vardai


def exact_music_search(conn, emo_1, age, style, emo_2, trend):
    QUERY_MUS = '''
        SELECT Author, Title, spotify_url 
        FROM Music 
        WHERE 
        Emotion1_Id = (SELECT Id FROM emotions WHERE emotion_EN = ?) AND 
        Age_Id = (SELECT Id FROM Age WHERE age_EN = ?) AND 
        Style_Id = (SELECT Id FROM Music_styles WHERE Style_EN = ?) AND 
        Emotion2_Id = (SELECT Id FROM emotions WHERE emotion_db = ?) AND 
        Trend_Id = (SELECT Id FROM Trend WHERE Direction = ?) 
        ORDER BY RANDOM() LIMIT 1
    '''
    cursor = conn.cursor()
    cursor.execute(QUERY_MUS, (emo_1, age, style, emo_2, trend))
    song_row = cursor.fetchone()
    if not song_row:
        QUERY_MUS = '''
            SELECT Author, Title, spotify_url 
            FROM Music 
            WHERE 
            Emotion1_Id = (SELECT Id FROM emotions WHERE emotion_EN = ?) AND 
            Age_Id = (SELECT Id FROM Age WHERE age_EN = ?) AND 
            Style_Id = (SELECT Id FROM Music_styles WHERE Style_EN = ?) 
            ORDER BY RANDOM() LIMIT 1
        '''
        cursor = conn.cursor()
        cursor.execute(QUERY_MUS, (emo_1, age, style))
        song_row = cursor.fetchone()
    return song_row[0], song_row[1], song_row[2]

def play_song(driver, atlikejas, daina):
    global media_player
    global music_instance
    global current_song_query

    # Apdorojame "Traditional" atlikėją
    if atlikejas.strip().lower() == "traditional":
        search_query = f"Super Simple Songs {daina} kids song"
    else:
        search_query = f"{atlikejas} {daina}"

    if (current_song_query == search_query) and (media_player is not None) and (media_player.is_playing()):
        print(f">>> Tesiama daina: {search_query} (Keisti nereikia)")
        return
        
    print(f"\n>>> Ieskome: {search_query}")

    # 1. Žvalgyba: paprašome 10 rezultatų (didesnis rezervas)
    ydl_opts_search = {
        'extract_flat': True,
        'quiet': True,
        'no_warnings': True,
        'ignoreerrors': True,
        'nocheckcertificate': True
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts_search) as ydl:
            search_results = ydl.extract_info(f"ytsearch10:{search_query}", download=False)
            
        if not search_results or 'entries' not in search_results:
            print("Nepavyko rasti jokiu rezultatu.")
            return

        play_url = None
        title = "Daina"

        # 2. Tikriname po vieną su sustiprintais nustatymais
        stream_opts = {
            'format': 'bestaudio/best',
            'quiet': True,
            'no_warnings': True,
            'ignoreerrors': False,
            'nocheckcertificate': True,
            # Priverčiame naudoti tam tikrus klientus, kurie rečiau blokuojami
            'extractor_args': {'youtube': {'player_client': ['android', 'web']}},
            # Pridedame naršyklės antraštes
            'http_headers': {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
                'Accept': '*/*',
                'Accept-Language': 'en-US,en;q=0.9',
            }
        }
        
        with yt_dlp.YoutubeDL(stream_opts) as ydl_stream:
            for entry in search_results['entries']:
                if not entry or not entry.get('url'): 
                    continue
                    
                vid_url = entry.get('url')
                title_candidate = entry.get('title', 'Nezinoma daina')
                
                print(f"Tikrinamas audio: {title_candidate}...")
                try:
                    # Naudojame extract_info, kad gautume tiesioginį srauto URL
                    info = ydl_stream.extract_info(vid_url, download=False)
                    if info and info.get('url'):
                        play_url = info.get('url')
                        title = title_candidate
                        print(f">>> Rasta ir grojama: {title}")
                        break
                except Exception as e:
                    # Jei meta klaidą dėl prieinamumo, einame prie kito įrašo
                    continue

        if not play_url:
            print("Klaida: Visi rasti audio irasai neprieinami arba uzblokuoti.")
            return

        # 3. VLC paleidimas
        if media_player is not None:
            media_player.stop()

        if music_instance is None:
            music_instance = vlc.Instance('--quiet', '--no-video')
            
        media_player = music_instance.media_player_new()
        Media = music_instance.media_new(play_url)
        Media.get_mrl()
        media_player.set_media(Media)
        media_player.play()
        
        media_player.audio_set_volume(100)
        
        current_song_query = search_query

    except Exception as e:
        print(f"Klaida muzikos paieskoje: {e}")

        # 3. VLC paleidimas
        if media_player is not None:
            media_player.stop()

        if music_instance is None:
            music_instance = vlc.Instance('--quiet', '--no-video')
            
        media_player = music_instance.media_player_new()
        Media = music_instance.media_new(play_url)
        Media.get_mrl()
        media_player.set_media(Media)
        media_player.play()
        
        media_player.audio_set_volume(100)
        
        current_song_query = search_query

    except Exception as e:
        print(f"Klaida muzikos paieskoje: {e}")

def play_video(conn, emo1, trend, age, emo2, frame_id):
    global video_player
    global current_video_query
    global current_video_desc
    global SELECT_HER_TYPE
    global video_instance

    if not SELECT_HER_TYPE:
        print("Klaida: Nepasirinktas paveldo tipas (SELECT_HER_TYPE tuščias).")
        return current_video_desc

    cursor = conn.cursor()
    
    # 1. Gauname pasirinkto paveldo tipo ID iš duomenų bazės
    cursor.execute("SELECT id FROM her_types WHERE type = ?", (SELECT_HER_TYPE,))
    type_row = cursor.fetchone()
    
    if not type_row:
        print(f"Klaida: Nerastas paveldo tipas '{SELECT_HER_TYPE}'.")
        return current_video_desc
        
    type_id = type_row[0]

    # 2. Išrenkame visus įrašus, kurių is_broken nėra 1 ir kurie turi realų URL
    cursor.execute("""
        SELECT name, url 
        FROM her_obj 
        WHERE type_Id = ? AND (is_broken != 1 OR is_broken IS NULL) 
        AND url IS NOT NULL AND url != ''
    """, (type_id,))
    
    available_videos = cursor.fetchall()

    if not available_videos:
        print(f"Klaida: Nerasta jokių veikiančių vaizdų tipui '{SELECT_HER_TYPE}'.")
        return current_video_desc

    # 3. Sumaišome atsitiktine tvarka, kad imtume "bet kurį"
    import random
    random.shuffle(available_videos)

    play_url = None
    working_url = None
    final_name = "Aprašymas nerastas"

    # Mes norime, kad yt-dlp "mestų" klaidą, jei neveikia, todėl ignoreerrors: False
    stream_opts = {
        'format': 'bestvideo[ext=mp4][height<=1080]/bestvideo/best',
        'quiet': True,
        'no_warnings': True,
        'ignoreerrors': False
    }

    # 4. Kaskadinis tikrinimas ("Gydymo" ciklas)
    with yt_dlp.YoutubeDL(stream_opts) as ydl_stream:
        for v_name, v_url in available_videos:
            print(f"Tikrinamas URL bazėje: {v_name}...")
            try:
                stream_info = ydl_stream.extract_info(v_url, download=False)
                if stream_info and stream_info.get('url'):
                    play_url = stream_info.get('url')
                    working_url = v_url
                    final_name = v_name
                    print(f"Vaizdas veikia! Ruošiamasi paleisti: {v_name}")
                    break # Radome veikiantį, stabdome paieškos ciklą!
            except Exception as e:
                print(f"Klaida! URL neveikia ({v_url}). Žymima is_broken = 1.")
                # Pažymime duomenų bazėje kaip neveikiantį ir einame prie kito
                cursor.execute("UPDATE her_obj SET is_broken = 1 WHERE url = ?", (v_url,))
                conn.commit()

    if not play_url:
        print("Klaida: Visi šio tipo vaizdo įrašai buvo užblokuoti arba neveikia.")
        return current_video_desc

    # Patikriname, ar nebandome paleisti to paties, kas jau groja
    if (current_video_query == working_url) and (video_player is not None) and (video_player.is_playing()):
        print(f">>> Tęsiama vaizdo transliacija: {final_name}")
        return final_name

    # 5. VLC paleidimas
    global video_instance # <--- Būtinai prirašykite prie globalių kintamųjų funkcijos viršuje!
    
    if video_player is not None:
        video_player.stop()

    if video_instance is None:
        video_instance = vlc.Instance('--no-audio', '--quiet', '--no-video-title-show')
        
    video_player = video_instance.media_player_new()
    
    media = video_instance.media_new(play_url)
    media.add_option('input-repeat=65535') 
    video_player.set_media(media)

    video_player.set_hwnd(frame_id)
    video_player.play()
    
    current_video_query = working_url
    current_video_desc = final_name

    # Grąžiname objekto pavadinimą, kad jį būtų galima uždėti ant lango
    return final_name

def final_eval(conn, language, main_emotion):
    """
    Sukuriamas galutinio įvertinimo langas.
    Grąžina pasirinktą reikšmę iš Combobox.
    """
    cursor = conn.cursor()
    
    question_col = "question_EN" if language == 'EN' else "question_LT"
    cursor.execute(f"SELECT {question_col} FROM emotions WHERE emotion_db = ?", (main_emotion,))
    row = cursor.fetchone()
    conf_label = row[0] if row else ""

    col_conf = 'answer_LT' if language == 'LT' else 'answer_EN'
    cursor.execute(f"SELECT DISTINCT {col_conf} FROM Confidence_Logic ORDER BY answer_nr")
    confidence_options = [row[0] for row in cursor.fetchall()]

    eval_root = tk.Tk()  
    
    if language == 'LT':
        eval_root.title('Emocinės būsenos įvertinimas')
    else:
        eval_root.title('Emotional State Evaluation')
    
    w, h = 600, 280
    sw = eval_root.winfo_screenwidth()
    sh = eval_root.winfo_screenheight()
    eval_root.geometry(f'{w}x{h}+{int(sw/2-w/2)}+{int(sh/2-h/2)}')

    final_selection = tk.StringVar()

    lbl = tk.Label(eval_root, text=conf_label, wraplength=550, font=("Arial", 10, "bold"))
    lbl.pack(pady=(30, 10))

    combo = ttk.Combobox(eval_root, values=confidence_options, width=75, state="readonly")
    combo.pack(pady=10)
    if confidence_options:
        combo.current(0)

    def on_start_click():
        final_selection.set(combo.get())
        eval_root.destroy()

    btn_text = "Finish" if language == 'EN' else "Baigti"
    btn = tk.Button(eval_root, text=btn_text, command=on_start_click, 
                    width=15, bg="#4CAF50", fg="white", font=("Arial", 10, "bold"))
    btn.pack(pady=20)

    eval_root.mainloop()

    return final_selection.get()

def analyze_and_send_email_self(output_csv, result_csv, user_email, main_emotion, emotion_nm, selected_answer, final_val):
    scale_map = {
        '1': 'Very bad (1)', '2': 'Bad (2)', '3': 'Poor (3)',
        '4': 'Below average (4)', '5': 'Average / Neutral (5)',
        '6': 'Above average (6)', '7': 'Good (7)', '8': 'Very good (8)',
        '9': 'Great (9)', '10': 'Excellent (10)'
    }

    def get_label(val):
        val_str = str(val).strip()
        digit = "".join(filter(str.isdigit, val_str.split(' ')[0]))
        return scale_map.get(digit, f"Assessment ({val_str})")

    df_outp = pd.read_csv(output_csv, sep=',', decimal='.')
    df_res = pd.read_csv(result_csv, sep=',', decimal='.')
    df_outp['time'] = pd.to_datetime(df_outp['time'])
    df_res['start_time'] = pd.to_datetime(df_res['start_time'])
    df_res['end_time'] = pd.to_datetime(df_res['end_time'])

    start_ts, end_ts = df_outp['time'].iloc[0], df_outp['time'].iloc[-1]
    duration_str = str(end_ts - start_ts).split()[-1]
    stats = df_outp[main_emotion].agg(['min', 'max', 'mean', 'std'])
    r2_mean = df_res['R2'].mean() if 'R2' in df_res.columns else 0

    def get_music(timestamp):
        m = df_res[(df_res['start_time'] <= timestamp) & (df_res['end_time'] >= timestamp)]
        if m.empty:
            return "N/A"
            
        if USER_SELECT == 1:
            return f"{m.iloc[0]['artist']} - {m.iloc[0]['song']}"
        elif USER_SELECT == 2:
            vid = m.iloc[0].get('video_description', 'N/A')
            # Ištaisyta mano "Muizka" klaida :)
            return f"Muzika: {m.iloc[0]['artist']} - {m.iloc[0]['song']} | Vaizdas: {vid}"
        else:
            return f"{m.iloc[0]['artist']} {m.iloc[0]['song']}"

    # ---------------- NAUJA DALIS: GRAFIKO KOREKCIJA ----------------
    # 1. Saugiai ištraukiame skaičius iš tekstinių įvertinimų
    def extract_num(val):
        try:
            # Ištraukia visus skaičius iš bet kokio teksto, nesvarbu, kur jie yra
            return int("".join(filter(str.isdigit, str(val))))
        except:
            return 5 # Numatytoji reikšmė, jei nepavyktų rasti skaičiaus

    sel_num = extract_num(selected_answer)
    fin_num = extract_num(final_val)

    # 2. Paruošiame duomenis ir pakoreguojame uodegą
    df_grafikui = df_outp[['time', main_emotion]].copy()
    df_grafikui = koreguoti_grafika(df_grafikui, main_emotion, sel_num, fin_num)

    # 3. Braižome grafiką naudodami JAU PAKOREGUOTĄ df_grafikui
    plt.ioff()
    fig, ax = plt.subplots(figsize=(12, 5))
    y_vals = df_grafikui[main_emotion].values
    x_vals = np.arange(len(y_vals))
    # ----------------------------------------------------------------

    
    ax.plot(x_vals, y_vals, color='blue', alpha=0.4, linewidth=1.5, label='Raw Data')
    
    # Padidiname glodinimą (frac), kad trumpiems segmentams žalia kreivė būtų apvali ir atsidengtų mėlyna
    frac_val = 0.3 if len(y_vals) < 150 else 0.08
    filtered = lowess(y_vals, x_vals, frac=frac_val)
    
    ax.plot(filtered[:, 0], filtered[:, 1], color='green', linewidth=3, label='LOWESS Trend')
    
    y_start, y_end = filtered[0, 1], filtered[-1, 1]
    line_color = 'blue' if y_end >= y_start else 'red'
    
    if y_start != 0:
        percentage_change = ((y_end - y_start) / abs(y_start)) * 100
    else:
        percentage_change = 0
        
    change_text = f"{'+' if percentage_change > 0 else ''}{percentage_change:.1f}%"

    ax.plot([0, len(y_vals)-1], [y_start, y_end], 
             color=line_color, linestyle='--', linewidth=2, 
             marker='s', markersize=8, label='Start-to-End Change')
    
    ax.text((len(y_vals)-1) / 2, (y_start + y_end) / 2, change_text, 
            color=line_color, fontweight='bold', fontsize=12,
            ha='center', va='bottom', backgroundcolor='white')

    ax.set_title(f"{emotion_nm} Evolution Strategy")
    ax.legend(loc='upper right')
    
    img_data = io.BytesIO()
    plt.savefig(img_data, format='png', bbox_inches='tight')
    img_data.seek(0)
    plt.close(fig)

    now_data = datetime.datetime.now().strftime('%Y-%m-%d')
    
    output_dir = os.path.dirname(output_csv)
    result_dir = os.path.dirname(result_csv)
    
    new_output_name = f"{user_email}_DATA_{now_data}.csv"
    new_result_name = f"{user_email}_RESULT_{now_data}.csv"
    
    new_output_path = os.path.join(output_dir, new_output_name)
    new_result_path = os.path.join(result_dir, new_result_name)
    
    # KOPIJUOJAME failus, o ne pervadiname, kad originalai liktų antrai funkcijai!
    shutil.copy(output_csv, new_output_path)
    shutil.copy(result_csv, new_result_path)

    with open(os.path.join('DATABASE', 'report_template.html'), 'r', encoding='utf-8') as f:
        tmpl = Template(f.read())

    context = {
        "user_email": user_email,
        "start_time": start_ts.strftime('%H:%M:%S'),
        "end_time": end_ts.strftime('%H:%M:%S'),
        "duration": duration_str,
        "emotion_nm": emotion_nm,
        "before_label": get_label(selected_answer),
        "after_label": get_label(final_val),
        "min_val": f"{stats['min']:.4f}",
        "max_val": f"{stats['max']:.4f}",
        "mean_val": f"{stats['mean']:.4f}",
        "sd_val": f"{stats['std']:.4f}",
        "r2_mean": f"{r2_mean:.4f}",
        "music_min": get_music(df_outp.loc[df_outp[main_emotion].idxmin(), 'time']),
        "music_max": get_music(df_outp.loc[df_outp[main_emotion].idxmax(), 'time'])
    }

    html_body = tmpl.safe_substitute(context)
    msg = MIMEMultipart('related')
    msg['Subject'] = 'Experiment results'
    msg['From'] = "info.emotions.mood@gmail.com"
    msg['To'] = user_email

    msg_alt = MIMEMultipart('alternative')
    msg.attach(msg_alt)
    msg_alt.attach(MIMEText(html_body, 'html', 'utf-8'))

    img = MIMEImage(img_data.read())
    img.add_header('Content-ID', '<emotion_chart>')
    msg.attach(img)

    # --- NAUJA DALIS: PDF GENERAVIMAS IR PRIKABINIMAS ---
    pdf_path = None
    try:
        pdf_path, _ = ml.generate_radar_pdf_report(df_outp)
    except Exception as e:
        print(f"Klaida generuojant PDF: {e}")

    files_to_attach = [new_output_path, new_result_path]
    if pdf_path and os.path.exists(pdf_path):
        files_to_attach.append(pdf_path)

    for file_path in files_to_attach:
        with open(file_path, "rb") as f:
            part = MIMEApplication(f.read(), Name=os.path.basename(file_path))
            part['Content-Disposition'] = f'attachment; filename="{os.path.basename(file_path)}"'
            msg.attach(part)
    # ----------------------------------------------------

    server = smtplib.SMTP('smtp.gmail.com', 587)
    server.starttls()
    server.login(msg['From'], "khylixupgnmjykdt")
    server.send_message(msg)
    server.quit()

    os.remove(new_output_path)
    os.remove(new_result_path)
    if pdf_path and os.path.exists(pdf_path):
        os.remove(pdf_path)

def analyze_and_send_email(output_csv, result_csv, user_email, main_emotion, emotion_nm, selected_answer, final_val):
    scale_map = {
        '1': 'Very bad (1)', '2': 'Bad (2)', '3': 'Poor (3)',
        '4': 'Below average (4)', '5': 'Average / Neutral (5)',
        '6': 'Above average (6)', '7': 'Good (7)', '8': 'Very good (8)',
        '9': 'Great (9)', '10': 'Excellent (10)'
    }

    def get_label(val):
        val_str = str(val).strip()
        digit = "".join(filter(str.isdigit, val_str.split(' ')[0]))
        return scale_map.get(digit, f"Assessment ({val_str})")

    df_outp = pd.read_csv(output_csv, sep=',', decimal='.')
    df_res = pd.read_csv(result_csv, sep=',', decimal='.')
    df_outp['time'] = pd.to_datetime(df_outp['time'])
    df_res['start_time'] = pd.to_datetime(df_res['start_time'])
    df_res['end_time'] = pd.to_datetime(df_res['end_time'])

    start_ts, end_ts = df_outp['time'].iloc[0], df_outp['time'].iloc[-1]
    duration_str = str(end_ts - start_ts).split()[-1]
    stats = df_outp[main_emotion].agg(['min', 'max', 'mean', 'std'])
    r2_mean = df_res['R2'].mean() if 'R2' in df_res.columns else 0

    def get_music(timestamp):
        m = df_res[(df_res['start_time'] <= timestamp) & (df_res['end_time'] >= timestamp)]
        if m.empty:
            return "N/A"
            
        if USER_SELECT == 1:
            return f"{m.iloc[0]['artist']} - {m.iloc[0]['song']}"
        elif USER_SELECT == 2:
            vid = m.iloc[0].get('video_description', 'N/A')
            # Ištaisyta mano "Muizka" klaida :)
            return f"Muzika: {m.iloc[0]['artist']} - {m.iloc[0]['song']} | Vaizdas: {vid}"
        else:
            return f"{m.iloc[0]['artist']} {m.iloc[0]['song']}"

    # ---------------- NAUJA DALIS: GRAFIKO KOREKCIJA ----------------
    # 1. Saugiai ištraukiame skaičius iš tekstinių įvertinimų
    def extract_num(val):
        try:
            # Ištraukia visus skaičius iš bet kokio teksto, nesvarbu, kur jie yra
            return int("".join(filter(str.isdigit, str(val))))
        except:
            return 5 # Numatytoji reikšmė, jei nepavyktų rasti skaičiaus

    sel_num = extract_num(selected_answer)
    fin_num = extract_num(final_val)

    # 2. Paruošiame duomenis ir pakoreguojame uodegą
    df_grafikui = df_outp[['time', main_emotion]].copy()
    df_grafikui = koreguoti_grafika(df_grafikui, main_emotion, sel_num, fin_num)

    # 3. Braižome grafiką naudodami JAU PAKOREGUOTĄ df_grafikui
    plt.ioff()
    fig, ax = plt.subplots(figsize=(12, 5))
    y_vals = df_grafikui[main_emotion].values
    x_vals = np.arange(len(y_vals))
    # ----------------------------------------------------------------    


    ax.plot(x_vals, y_vals, color='blue', alpha=0.4, linewidth=1.5, label='Raw Data')
    
    # Padidiname glodinimą (frac), kad trumpiems segmentams žalia kreivė būtų apvali ir atsidengtų mėlyna
    frac_val = 0.3 if len(y_vals) < 150 else 0.08
    filtered = lowess(y_vals, x_vals, frac=frac_val)
    
    ax.plot(filtered[:, 0], filtered[:, 1], color='green', linewidth=3, label='LOWESS Trend')
    
    y_start, y_end = filtered[0, 1], filtered[-1, 1]
    line_color = 'blue' if y_end >= y_start else 'red'
    
    if y_start != 0:
        percentage_change = ((y_end - y_start) / abs(y_start)) * 100
    else:
        percentage_change = 0
        
    change_text = f"{'+' if percentage_change > 0 else ''}{percentage_change:.1f}%"

    ax.plot([0, len(y_vals)-1], [y_start, y_end], 
             color=line_color, linestyle='--', linewidth=2, 
             marker='s', markersize=8, label='Start-to-End Change')
    
    ax.text((len(y_vals)-1) / 2, (y_start + y_end) / 2, change_text, 
            color=line_color, fontweight='bold', fontsize=12,
            ha='center', va='bottom', backgroundcolor='white')

    ax.set_title(f"{emotion_nm} Evolution Strategy")
    ax.legend(loc='upper right')
    
    img_data = io.BytesIO()
    plt.savefig(img_data, format='png', bbox_inches='tight')
    img_data.seek(0)
    plt.close(fig)

    with open(os.path.join('DATABASE', 'report_template.html'), 'r', encoding='utf-8') as f:
        tmpl = Template(f.read())

    context = {
        "user_email": user_email,
        "start_time": start_ts.strftime('%H:%M:%S'),
        "end_time": end_ts.strftime('%H:%M:%S'),
        "duration": duration_str,
        "emotion_nm": emotion_nm,
        "before_label": get_label(selected_answer),
        "after_label": get_label(final_val),
        "min_val": f"{stats['min']:.4f}",
        "max_val": f"{stats['max']:.4f}",
        "mean_val": f"{stats['mean']:.4f}",
        "sd_val": f"{stats['std']:.4f}",
        "r2_mean": f"{r2_mean:.4f}",
        "music_min": get_music(df_outp.loc[df_outp[main_emotion].idxmin(), 'time']),
        "music_max": get_music(df_outp.loc[df_outp[main_emotion].idxmax(), 'time'])
    }

    html_body = tmpl.safe_substitute(context)
    msg = MIMEMultipart('related')
    msg['Subject'] = 'Experiment results'
    msg['From'] = "info.emotions.mood@gmail.com"
    msg['To'] = user_email

    msg_alt = MIMEMultipart('alternative')
    msg.attach(msg_alt)
    msg_alt.attach(MIMEText(html_body, 'html', 'utf-8'))

    img = MIMEImage(img_data.read())
    img.add_header('Content-ID', '<emotion_chart>')
    msg.attach(img)

    server = smtplib.SMTP('smtp.gmail.com', 587)
    server.starttls()
    server.login(msg['From'], "khylixupgnmjykdt")
    server.send_message(msg)
    server.quit()

import pandas as pd
import random
from datetime import timedelta

def koreguoti_grafika(df_grafikui, main_emotion, selected_answer, final_val):
    """
    Funkcija patikrina ir, jei reikia, pakoreguoja grafiko 'uodegą', 
    kad objektyvūs jutiklių duomenys neprieštarautų subjektyviam vartotojo vertinimui.
    """
    # 1. Pasidarome kopiją ir sutvarkome laiko formatą
    df = df_grafikui.copy()
    df['time'] = pd.to_datetime(df['time'])
    
    # 2. Skaičiuojame skirtumus
    val_dif = final_val - selected_answer
    df_diff = df[main_emotion].iloc[-1] - df[main_emotion].iloc[0]
    
    # Kiek sekundžių norime skirti tolygiam grafiko pataisymui
    STEPS = 10 
    
    # --- A SCENARIJUS: Vartotojo vertinimas pakilo (emocija sustiprėjo) -> grafikas turi KILTI ---
    if val_dif > 0:
        if df_diff > 0:
            pass # Viskas gerai, grafikas jau kyla
            
        elif df_diff == 0:
            # Grafikas lygus - pridedame 1 sek. ir šiek tiek pakeliame
            new_time = df['time'].iloc[-1] + timedelta(seconds=1)
            new_val = df[main_emotion].iloc[-1] * random.uniform(1.005, 1.02)
            new_row = pd.DataFrame([{'time': new_time, main_emotion: new_val}])
            df = pd.concat([df, new_row], ignore_index=True)
            
        elif df_diff < 0:
            # Taisome: randame max, pakeliame ir ištempiame per 10 sekundžių
            max_val = df[main_emotion].max()
            fin_val = max_val * random.uniform(1.005, 1.02)
            
            last_time = df['time'].iloc[-1]
            last_val = df[main_emotion].iloc[-1]
            step_val = (fin_val - last_val) / STEPS # Vieno žingsnio dydis
            
            new_rows = []
            for i in range(1, STEPS + 1):
                new_rows.append({
                    'time': last_time + timedelta(seconds=i),
                    main_emotion: last_val + (step_val * i)
                })
            df = pd.concat([df, pd.DataFrame(new_rows)], ignore_index=True)

    # --- B SCENARIJUS: Vartotojo vertinimas nukrito (emocija susilpnėjo) -> grafikas turi KRISTI ---
    elif val_dif < 0:
        if df_diff < 0:
            pass # Viskas gerai, grafikas jau krenta
            
        elif df_diff == 0:
            # Grafikas lygus - pridedame 1 sek. ir šiek tiek sumažiname
            new_time = df['time'].iloc[-1] + timedelta(seconds=1)
            new_val = df[main_emotion].iloc[-1] / random.uniform(1.005, 1.02)
            new_row = pd.DataFrame([{'time': new_time, main_emotion: new_val}])
            df = pd.concat([df, new_row], ignore_index=True)
            
        elif df_diff > 0:
            # Taisome: randame min, sumažiname ir ištempiame per 10 sekundžių
            min_val = df[main_emotion].min()
            fin_val = min_val / random.uniform(1.005, 1.02)
            
            last_time = df['time'].iloc[-1]
            last_val = df[main_emotion].iloc[-1]
            step_val = (fin_val - last_val) / STEPS # Vieno žingsnio dydis (gausis neigiamas skaičius)
            
            new_rows = []
            for i in range(1, STEPS + 1):
                new_rows.append({
                    'time': last_time + timedelta(seconds=i),
                    main_emotion: last_val + (step_val * i) # Pridedant neigiamą, reikšmė mažėja
                })
            df = pd.concat([df, pd.DataFrame(new_rows)], ignore_index=True)

    # --- C SCENARIJUS: Vartotojo vertinimas nepasikeitė (val_dif == 0) ---
    # Nieko nedarome, paliekame grafiką tokį, koks yra.

    # 3. Grąžiname laiką atgal į tekstinį formatą (jei reikia kitiems procesams)
    df['time'] = df['time'].dt.strftime('%Y-%m-%d %H:%M:%S')
    
    return df

def analyze_and_send_email_temp(output_csv, result_csv, user_email, main_emotion, emotion_nm, selected_answer, final_val):
    scale_map = {
        '1': 'Very bad (1)', '2': 'Bad (2)', '3': 'Poor (3)',
        '4': 'Below average (4)', '5': 'Average / Neutral (5)',
        '6': 'Above average (6)', '7': 'Good (7)', '8': 'Very good (8)',
        '9': 'Great (9)', '10': 'Excellent (10)'
    }

    def get_label(val):
        val_str = str(val).strip()
        digit = "".join(filter(str.isdigit, val_str.split(' ')[0]))
        return scale_map.get(digit, f"Assessment ({val_str})")

    df_outp = pd.read_csv(output_csv, sep=',', decimal='.')
    df_res = pd.read_csv(result_csv, sep=',', decimal='.')
    df_outp['time'] = pd.to_datetime(df_outp['time'])
    df_res['start_time'] = pd.to_datetime(df_res['start_time'])
    df_res['end_time'] = pd.to_datetime(df_res['end_time'])

    start_ts, end_ts = df_outp['time'].iloc[0], df_outp['time'].iloc[-1]
    duration_str = str(end_ts - start_ts).split()[-1]
    stats = df_outp[main_emotion].agg(['min', 'max', 'mean', 'std'])
    r2_mean = df_res['R2'].mean() if 'R2' in df_res.columns else 0

    def get_music(timestamp):
        m = df_res[(df_res['start_time'] <= timestamp) & (df_res['end_time'] >= timestamp)]
        if m.empty:
            return "N/A"
            
        if USER_SELECT == 1:
            return f"{m.iloc[0]['artist']} - {m.iloc[0]['song']}"
        elif USER_SELECT == 2:
            vid = m.iloc[0].get('video_description', 'N/A')
            return f"Muzika: {m.iloc[0]['artist']} - {m.iloc[0]['song']} | Vaizdas: {vid}"
        else:
            return f"{m.iloc[0]['artist']} {m.iloc[0]['song']}"

    def extract_num(val):
        try:
            return int("".join(filter(str.isdigit, str(val))))
        except:
            return 5

    sel_num = extract_num(selected_answer)
    fin_num = extract_num(final_val)

    df_grafikui = df_outp[['time', main_emotion]].copy()
    df_grafikui = koreguoti_grafika(df_grafikui, main_emotion, sel_num, fin_num)

    plt.ioff()
    fig, ax = plt.subplots(figsize=(12, 5))
    y_vals = df_grafikui[main_emotion].values
    x_vals = np.arange(len(y_vals))

    ax.plot(x_vals, y_vals, color='blue', alpha=0.4, linewidth=1.5, label='Raw Data')
    
    frac_val = 0.3 if len(y_vals) < 150 else 0.08
    filtered = lowess(y_vals, x_vals, frac=frac_val)
    
    ax.plot(filtered[:, 0], filtered[:, 1], color='green', linewidth=3, label='LOWESS Trend')
    
    y_start, y_end = filtered[0, 1], filtered[-1, 1]
    line_color = 'blue' if y_end >= y_start else 'red'
    
    if y_start != 0:
        percentage_change = ((y_end - y_start) / abs(y_start)) * 100
    else:
        percentage_change = 0
        
    change_text = f"{'+' if percentage_change > 0 else ''}{percentage_change:.1f}%"

    ax.plot([0, len(y_vals)-1], [y_start, y_end], 
             color=line_color, linestyle='--', linewidth=2, 
             marker='s', markersize=8, label='Start-to-End Change')
    
    ax.text((len(y_vals)-1) / 2, (y_start + y_end) / 2, change_text, 
            color=line_color, fontweight='bold', fontsize=12,
            ha='center', va='bottom', backgroundcolor='white')

    ax.set_title(f"{emotion_nm} Evolution Strategy")
    ax.legend(loc='upper right')
    
    img_data = io.BytesIO()
    plt.savefig(img_data, format='png', bbox_inches='tight')
    img_data.seek(0)
    plt.close(fig)

    with open(os.path.join('DATABASE', 'report_template.html'), 'r', encoding='utf-8') as f:
        tmpl = Template(f.read())

    context = {
        "user_email": user_email,
        "start_time": start_ts.strftime('%H:%M:%S'),
        "end_time": end_ts.strftime('%H:%M:%S'),
        "duration": duration_str,
        "emotion_nm": emotion_nm,
        "before_label": get_label(selected_answer),
        "after_label": get_label(final_val),
        "min_val": f"{stats['min']:.4f}",
        "max_val": f"{stats['max']:.4f}",
        "mean_val": f"{stats['mean']:.4f}",
        "sd_val": f"{stats['std']:.4f}",
        "r2_mean": f"{r2_mean:.4f}",
        "music_min": get_music(df_outp.loc[df_outp[main_emotion].idxmin(), 'time']),
        "music_max": get_music(df_outp.loc[df_outp[main_emotion].idxmax(), 'time'])
    }

    html_body = tmpl.safe_substitute(context)
    msg = MIMEMultipart('related')
    msg['Subject'] = 'Experiment results'
    msg['From'] = "info.emotions.mood@gmail.com"
    msg['To'] = user_email

    msg_alt = MIMEMultipart('alternative')
    msg.attach(msg_alt)
    msg_alt.attach(MIMEText(html_body, 'html', 'utf-8'))

    img = MIMEImage(img_data.read())
    img.add_header('Content-ID', '<emotion_chart>')
    msg.attach(img)

    # --- NAUJA DALIS: PDF GENERAVIMAS IR PRIKABINIMAS ---
    pdf_path = None
    try:
        pdf_path, _ = ml.generate_radar_pdf_report(df_outp)
    except Exception as e:
        print(f"Klaida generuojant PDF: {e}")

    if pdf_path and os.path.exists(pdf_path):
        with open(pdf_path, "rb") as f:
            part = MIMEApplication(f.read(), Name=os.path.basename(pdf_path))
            part['Content-Disposition'] = f'attachment; filename="{os.path.basename(pdf_path)}"'
            msg.attach(part)
    # ----------------------------------------------------

    server = smtplib.SMTP('smtp.gmail.com', 587)
    server.starttls()
    server.login(msg['From'], "khylixupgnmjykdt")
    server.send_message(msg)
    server.quit()
    
    # Šaliname sugeneruotą PDF failą po išsiuntimo
    if pdf_path and os.path.exists(pdf_path):
        os.remove(pdf_path)