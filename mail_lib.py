import sqlite3
import os
import pandas as pd
from influxdb import InfluxDBClient
import numpy as np
import matplotlib.pyplot as plt
import datetime
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.image import MIMEImage
from email.mime.application import MIMEApplication
import math
import tempfile
from docx import Document
from docx.shared import Cm
import win32com.client
import sqlite3

SENDER_EMAIL = ""
APP_PASSWORD = ""

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(CURRENT_DIR, "DATABASE", "multimedia.db")

EMOTION_GROUPS = [
    ['happy_value', 'excitement', 'EDP-passionate'],
    ['EDP-Confident', 'interest_value', 'anticipation', 'imagination'],
    ['sad_value', 'angry_value', 'disgusted_value', 'scared_value'],
    ['stress', 'LVA-GlobalStress', 'LVA-CognitiveStress', 'uneasy'],
    ['neutral_value', 'boredom_value', 'valence_value', 'arousal_value', 'energy'],
    ['concentration', 'mentalEffort', 'overallCognitiveActivity', 'atmosphere', 'emotionCognitiveRatio']
]

def get_face_emotion_data(start_time, end_time):
    # db_path = os.path.join('DATABASE', 'multimedia.db')
    try:
        with sqlite3.connect(DB_PATH) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT emotion_db FROM emotions WHERE source = 'f'")
            rows = cursor.fetchall()
        fields = [row[0] for row in rows]
        if not fields: return pd.DataFrame()
        fields_str = ', '.join([f'"{field}"' for field in fields])
    except Exception as e:
        print(f"Klaida nuskaitant SQLite: {e}")
        return pd.DataFrame()

    query_f = f'SELECT {fields_str} FROM "vgtu_ts"."autogen"."MA1" WHERE time >= \'{start_time}\' AND time <= \'{end_time}\''
    HOST, PORT, USER, PASS, DB_NAME = "158.129.192.209", 8086, "dataread", "y8G1e2fENG", "vgtu_ts"
    try:
        client = InfluxDBClient(host=HOST, port=PORT, username=USER, password=PASS, database=DB_NAME)
        result_f = client.query(query_f)
        points_f = list(result_f.get_points())
        return pd.DataFrame(points_f) if points_f else pd.DataFrame()
    except Exception as e:
        print(f"Klaida skaitant is InfluxDB: {e}")
        return pd.DataFrame()

def get_voice_emotion_data(start_time, end_time):
    # db_path = os.path.join('DATABASE', 'multimedia.db')
    try:
        with sqlite3.connect(DB_PATH) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT emotion_db FROM emotions WHERE source = 'v'")
            rows = cursor.fetchall()
        fields = [row[0] for row in rows]
        if not fields: return pd.DataFrame()
        field_condition = "(" + " OR ".join([f"field_friendly_name = '{f}'" for f in fields]) + ")"
    except Exception as e:
        print(f"Klaida nuskaitant SQLite: {e}")
        return pd.DataFrame()

    query_v = f'SELECT "field_friendly_name", "field_value" FROM "vgtu_ts"."autogen"."MRK" WHERE time > \'{start_time}\' AND time < \'{end_time}\' AND {field_condition}'
    HOST, PORT, USER, PASS, DB_NAME = "158.129.192.209", 8086, "dataread", "y8G1e2fENG", "vgtu_ts"
    try:
        client = InfluxDBClient(host=HOST, port=PORT, username=USER, password=PASS, database=DB_NAME)
        result = client.query(query_v)
        points = list(result.get_points())
        if not points: return pd.DataFrame()
        df = pd.DataFrame(points)
        return pd.pivot_table(df, values='field_value', index='time', columns='field_friendly_name', aggfunc='mean')
    except Exception as e:
        print(f"Klaida skaitant balso duomenis: {e}")
        return pd.DataFrame()

def merge_emotion_dataframes(face_df, voice_df):
    if face_df.empty and voice_df.empty: return pd.DataFrame()
    if 'time' not in face_df.columns and not face_df.empty: face_df = face_df.reset_index()
    if 'time' not in voice_df.columns and not voice_df.empty: voice_df = voice_df.reset_index()
    if face_df.empty: emotions_df = voice_df.copy()
    elif voice_df.empty: emotions_df = face_df.copy()
    else: emotions_df = pd.merge(face_df, voice_df, on='time', how='outer')
    emotions_df = emotions_df.sort_values(by='time').reset_index(drop=True)
    return emotions_df.ffill().bfill()

def get_db_column_by_emotion(display_name):
    # db_path = os.path.join('DATABASE', 'multimedia.db')
    try:
        with sqlite3.connect(DB_PATH) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT emotion_db FROM emotions WHERE emotion_EN = ?", (display_name,))
            result = cursor.fetchone()
            return result[0] if result else None
    except: return None

def get_db_names_dict(cols):
    # db_path = os.path.join('DATABASE', 'multimedia.db')
    name_map = {}
    try:
        with sqlite3.connect(DB_PATH) as conn:
            cursor = conn.cursor()
            for col in cols:
                cursor.execute("SELECT emotion_EN FROM emotions WHERE emotion_db = ?", (col,))
                res = cursor.fetchone()
                name_map[col] = res[0] if res else col
    except Exception as e:
        print(f"DB vardu klaida: {e}")
        for col in cols: name_map[col] = col
    return name_map

def harmonize_and_extend_session(df, col_name, r_pre, r_post, end_time_str):
    # Iškart atmetame tuščią DataFrame arba jei stulpelio nėra
    if df.empty or col_name not in df.columns: 
        return df, end_time_str
    
    # --- NAUJAS SAUGIKLIS ---
    # Išmetame visas eilutes, kuriose būtent ŠIO stulpelio reikšmė yra tuščia (NaN/None)
    df_clean = df.dropna(subset=[col_name]).copy()
    
    # Jei po išmetimo duomenų išvis neliko, grąžiname originalų (arba išvalytą) ir baigiame
    if df_clean.empty:
        print(f"Įspėjimas: Nėra jokių skaitinių duomenų stulpeliui {col_name}.")
        return df, end_time_str
        
    df = df_clean # Naudojame išvalytus duomenis toliau
    # -----------------------

    r_pre, r_post = float(r_pre), float(r_post)
    v_first, v_last = df[col_name].iloc[0], df[col_name].iloc[-1]
    rating_up, rating_down, rating_equal = r_pre < r_post, r_pre > r_post, r_pre == r_post
    trend_a, trend_b, trend_c = v_first > v_last, v_first < v_last, abs(v_first - v_last) < 0.05
    needs_fix, target_value = False, v_last
    
    if rating_up and (trend_a or trend_c):
        needs_fix, target_value = True, v_first + (max(v_first, 0.1) * 0.2)
    elif rating_down and (trend_b or trend_c):
        needs_fix, target_value = True, max(0, v_first - (max(v_first, 0.1) * 0.2))
    elif rating_equal:
        needs_fix, target_value = True, v_first + 0.01
        
    if needs_fix:
        last_time = pd.to_datetime(df['time'].iloc[-1])
        new_rows = []
        step = (target_value - v_last) / 20
        for i in range(1, 21):
            new_time = last_time + datetime.timedelta(seconds=i)
            row = df.iloc[-1].copy()
            row['time'], row[col_name] = new_time.strftime("%Y-%m-%dT%H:%M:%SZ"), v_last + (step * i)
            new_rows.append(row)
        df = pd.concat([df, pd.DataFrame(new_rows)], ignore_index=True)
        end_time_str = (last_time + datetime.timedelta(seconds=20)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return df, end_time_str

def create_session_plot(emotions_df, display_emotion, event_logs=None):
    db_col = get_db_column_by_emotion(display_emotion)
    if not db_col or db_col not in emotions_df.columns: return None
    try:
        df = emotions_df.copy()
        df['time'] = pd.to_datetime(df['time'])
        df = df.sort_values('time')
        df['SMA'] = df[db_col].rolling(window=7, min_periods=1).mean()
        df['EWM'] = df[db_col].ewm(span=25).mean()
        
        plt.figure(figsize=(12, 6))
        plt.plot(df['time'], df[db_col], color='lightgray', alpha=0.4, label='Raw Data')
        plt.plot(df['time'], df['SMA'], color='orange', label='SMA (Trend)')
        plt.plot(df['time'], df['EWM'], color='blue', label='EWM (Smooth)')
        
        if event_logs:
            news_count = 0
            for log_entry in event_logs:
                if "Selection Changed" in log_entry:
                    news_count += 1
                    log_time_str = log_entry.split(' | ')[0]
                    ev_time = pd.to_datetime(log_time_str)
                    idx = (df['time'] - ev_time).abs().idxmin()
                    y_val = df.loc[idx, 'EWM']
                    plt.axvline(x=ev_time, color='gray', linestyle='--', alpha=0.6)
                    plt.scatter(ev_time, y_val, color='red', s=80, zorder=5)
                    plt.text(ev_time, y_val + 0.05, f"#{news_count}", fontweight='bold', ha='center')
                    
        plt.title(f"Dynamics: {display_emotion}"); plt.legend(); plt.grid(True, alpha=0.3)
        plot_filename = "session_plot.png"
        plt.savefig(plot_filename); plt.close(); return plot_filename
    except: return None

def create_radar_page_image(radar_df, img_path, title_text="Analizė"):
    n_vars = len(radar_df.columns)
    distribution = get_radar_distribution(n_vars)
    
    # Sukuriame tinklelio pagrindą
    fig, axs = plt.subplots(3, 2, figsize=(8.5, 11.0), subplot_kw=dict(polar=True))
    fig.suptitle(title_text, fontsize=16, fontweight='bold', y=0.98) 
    axs = axs.flatten()
    
    col_idx = 0
    for i, ax in enumerate(axs):
        if i >= len(distribution):
            ax.axis('off')
            continue
            
        var_count = distribution[i]
        current_cols = radar_df.columns[col_idx : col_idx + var_count]
        col_idx += var_count
        
        angles = np.linspace(0, 2 * np.pi, var_count, endpoint=False).tolist()
        angles += angles[:1]
        
        # Nusprendžiame, kokius duomenis rodyti pagrindiniame fone
        if "PRADŽIA" in title_text.upper():
            vals = radar_df.loc['Start', current_cols].tolist()
            line_color = 'blue'
        elif "PABAIGA" in title_text.upper():
            vals = radar_df.loc['End', current_cols].tolist()
            line_color = 'green'
        else: # TENDENCIJA
            vals = radar_df.loc['End', current_cols].tolist()
            start_vals = radar_df.loc['Start', current_cols].tolist()
            start_vals += start_vals[:1]
            line_color = 'black'
        
        vals += vals[:1]
        
        ax.set_theta_offset(np.pi / 2)
        ax.set_theta_direction(-1)
        
        # Ašių pavadinimai ir 5 ženklai po kablelio
        labels = []
        for col in current_cols:
            en_name = get_emotion_name_from_db(DB_PATH, col)
            v_val = radar_df.loc['End' if "PRADŽIA" not in title_text.upper() else 'Start', col]
            labels.append(f"{en_name}\n({v_val:.5f})")
            
        ax.set_xticks(angles[:-1])
        ax.set_xticklabels(labels, fontsize=7)
        
        # Dinaminė skalė
        max_v = max(vals) if "TENDENCIJA" not in title_text.upper() else max(max(vals), max(start_vals))
        ax.set_ylim(0, max_v * 1.1 if max_v > 0 else 1.0)
        
        # Spalvotas Rainbow užpildymas
        colors = plt.cm.rainbow(np.linspace(0, 1, var_count))
        for j in range(var_count):
            ax.fill([0, angles[j], angles[j+1], 0], [0, vals[j], vals[j+1], 0], color=colors[j], alpha=0.4)
        
        ax.plot(angles, vals, color=line_color, linewidth=1.5)

        # Jei tai 3-ias puslapis (Tendencija), pridedame palyginimo linijas ir %
        if "TENDENCIJA" in title_text.upper():
            for j in range(var_count):
                s_v, e_v = start_vals[j], vals[j]
                l_c = 'blue' if s_v < e_v else 'red'
                ax.plot([angles[j], angles[j]], [s_v, e_v], color=l_c, linestyle='--', linewidth=2)
                pct = ((e_v - s_v) / s_v * 100) if s_v != 0 else 0
                ax.text(angles[j], (s_v + e_v)/2, f"{pct:+.1f}%", fontsize=6, color=l_c, fontweight='bold')

    plt.tight_layout(rect=[0, 0.03, 1, 0.95])
    plt.savefig(img_path, format='png', dpi=150)
    plt.close(fig)


def generate_radar_pdf_report(df):
    raw_csv_path = os.path.abspath('Raw_Radar_Data.csv')
    df.to_csv(raw_csv_path, index=False)
    
    radar_plotting_df = prepare_radar_dataframe(df)
    if radar_plotting_df.empty: return None, raw_csv_path

    temp_dir = tempfile.mkdtemp()
    img_paths = [os.path.join(temp_dir, f'radar_{i}.png') for i in range(3)]
    titles = ["SESIJOS PRADŽIA", "SESIJOS PABAIGA", "TENDENCIJOS IR POKYČIAI"]
    
    # Braižome 3 atskirus paveikslėlius
    for i in range(3):
        create_radar_page_image(radar_plotting_df, img_paths[i], titles[i])
    
    doc = Document()
    for section in doc.sections:
        section.top_margin = section.bottom_margin = section.left_margin = section.right_margin = Cm(1.0)

    # Dedame į Word dokumentą su puslapių lūžiais
    for i, path in enumerate(img_paths):
        if os.path.exists(path):
            doc.add_picture(path, width=Cm(19.0))
            if i < 2: doc.add_page_break()
        
    docx_path = os.path.join(temp_dir, 'report.docx')
    pdf_path = os.path.abspath('Radar_Report.pdf')
    doc.save(docx_path)
    
    try:
        word = win32com.client.Dispatch("Word.Application")
        word.Visible = False
        word.DisplayAlerts = False
        doc_obj = word.Documents.Open(os.path.abspath(docx_path))
        doc_obj.SaveAs(pdf_path, FileFormat=17)
        doc_obj.Close(0)
        word.Quit()
    except Exception as e:
        print(f"PDF konvertavimo klaida: {e}")
        pdf_path = None
        
    return pdf_path, raw_csv_path

def create_base_msg(user_email, subject, emotion, start, end, news, plot, custom_news=None):
    msg = MIMEMultipart('related')
    msg['Subject'] = subject
    msg['From'] = SENDER_EMAIL
    msg['To'] = user_email
    
    news_html = custom_news if custom_news else "".join([f"<li style='margin-bottom: 15px;'><b style='color: #2c3e50;'>{a.get('Title', 'No Title')}</b><br><span style='font-size: 13px; color: #555;'>{str(a.get('Summary') or 'No Summary')[:150]}...</span><br><a href='{a.get('URL', '#')}' style='color: #3498db; text-decoration: none; font-size: 13px; font-weight: bold;'>Skaityti daugiau &rarr;</a></li>" for a in news])
    
    html = f"<html><body><h2 style='color: #2c3e50;'>{subject}</h2><p>Hello! During your session, we analyzed your <b>{emotion}</b> levels.</p><p>Session interval: {start} to {end}</p><div style='text-align: center;'><img src='cid:plot' style='width: 100%; max-width: 700px;'></div><h3>Top News Consumed:</h3><ul>{news_html}</ul></body></html>"
    msg.attach(MIMEText(html, 'html'))
    
    if plot and os.path.exists(plot):
        with open(plot, 'rb') as f:
            img = MIMEImage(f.read())
            img.add_header('Content-ID', '<plot>')
            msg.attach(img)
    return msg

def attach_file(msg, path, filename):
    if path and os.path.exists(path):
        with open(path, 'rb') as f:
            part = MIMEApplication(f.read(), _subtype="octet-stream")
            part.add_header('Content-Disposition', 'attachment', filename=filename)
            msg.attach(part)

def send_msg(msg):
    try:
        server = smtplib.SMTP('smtp.gmail.com', 587)
        server.set_debuglevel(0)
        server.ehlo()
        server.starttls()
        server.ehlo()
        server.login(SENDER_EMAIL, APP_PASSWORD)
        server.send_message(msg)
        server.quit()
        return True
    except Exception as e:
        print(f"Laisko siuntimo klaida: {e}")
        return False

def send_first_email(user_email, user_group, display_emotion, start_time, end_time, news_list, plot_path):
    msg = create_base_msg(user_email, f"Analize 1/3 - Bazine", display_emotion, start_time, end_time, news_list, plot_path)
    return send_msg(msg)

def send_second_email(user_email, user_group, display_emotion, start_time, end_time, news_list, plot_path, pdf_path):
    msg = create_base_msg(user_email, f"Analize 2/3 - Su Radarais", display_emotion, start_time, end_time, news_list, plot_path)
    if pdf_path: attach_file(msg, pdf_path, "Radar_Report.pdf")
    return send_msg(msg)

def send_third_email(user_email, user_group, display_emotion, start_time, end_time, news_list, plot_path, pdf_path, csv_path):
    details = "".join([f"<li style='margin-bottom: 15px;'><b style='color: #2c3e50;'>{a.get('Title', 'No Title')}</b><br><span style='font-size: 13px; color: #555;'>Final Rating: {a.get('Final_Rating','N/A')} | AI Total: {a.get('AI_Total', 'N/A')}</span><br><span style='font-size: 13px; color: #555;'>{str(a.get('Summary') or 'No Summary')[:150]}...</span><br><a href='{a.get('URL', '#')}' style='color: #3498db; text-decoration: none; font-size: 13px; font-weight: bold;'>Skaityti daugiau &rarr;</a></li>" for a in news_list])
    msg = create_base_msg(user_email, f"Analize 3/3 - Pilni Duomenys", display_emotion, start_time, end_time, news_list, plot_path, custom_news=details)
    if pdf_path: attach_file(msg, pdf_path, "Radar_Report.pdf")
    if csv_path: attach_file(msg, csv_path, "Raw_Radar_Data.csv")
    return send_msg(msg)

def prepare_radar_dataframe(df):
    # 3.1 & 3.2: Nulių filtravimas
    cols_to_keep = []
    n_rows = len(df)
    for col in df.columns:
        if pd.api.types.is_numeric_dtype(df[col]):
            zeros_count = (df[col] == 0).sum()
            # Paliekame tik tuos, kur nuliai nesudaro 100% ir nėra daugiau nei 66%
            if zeros_count < n_rows and (zeros_count / n_rows) <= 0.66:
                cols_to_keep.append(col)
                
    df_filtered = df[cols_to_keep].copy()
    
    # 3.3: Visas neigiamas paverčiame teigiamomis
    df_filtered = df_filtered.abs()
    
    # 3.4: Normalizavimas
    for col in df_filtered.columns:
        c_min = df_filtered[col].min()
        c_max = df_filtered[col].max()
        if c_max > c_min:
            df_filtered[col] = (df_filtered[col] - c_min) / (c_max - c_min)
        else:
            df_filtered[col] = 0.0
            
    # 3.5 & 3.6: Formuojame naują dataframe spausdinimui
    if len(df_filtered) < 2:
        return pd.DataFrame() # Jei per mažai duomenų
        
    row_start = df_filtered.iloc[0]
    row_end = df_filtered.iloc[-1]
    row_diff = row_end - row_start
    
    radar_df = pd.DataFrame([row_start, row_end, row_diff], index=['Start', 'End', 'Diff'])
    
    # Išmetame stulpelius, kurių visos trys reikšmės lygios nuliui
    final_cols = []
    for col in radar_df.columns:
        if not (radar_df[col] == 0).all():
            final_cols.append(col)
            
    return radar_df[final_cols]

def get_radar_distribution(n_vars):
    # 3.7: Kintamųjų paskirstymas į radarus
    if n_vars == 0: return []
    n_vars = min(n_vars, 30)
    
    n_radars = math.ceil(n_vars / 5)
    base_count = n_vars // n_radars
    remainder = n_vars % n_radars
    
    dist = []
    for i in range(n_radars):
        if i < remainder:
            dist.append(base_count + 1)
        else:
            dist.append(base_count)
    return dist

def get_emotion_name_from_db(db_path, col_name):
    # 3.8: Vardų traukimas iš DB
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT emotion_EN FROM emotions WHERE emotion_db = ?", (col_name,))
        result = cursor.fetchone()
        conn.close()
        if result:
            return result[0]
    except Exception as e:
        print(f"Klaida skaitant DB: {e}")
    return col_name