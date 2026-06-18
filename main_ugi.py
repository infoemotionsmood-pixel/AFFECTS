import sqlite3
import tkinter as tk
from tkinter import ttk
from tkinter import messagebox
import pandas as pd
import numpy as np
import library as lb
import statsmodels.api as sm  

def create_regr_results(data, Y):
    y = data[Y]
    X = data.drop(columns=[Y])
    X_with_const = sm.add_constant(X)

    model = sm.OLS(y, X_with_const).fit()
    
    r2 = model.rsquared
    f_pvalue = model.f_pvalue

    std_y = np.std(y)
    std_x = np.std(X_with_const, axis=0)
    std_beta = model.params * (std_x / std_y)

    mean_y = np.mean(y)
    mean_x = np.mean(X_with_const, axis=0)
    elasticity = model.params * (mean_x / mean_y)

    columns = ['Parametras'] + list(X_with_const.columns)
    results_list = [
        ['Beta coef.'] + list(model.params.values),
        ['p'] + list(model.pvalues.values),
        ['Std. Beta'] + list(std_beta.values),
        ['Elasticity'] + list(elasticity.values)
    ]
    
    regr_df = pd.DataFrame(results_list, columns=columns)

    return r2, f_pvalue, regr_df

def create_main_gui(conn, language, driver):
    results = {"emo_idx": None, "emo_db_name": None, "trend_nm": None, "m_style": None, "m_age": None}
    song = {"author": None, "song": None, "album": None, "year": None, "url": None}
    ui_elements = {}

    QUERY_SONG = '''
        SELECT Author, Title, Album, year, spotify_url 
        FROM Music 
        WHERE 
        Emotion1_Id = (SELECT Id FROM emotions WHERE emotion_EN = ?) AND 
        Age_Id = (SELECT Id FROM Age WHERE age_EN = ?) AND 
        Style_Id = (SELECT Id FROM Music_styles WHERE Style_EN = ?) AND 
        Emotion2_Id = ? AND 
        Trend_Id = (SELECT Id FROM Trend WHERE Direction = ?) 
        ORDER BY RANDOM() LIMIT 1
    '''

    QUERY_SONG_SH = '''
        SELECT Author, Title, Album, year, spotify_url 
        FROM Music 
        WHERE 
        Emotion1_Id = (SELECT Id FROM emotions WHERE emotion_EN = ?) AND 
        Age_Id = (SELECT Id FROM Age WHERE age_EN = ?) AND 
        Style_Id = (SELECT Id FROM Music_styles WHERE Style_EN = ?) 
        ORDER BY RANDOM() LIMIT 1
    '''

    cursor = conn.cursor()

    col_conf = 'answer_LT' if language == 'LT' else 'answer_EN'
    cursor.execute(f"SELECT DISTINCT {col_conf} FROM Confidence_Logic ORDER BY answer_nr")
    confidence_options = [row[0] for row in cursor.fetchall()]

    style_options = []

    if language == 'EN':
        label_text = "Select the emotion you want to improve: "
        emotion_col = "emotion_EN"
        label_email = "Enter Your e-mail address: "
    else:
        label_text = "Pasirinkite emociją, kurią norite gerinti: "
        emotion_col = "emotion_LT"
        label_email = "Įveskite Jūsų e-pašto adresą: "

    cursor = conn.cursor()
    cursor.execute(f"SELECT emotion_db, {emotion_col} FROM emotions WHERE Id IN (SELECT DISTINCT Emotion1_Id FROM Music)")
    db_rows = cursor.fetchall()
    emotions_dict = {row[1]: row[0] for row in db_rows if row[1] is not None}
    options = list(emotions_dict.keys())

    root = tk.Tk()
    root.title("Multimedia Selector" if language == 'EN' else "Multimedia Pasirinkimai")
  
    selection_made = tk.BooleanVar(value=False)

    window_width = 600
    window_height = 500
    screen_width = root.winfo_screenwidth()
    screen_height = root.winfo_screenheight()
    
    center_x = int(screen_width/2 - window_width/2)
    center_y = int(screen_height/2 - window_height/2)
    root.geometry(f'{window_width}x{window_height}+{center_x}+{center_y}')
    

    # --- NAUJA DALIS: RADIO MYGTUKAI REŽIMO PASIRINKIMUI ---
    lbl_radio = tk.Label(root, text="Select Mode:" if language == 'EN' else "Pasirinkite režimą:", font=('Arial', 10, 'bold'))
    lbl_radio.pack(pady=(15, 5))

    user_choice_var = tk.IntVar(value=1)

    rb_music = tk.Radiobutton(root, text="Music", variable=user_choice_var, value=1)
    rb_music.pack()

    rb_video = tk.Radiobutton(root, text="Video", variable=user_choice_var, value=2)
    rb_video.pack()

    rb_news = tk.Radiobutton(root, text="News", variable=user_choice_var, value=3)
    rb_news.pack()
    # -------------------------------------------------------

    btn_text = "Confirm" if language == 'EN' else "Patvirtinti"
    
    emotion_nm = None
    main_emotion = None
    user_email = None

    def on_confirm():
        nonlocal emotion_nm, main_emotion, user_email
        
        # Kietai užkoduojame vertes
        # (Pastaba: įsitikinkite, kad "Confident" tiksliai atitinka pavadinimą 'emotion_db' stulpelyje)
        emotion_nm = "Confident" 
        main_emotion = "EDP-Confident" 
        user_email = "virgis12345@gmail.com"
        
        # Įrašome vartotojo pasirinkimą (Music, Video, News) į globalų kintamąjį
        lb.USER_SELECT = user_choice_var.get()
        
        # Sunaikiname radio mygtukus
        lbl_radio.destroy()
        rb_music.destroy()
        rb_video.destroy()
        rb_news.destroy()
        
        btn_confirm.destroy()
        
        selection_made.set(True)

    btn_confirm = tk.Button(root, text=btn_text, font=('Arial', 9, 'bold'),
                            bg='#e1e1e1', command=on_confirm)
    btn_confirm.pack(pady=20)

    root.wait_variable(selection_made)

    col_age = 'age_LT' if language == 'LT' else 'age_EN'
    
    cursor.execute(f"SELECT {col_age} FROM Age")
    
    age_options = [row[0] for row in cursor.fetchall()]

    print(f"Laukimas baigtas. Tęsiame su: {main_emotion}")

    # --- NAUJA: Jei pasirinktos naujienos, iškart uždarome ir grąžiname duomenis ---
    if lb.USER_SELECT == 3:
        root.destroy()
        # Grąžiname tik tai, ko reikia naujienoms (emotion_nm ir user_email), kiti None
        return None, ui_elements, None, None, None, None, None, None, main_emotion, emotion_nm, user_email, None, None, None
    # ------------------------------------------------------------------------------

    question_col = "question_EN" if language == 'EN' else "question_LT"

    cursor.execute(f"SELECT {question_col} FROM emotions WHERE emotion_db = ?", (main_emotion,))
    row = cursor.fetchone()

    if row:
        conf_label = row[0]
    else:
        conf_label = ""

    ui_texts = {
        'LT': {
            'conf_label': "Kaip šiuo metu vertinate savo gebėjimą sėkmingai susidoroti su Jums kylančiais iššūkiais ar užduotimis?",
            'age_label': "Apibūdinkite save:",
            'style_label': "Kokią muziką jūs labiausiai mėgstate?",
            'btn': "Start"
        },
        'EN': {
            'conf_label': "How do you currently rate your ability to successfully cope with the challenges or tasks you face?",
            'age_label': "Describe yourself:",
            'style_label': "What kind of music do you like the most?",
            'btn': "Start"
        }
    }
    texts = ui_texts[language]

    conf_lbl = tk.Label(root, text=conf_label, wraplength=550, font=("Arial", 10, "bold"))
    conf_lbl.pack(pady=(30, 5))
    conf_combo = ttk.Combobox(root, values=confidence_options, width=75, state="readonly")
    conf_combo.pack(pady=5)
    if confidence_options: conf_combo.current(0)

    age_lbl = tk.Label(root, text=texts['age_label'], font=("Arial", 10, "bold"))
    age_lbl.pack(pady=(20, 5))
    age_combo = ttk.Combobox(root, values=age_options, width=40, state="readonly")
    age_combo.pack(pady=5)
    if age_options: age_combo.current(0)

    style_lbl = tk.Label(root, text=texts['style_label'], font=("Arial", 10, "bold"))
    style_lbl.pack(pady=(20, 5))
    
    style_combo = ttk.Combobox(root, values=style_options, width=40, state="readonly")
    style_combo.pack(pady=5)
    if style_options: style_combo.current(0)

    # --- NAUJA DALIS: Paveldo tipo pasirinkimas (TIK VIDEO REŽIMUI) ---
    heritage_lbl = None
    heritage_combo = None
    
    if lb.USER_SELECT == 2:
        her_label_text = "What type of heritage will you choose?" if language == 'EN' else "Kokį paveldo tipą jūs pasirinksite?"
        heritage_lbl = tk.Label(root, text=her_label_text, font=("Arial", 10, "bold"))
        heritage_lbl.pack(pady=(20, 5))
        
        # Ištraukiame tipus iš duomenų bazės her_types lentelės
        cursor.execute("SELECT type FROM her_types")
        her_types_rows = cursor.fetchall()
        her_types_options = [r[0] for r in her_types_rows] if her_types_rows else ["Nėra duomenų"]
        
        heritage_combo = ttk.Combobox(root, values=her_types_options, width=40, state="readonly")
        heritage_combo.pack(pady=5)
        if her_types_options:
            heritage_combo.current(0)
    # ------------------------------------------------------------------

    def on_age_selected(event):
        selected_age = age_combo.get()
        if not selected_age: return

        cursor.execute("SELECT Id FROM emotions WHERE emotion_db = ?", (main_emotion,))
        res_emo = cursor.fetchone()
        if not res_emo: return
        emo_id = res_emo[0]

        col_age_db = 'age_LT' if language == 'LT' else 'age_EN'
        cursor.execute(f"SELECT Id FROM Age WHERE {col_age_db} = ?", (selected_age,))
        res_age = cursor.fetchone()
        if not res_age: return
        age_id = res_age[0]

        col_style_db = 'Style_LT' if language == 'LT' else 'Style_EN'
        
        cursor.execute(f"SELECT {col_style_db} FROM Music_styles")

        new_styles = [row[0] for row in cursor.fetchall()]
        
        style_combo['values'] = new_styles
        if new_styles:
            style_combo.current(0)
        else:
            style_combo.set('') 

    age_combo.bind("<<ComboboxSelected>>", on_age_selected)

    if age_options:
        on_age_selected(None)

    def on_start():
        selected_answer = conf_combo.get()
        ui_elements['selected_emotion'] = selected_answer
        results["m_style"] = style_combo.get() 
        results["m_age"] = age_combo.get()  
   
        # --- NAUJA DALIS: Išsaugome tipą į globalų kintamąjį ---
        if lb.USER_SELECT == 2 and heritage_combo is not None:
            lb.SELECT_HER_TYPE = heritage_combo.get()
        # -------------------------------------------------------

        cursor.execute(f"""
            SELECT emotion_db, trend 
            FROM Confidence_Logic 
            WHERE {col_conf} = ? 
            ORDER BY RANDOM() 
            LIMIT 1
        """, (selected_answer,))
        
        row = cursor.fetchone()
        if row:
            emo_db_name = row[0]  
            trend_nm = row[1]     
            
            col_emo_friendly = 'emotion_LT' if language == 'LT' else 'emotion_EN'
            cursor.execute(f"""
                SELECT Id, {col_emo_friendly} 
                FROM emotions 
                WHERE emotion_db = ?
            """, (emo_db_name,))
            
            emo_row = cursor.fetchone()
            if emo_row:
                results["emo_idx"] = emo_row[0]      
                results["emo_db_name"] = emo_db_name 
                results["trend_nm"] = trend_nm       
                
                emo_fl_name = emo_row[1]
                print(f"Logika: parinkta emocija '{emo_fl_name}' ({emo_db_name}), kryptis '{trend_nm}'")
                
                # --- IŠVALOME LANGĄ VISIEMS REŽIMAMS ---
                conf_lbl.destroy()
                conf_combo.destroy()
                age_lbl.destroy()
                age_combo.destroy()
                style_lbl.destroy()
                style_combo.destroy()
                if heritage_lbl: heritage_lbl.destroy()
                if heritage_combo: heritage_combo.destroy()
                start_btn.destroy()

                # --- TIKRINAME VARTOTOJO PASIRINKIMĄ (1=Music, 2=Video, 3=News) ---
                if lb.USER_SELECT in [1, 2]:
                    cursor.execute(QUERY_SONG, (
                        emotion_nm, results["m_age"], results["m_style"], results["emo_idx"], results["trend_nm"]
                    ))
                    song_row = cursor.fetchone()
                    if not song_row:
                        cursor.execute(QUERY_SONG_SH, (emotion_nm, results["m_age"], results["m_style"]))
                        song_row = cursor.fetchone()
                        
                    if song_row:
                        song["author"] = song_row[0]
                        song["song"] = song_row[1]
                        song["url"] = song_row[4]
                        
                        lb.play_song(driver, song["author"], song["song"])
                        
                        tk.Label(root, text="DABAR GROJAME", font=("Arial", 12, "bold"), fg="#4CAF50").pack(pady=20)
                        ui_elements['title'] = tk.Label(root, text=f"Kūrinys: {song['song']}", font=("Arial", 10))
                        ui_elements['title'].pack()
                        ui_elements['author'] = tk.Label(root, text=f"Atlikėjas: {song['author']}", font=("Arial", 10))
                        ui_elements['author'].pack()

                    # --- VAIZDO PALEIDIMAS (JEI PASIRINKTAS REŽIMAS 2) ---
                    if lb.USER_SELECT == 2:
                        cursor.execute("SELECT emotion_EN FROM emotions WHERE emotion_db = ?", (emo_db_name,))
                        emo2_en_row = cursor.fetchone()
                        emo2_en = emo2_en_row[0] if emo2_en_row else ""
                        
                        video_window = tk.Toplevel(root)
                        video_window.title("Vaizdas" if language == 'LT' else "Video")
                        video_window.geometry("400x700")
                        video_window.configure(bg="black")
                        
                        video_frame = tk.Frame(video_window, bg="black")
                        video_frame.pack(fill=tk.BOTH, expand=True)
                        video_window.update()
                        
                        ui_elements['video_frame_id'] = video_frame.winfo_id()
                        ui_elements['video_window'] = video_window
                        
                        def on_video_closing():
                            pass
                        video_window.protocol("WM_DELETE_WINDOW", on_video_closing)
                        
                        # Čia naudojamas emotion_EN pagal Jūsų ankstesnę taisyklę
                        video_name = lb.play_video(conn, emotion_nm, trend_nm, results["m_age"], emo2_en, ui_elements['video_frame_id'])
                        ui_elements['video_window'].title(video_name) # <--- Priskiriame pavadinimą langui
                elif lb.USER_SELECT == 3:
                    # Čia ateityje bus Naujienų pirmojo paleidimo logika
                    pass

                root.quit()

    start_btn = tk.Button(root, text=texts['btn'], command=on_start, width=15, bg="#4CAF50", fg="white", font=("Arial", 10, "bold"))
    start_btn.pack(pady=40)
    root.mainloop()

    selected_answer = ui_elements['selected_emotion']
    
    return root, ui_elements, results["emo_idx"], results["emo_db_name"], results["trend_nm"], song["author"], song["song"], song["url"], main_emotion, emotion_nm, user_email, selected_answer, results["m_style"], results["m_age"]

def grid_valdymas(df, root, ui_elements, db_path, r2_val, p_val):
    if 'grid_container' in ui_elements:
        ui_elements['grid_container'].destroy()

    container = tk.Frame(root, bg="white")
    container.pack(pady=5, padx=10, fill='x', expand=False) 
    ui_elements['grid_container'] = container

    info_frame = tk.Frame(container, bg="white")
    info_frame.pack(fill='x', side='top', pady=(0, 10))

    p_color = "#27AE60" if p_val < 0.05 else "#C0392B"
    
    tk.Label(info_frame, text=f"Modelio tikslumas R² = {r2_val:.4f}", 
             font=('Arial', 10, 'bold'), bg="white", fg="#2C3E50").pack(anchor='w')
    tk.Label(info_frame, text=f"Modelio reikšmingumas p = {p_val:.4f}", 
             font=('Arial', 10, 'bold'), bg="white", fg=p_color).pack(anchor='w')

    canvas_height = 160 
    canvas = tk.Canvas(container, bg="white", highlightthickness=0, height=canvas_height)
    vsb = tk.Scrollbar(container, orient="vertical", command=canvas.yview)
    hsb = tk.Scrollbar(container, orient="horizontal", command=canvas.xview)
    
    scrollable_frame = tk.Frame(canvas, bg="white")
    scrollable_frame.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
    canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
    canvas.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

    canvas.pack(side="top", fill="x", expand=False)
    hsb.pack(side="bottom", fill="x")
    vsb.pack(side="right", fill="y", before=hsb) 

    significant_cols = []
    if 'Parametras' in df.columns:
        p_row = df[df['Parametras'] == 'p']
        if not p_row.empty:
            for col in df.columns:
                if col != 'Parametras':
                    try:
                        val = float(p_row[col].values[0])
                        if val < 0.05:
                            significant_cols.append(col)
                    except: continue

    temp_conn = sqlite3.connect(db_path)
    cursor = temp_conn.cursor()
    cursor.execute("SELECT emotion_db, emotion_EN FROM emotions")
    rows = cursor.fetchall()
    emotions_map = {row[0]: row[1] for row in rows}

    for j, col_name in enumerate(df.columns):
        w = 25 if j == 0 else 12
        bg = "#F1C40F" if col_name in significant_cols else "#2C3E50"
        fg = "black" if col_name in significant_cols else "white"

        display_text = emotions_map.get(col_name, col_name)

        lbl = tk.Label(scrollable_frame, text=display_text, 
                       font=('Arial', 8, 'bold'), bg=bg, fg=fg,
                       borderwidth=1, relief="solid", width=w)
        lbl.grid(row=0, column=j, sticky='nsew')
    temp_conn.close()

    for i, row in df.iterrows():
        base_bg = "#F9F9F9" if i % 2 == 0 else "white"
        for j, (col_name, value) in enumerate(row.items()):
            val_str = f"{value:.4f}" if isinstance(value, float) else str(value)
            
            cell_bg = "#FFF59D" if col_name in significant_cols else base_bg
            
            anc = 'w' if j == 0 else 'center'
            w = 25 if j == 0 else 12

            cell = tk.Label(scrollable_frame, text=val_str, font=('Arial', 8), 
                            bg=cell_bg, borderwidth=1, relief="solid", 
                            width=w, anchor=anc, padx=5)
            cell.grid(row=i+1, column=j, sticky='nsew')