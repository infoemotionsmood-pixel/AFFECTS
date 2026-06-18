import pandas as pd
from influxdb import InfluxDBClient
import datetime
import time
import os
import sys
import numpy as np
import sqlite3
import threading
import random

import library as lb
import colors_lib as cl  
from stupidArtnet import StupidArtnet 

# Importuojame GUI funkcijas
from main_ugi import create_main_gui, grid_valdymas, create_regr_results

# --- 1. KONFIGŪRACIJA ---
HOST = ""
PORT = 
USER = ""
PASS = ""
DB = ""
db_path = './DATABASE/multimedia.db'
OUTPUT_FILENAME = "Output_data.csv"
RESULT_FILENAME = "Result_data.csv"
SEGMENT_DURATION_SEC = 20 
RECORDS_NUMBER = 100

if len(sys.argv) > 1:
    prg_lang = sys.argv[1]
else:
    prg_lang = 'EN'

# --- PAGALBINĖS FUNKCIJOS ---
def search_music_from_db(itak_vardas, tendencija, db_conn):
    cursor = db_conn.cursor()
    cursor.execute("SELECT Id FROM emotions WHERE emotion_db = ?", (itak_vardas,))
    emo_res = cursor.fetchone()
    
    if emo_res:
        emo_id = emo_res[0]
        cursor.execute("""
            SELECT Author, Title, Album, year 
            FROM Music 
            WHERE Emotion2_Id = ? AND Trend_Id = (SELECT Id FROM Trend WHERE Direction = ?)
            ORDER BY RANDOM() LIMIT 1
        """, (emo_id, tendencija))
        row = cursor.fetchone()
        if row:
            return row[0], row[1], row[2], row[3]
            
    return "Atlikejas", f"Daina ({itak_vardas})", "Albumas", "2026"

# --- PAGRINDINIS DUOMENŲ RINKIMO CIKLAS (FONE) ---
def duomenu_rinkimo_ciklas(langas, ui_elements, target_emotion, trend_direction, db_path_file, main_emotion, emotion_nm, m_style, m_age, driver, user_email, selected_answer):
    
    # --- Ištraukiame pradinį vertinimą X (skaičių iš teksto) ---
    try:
        x_pradinis = int("".join(filter(str.isdigit, selected_answer.split(' ')[0])))
    except:
        x_pradinis = 5 # Jei netyčia nepavyktų ištraukti, imame 5
        
    session_start_time = time.time() # Paleidžiame laiko matuoklį!
    # -------------------------------------------------------------    
    db_conn = sqlite3.connect(db_path_file)
    client = InfluxDBClient(host=HOST, port=PORT, username=USER, password=PASS, database=DB)

    # Stulpelių surinkimas
    cursor = db_conn.cursor()
    cursor.execute("SELECT emotion_db FROM emotions WHERE source = 'v'")
    columns_v = [row[0] for row in cursor.fetchall()]
    cursor.execute("SELECT emotion_db FROM emotions WHERE source = 'f'")
    columns_f = [row[0] for row in cursor.fetchall()]
    
    all_columns = ['time'] + list(dict.fromkeys(columns_v + columns_f))
    result_df = pd.DataFrame(columns=all_columns)
    
    rezultatu_istorija = pd.DataFrame(columns=[
        'start_time', 'end_time', 'coeficient', 
        'tendency', 'R2', 'number_of_coeficients',
        'artist', 'song', 'video_description'
    ])

    now = datetime.datetime.now(datetime.timezone.utc)
    search_time = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    
    print(">>> Ciklas pradetas. Laukiama duomenu is InfluxDB...")

    while True:
        try:
            if not langas.winfo_exists():
                break
        except RuntimeError:
            break

        start_time_dt = None
        data_rows = []
        last_dt = None
        stop_collecting = False
        
        # Segmento surinkimas
        while True:
            try:
                if not langas.winfo_exists():
                    stop_collecting = True
                    break
            except RuntimeError:
                stop_collecting = True
                break

            QUERY = lb.build_voice_query(search_time, db_conn)
            result = client.query(QUERY)
            points = list(result.get_points())

            if not points:
                time.sleep(1)
                continue

            temp_df = pd.DataFrame(points)
            for timestamp, group in temp_df.groupby('time'):
                if stop_collecting: break
                try:
                    current_dt = datetime.datetime.strptime(timestamp, "%Y-%m-%dT%H:%M:%SZ")
                except ValueError:
                    current_dt = datetime.datetime.strptime(timestamp, "%Y-%m-%dT%H:%M:%S.%fZ")
                
                current_dt = current_dt.replace(tzinfo=datetime.timezone.utc)
                if start_time_dt is None:
                    start_time_dt = current_dt
                    print(f">>> Pradetas naujas 20s segmentas: {timestamp}")

                diff_from_start = (current_dt - start_time_dt).total_seconds()
                if diff_from_start > SEGMENT_DURATION_SEC:
                    stop_collecting = True
                    break

                new_row = {col: None for col in columns_v}
                new_row['time'] = timestamp
                for _, row in group.iterrows():
                    f_name = row['field_friendly_name']
                    if f_name in new_row:
                        new_row[f_name] = row['field_value']
                
                data_rows.append(new_row)
                search_time = timestamp 
                last_dt = current_dt

            if last_dt and start_time_dt:
                total_diff = (last_dt - start_time_dt).total_seconds()
                if total_diff >= SEGMENT_DURATION_SEC or stop_collecting:
                    break

        # Duomenų apdorojimas
        try:
            langas_egzistuoja = langas.winfo_exists()
        except RuntimeError:
            langas_egzistuoja = False
            break # Jei lango nebėra, nutraukiame fono ciklą visiškai
           
        if data_rows and langas_egzistuoja:
            print(">>> Segmentas surinktas. Vykdoma analize...")

            voice_df = pd.DataFrame(data_rows)
            start_time_f = voice_df['time'].values[0]
            end_time_f = voice_df['time'].values[-1]
            voice_df['time'] = pd.to_datetime(voice_df['time'])
            voice_df = voice_df.drop_duplicates(subset='time').set_index('time').resample('1s').asfreq().ffill().bfill().reset_index()

            QUERY_F = lb.build_face_query(start_time_f, end_time_f, db_conn)
            result_f = client.query(QUERY_F)
            points_f = list(result_f.get_points())

            if points_f:
                face_df = pd.DataFrame(points_f)
                face_df['time'] = pd.to_datetime(face_df['time'])
                face_df = face_df.drop_duplicates(subset='time').set_index('time').resample('1s').asfreq().ffill().bfill().reset_index()

                tmp_df = pd.merge(voice_df, face_df, on='time', how='outer').sort_values('time').reset_index(drop=True)

                common_columns = [col for col in tmp_df.columns if col in result_df.columns or col == 'time']
                if result_df.empty:
                    common_columns = tmp_df.columns.tolist()

                tmp_to_append = tmp_df[common_columns]

                if result_df.empty:
                    result_df = tmp_to_append
                else:
                    result_df = pd.concat([result_df, tmp_to_append], ignore_index=True)

                # Valymas ir regresija
                result_df_copy = result_df.copy()
                result_df_copy = result_df_copy.dropna(axis=1, how='all')
                cols_to_keep = [col for col in result_df_copy.columns if result_df_copy[col].nunique() > 1 or col == target_emotion]
                result_df_copy = result_df_copy[cols_to_keep].ffill().bfill()

                if not result_df_copy.empty:
                    if len(result_df_copy) > RECORDS_NUMBER:
                        result_df_copy = result_df_copy.tail(RECORDS_NUMBER)
                    
                    # LASSO ir TOP 10 ištraukimas
                    vardas, statistika, atrinkti_vardai = lb.rasti_itakingiausia_kintamaji(result_df_copy, main_emotion)
                    pilnas_vardas = lb.search_name(vardas, db_conn, prg_lang)

                    if isinstance(statistika, dict) and "tendencija" in statistika:
                        print(f"Vaizdui/Muzikai -> Vardas: {vardas}, Tendencija: {statistika['tendencija']}")
                        
                        # --- DISKOTEKOS SPALVŲ ATNAUJINIMAS ---
                        # Ištraukiame 10 emocijų vardus (emotion_db formatu) iš statistikos žodyno
                        top_10_sarasas = [item['vardas'] for item in statistika.get('top_10', [])]
                        cl.update_disco_colors(db_conn, top_10_sarasas)
                        # -------------------------------------

                        atlikejas, daina, daina_url = "N/A", "N/A", "N/A"
                        dabartinis_video = "Vaizdas isjungtas"

                        # MUZIKOS IR VAIZDO KEITIMAS (Naudojant pagrindinę emociją)
                        if lb.USER_SELECT in [1, 2]:
                            atlikejas, daina, daina_url = lb.exact_music_search(db_conn, emotion_nm, m_age, m_style, vardas, statistika['tendencija'])
                            lb.play_song(driver, atlikejas, daina)
                            
                            if lb.USER_SELECT == 2:
                                emo2_en = lb.search_name(vardas, db_conn, 'EN')
                                dabartinis_video = lb.play_video(db_conn, emotion_nm, statistika['tendencija'], m_age, emo2_en, ui_elements['video_frame_id'])
                                
                                # Apsaugome nuo TclError klaidos, kai langas jau uždarytas
                                try:
                                    if 'video_window' in ui_elements and ui_elements['video_window'].winfo_exists():
                                        langas.after(0, lambda dv=dabartinis_video: ui_elements['video_window'].title(dv))
                                except Exception:
                                    pass
                        
                        # OLS Regresija GUI
                        atrinkti_vardai = atrinkti_vardai + [main_emotion]
                        atrinkti_vardai = [v for v in atrinkti_vardai if v in result_df_copy.columns]
                        result_df_copy = result_df_copy[atrinkti_vardai].copy() 
                        
                        df_regr = result_df_copy.select_dtypes(include=[np.number])
                        r2, p_val, regr_results_df = create_regr_results(df_regr, main_emotion)

                        try:
                            if langas.winfo_exists():
                                langas.after(0, grid_valdymas, regr_results_df, langas, ui_elements, db_path, r2, p_val)
                                
                                if lb.USER_SELECT in [1, 2] and 'author' in ui_elements and 'title' in ui_elements:
                                    langas.after(0, lambda a=atlikejas: ui_elements['author'].config(text=f"Atlikėjas: {a}"))
                                    langas.after(0, lambda d=daina: ui_elements['title'].config(text=f"Kūrinys: {d}"))
                        except Exception as e:
                            print("GUI atnaujinimo klaida.")

                        # ISTORIJOS PILDYMAS
                        media_artist = atlikejas if lb.USER_SELECT in [1, 2] else "News:"
                        media_title = daina if lb.USER_SELECT in [1, 2] else "N/A"

                        nauja_eilute = pd.DataFrame([{
                            'start_time': start_time_f, 'end_time': end_time_f,
                            'coeficient': pilnas_vardas, 'tendency': statistika['tendencija'],
                            'R2': statistika['R2'], 'number_of_coeficients': statistika['atrinkta_kintamuju'],
                            'artist': media_artist, 'song': media_title,
                            'video_description': dabartinis_video if lb.USER_SELECT == 2 else "N/A"
                        }])
                        rezultatu_istorija = pd.concat([rezultatu_istorija, nauja_eilute], ignore_index=True)

            # (Čia yra esamos eilutės)
            # Išsaugome CSV
            result_df.to_csv(OUTPUT_FILENAME, index=False)
            rezultatu_istorija.to_csv(RESULT_FILENAME, index=False)
            search_time = end_time_f

            # --- NAUJA DALIS: 10 MIN. STRESINIO TESTO CIKLAS ---
            if time.time() - session_start_time >= 600:  # 600 sekundžių = 10 min.
                print("\n>>> [STRESINIS TESTAS] Praėjo 10 min. Sistemos pauzė ir tarpiniai laiškai...")
                
                # Sugeneruojame atsitiktinį sveiką skaičių iš intervalo [x; 10]
                tarpinis_vertinimas = str(random.randint(x_pradinis, 10))
                
                try:
                    # Kviečiame originalias siuntimo funkcijas (be jokių pakeitimų jų viduje)
                    lb.analyze_and_send_email(OUTPUT_FILENAME, RESULT_FILENAME, user_email, main_emotion, emotion_nm, selected_answer, tarpinis_vertinimas)
                    lb.analyze_and_send_email_temp(OUTPUT_FILENAME, RESULT_FILENAME, user_email, main_emotion, emotion_nm, selected_answer, tarpinis_vertinimas)
                    lb.analyze_and_send_email_self(OUTPUT_FILENAME, RESULT_FILENAME, 'arturas.kaklauskas@gmail.com', main_emotion, emotion_nm, selected_answer, tarpinis_vertinimas)
                    print(f">>> Tarpinės ataskaitos sėkmingai išsiųstos! Modelio sugeneruotas tarpinis įvertinimas: {tarpinis_vertinimas}")
                except Exception as e:
                    print(f">>> Klaida siunčiant tarpinius laiškus: {e}")
                
                # PRAVALOME DUOMENIS (kad neaugtų be galo)
                # Pagrindiniame faile paliekame paskutines 20 eilučių "apšilimui"
                if len(result_df) > 20:
                    result_df = result_df.tail(20)
                
                # Istorijai paliekame paskutinius 5 įrašus
                if len(rezultatu_istorija) > 5:
                    rezultatu_istorija = rezultatu_istorija.tail(5)
                    
                # Perkrauname laikmatį naujoms 10 minučių
                session_start_time = time.time()
                print(">>> Duomenys pravalyti. YouTube pailsėjo. Tęsiame rinkimą...\n")
            # ---------------------------------------------------

        else:
            time.sleep(1)
# --- STARTAS ---
if __name__ == "__main__":
    db_conn_main = sqlite3.connect(db_path)
    driver = None 

    # --- BEGALINIS CIKLAS PROGRAMOS GYVAVIMUI ---
    while True:
        gui_data = create_main_gui(db_conn_main, prg_lang, driver)
        
        # Jei vartotojas uždarė pradinį langą su 'X'
        if gui_data is None or gui_data[8] is None:
            if lb.media_player: lb.media_player.stop()
            if lb.video_player: lb.video_player.stop()

            print("Programa sėkmingai uždaryta vartotojo.")
            
            # --- NAUJA DALIS: Pranešimo langelis (Messagebox) ---
            import tkinter as tk
            from tkinter import messagebox
            
            tmp_root = tk.Tk()
            tmp_root.withdraw()  # Paslepiame tuščią foninį "Tkinter" langelį
            messagebox.showinfo("Information", "Program finished.")
            tmp_root.destroy()
            # ----------------------------------------------------
            
            os._exit(0)
            
        langas, ui_elements, e_idx, e_name, t_nm, s_auth, s_song, s_url, main_emotion, emotion_nm, user_email, selected_answer, m_style, m_age = gui_data
        
        if lb.USER_SELECT == 3:
            import main_news  
            print(f"Vartotojas {user_email} pasirinko naujienas emocijai {emotion_nm}")
            main_news.start_navigation(initial_emotion=emotion_nm, user_email=user_email)
            continue

        # DMX Inicializacija
        try:
            artnet_obj = StupidArtnet("127.0.0.1", 0, 512)
            print("Art-Net sistema paruosta.")
        except Exception as e:
            print(f"Art-Net inicializavimo klaida: {e}")
            artnet_obj = None

        if e_name:
            print(f"Startuojama su emocija: {main_emotion}")
            
            # --- PALEIDŽIAME DISKOTEKĄ SU PRADINE EMOCIJA ---
            cl.update_disco_colors(db_conn_main, [main_emotion])
            cl.start_disco(artnet_obj)

            # Paleidžiame duomenų rinkimą atskiroje gijoje (PRIDĖTI DU KINTAMIEJI PABAIGOJE)
            thread = threading.Thread(target=duomenu_rinkimo_ciklas, 
                                     args=(langas, ui_elements, e_name, t_nm, db_path, main_emotion, emotion_nm, m_style, m_age, driver, user_email, selected_answer))
            thread.daemon = True
            thread.start()
            
            # Užblokuojame pagrindinį procesą, kol stebėjimo langas atidarytas
            langas.mainloop()
            
            # --- ŠIS KODAS ĮVYKSTA TIK UŽDARIUS STEBĖJIMO LANGĄ ---
            print(f"\nSeansas baigėsi. Vartotojas: {user_email}, Emocija: {main_emotion}")
            
            # Stabdome diskoteką
            cl.stop_disco()

            # NAUJA: Stabdome muziką ir video
            if lb.media_player: lb.media_player.stop()
            if lb.video_player: lb.video_player.stop()

            if artnet_obj:
                print(">>> Išjungiamos šviesos...")
                cl.safe_send_artnet(artnet_obj, [0] * 512)

            # Klausimynas ir laiškai
            final_val_str = lb.final_eval(db_conn_main, prg_lang, main_emotion)
            try:
                final_val = int("".join(filter(str.isdigit, final_val_str.split(' ')[0])))
            except:
                final_val = 5

            lb.analyze_and_send_email(OUTPUT_FILENAME, RESULT_FILENAME, user_email, main_emotion, emotion_nm, selected_answer, final_val)
            lb.analyze_and_send_email_temp(OUTPUT_FILENAME, RESULT_FILENAME, user_email, main_emotion, emotion_nm, selected_answer, final_val)
            lb.analyze_and_send_email_self(OUTPUT_FILENAME, RESULT_FILENAME, 'arturas.kaklauskas@gmail.com', main_emotion, emotion_nm, selected_answer, final_val)

            print("\n--- Ataskaitos išsiųstos. Grįžtama į pradinį ekraną ---\n")

# =========================================================================
# ATSARGINIS PLANAS: Griežtas 20 sek. veido duomenų langas
# Naudoti, jei dabartinė (natūralaus kaupimo) logika neduoda pakankamai 
# duomenų ir reikia dirbtinai užpildyti spragas.
# 
# Kur keisti: main.py faile, iškart po voice_df = pd.DataFrame(data_rows)
# (maždaug ties 138-139 eilutėmis).
#
# Pakeisti šias eilutes:
# start_time_f = voice_df['time'].values[0]
# end_time_f = voice_df['time'].values[-1]
#
# Į šias:
# start_time_f = start_time_dt.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
# end_time_dt = start_time_dt + datetime.timedelta(seconds=SEGMENT_DURATION_SEC)
# end_time_f = end_time_dt.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
# =========================================================================