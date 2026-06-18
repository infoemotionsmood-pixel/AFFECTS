import tkinter as tk
from tkinter import ttk
import json
import news_lib as nl
import mail_lib as ml  
import threading 
import datetime
import os
import sqlite3

def start_navigation(initial_emotion='Happy', user_email='virgis12345@gmail.com'):
    # Globalūs kintamieji duomenų saugojimui
    global session_log, initial_emotion_rating, final_emotion_rating, USER_EMOTION, GLOBAL_NEWS_LIST, TARGET_EMAIL
    
    session_log = []
    initial_emotion_rating = None
    final_emotion_rating = None
    USER_EMOTION = initial_emotion 
    GLOBAL_NEWS_LIST = [] 
    TARGET_EMAIL = user_email

    CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
    DB_PATH = os.path.join(CURRENT_DIR, "DATABASE", "multimedia.db")

    def log_event(event_text, detail=""):
        """Pagalbinė funkcija laiko ir įvykio fiksavimui."""
        now = datetime.datetime.now(datetime.timezone.utc)
        time_to = now.strftime("%Y-%m-%dT%H:%M:%SZ")
        
        entry = f"{time_to} | {event_text}"
        if detail:
            entry += f": {detail}"
        
        session_log.append(entry)
        print(f"LOG: {entry}")

    def get_time_from_log(event_name):
        """Ištraukia pirmą pasitaikiusį laiko žymeklį pagal įvykio pavadinimą."""
        for entry in session_log:
            if event_name in entry:
                return entry.split(' | ')[0]
        return None

    def show_initial_rating_ui(emotion):
        for widget in main_frame.winfo_children():
            widget.destroy()

        tk.Label(main_frame, text=f"Rate your {emotion} now:", font=('Arial', 14, 'bold')).pack(pady=(80, 20))
        
        rating_var = tk.StringVar(value="1")
        rating_combo = ttk.Combobox(main_frame, textvariable=rating_var, values=list(range(1, 11)), state="readonly", font=('Arial', 12), width=5)
        rating_combo.pack(pady=10)

        def on_next():
            global initial_emotion_rating
            initial_emotion_rating = rating_var.get()
            log_event("Initial Emotion Rating", f"{emotion} = {initial_emotion_rating}/10")
            show_config_ui()

        next_btn = tk.Button(main_frame, text="Next", command=on_next, bg="#4CAF50", fg="white", font=('Arial', 12, 'bold'), width=15)
        next_btn.pack(pady=30)

    def show_config_ui():
        for widget in main_frame.winfo_children():
            widget.destroy()

        tk.Label(main_frame, text="Select Age Group:", font=('Arial', 10, 'bold')).pack(pady=(10, 0))
        
        # --- Dinaminis amžiaus grupių užkrovimas iš duomenų bazės ---
        try:
            conn = sqlite3.connect(DB_PATH)
            cursor = conn.cursor()
            cursor.execute("SELECT DISTINCT age_EN FROM Age")
            # Ištraukiame reikšmes (atmetame tuščius None, jei tokių būtų)
            age_options = [row[0] for row in cursor.fetchall() if row[0]]
            conn.close()
        except Exception as e:
            print(f"Klaida skaitant amžių iš DB: {e}")
            # Atsarginis variantas
            age_options = ["Family", "Woman", "Man"] 

        age_menu = ttk.Combobox(main_frame, textvariable=age_var, values=age_options, state="readonly", width=20)
        age_menu.pack(pady=5)
        
        # Saugiklis: Nustatome pirmą reikšmę iš DB kaip numatytąją
        if age_options and age_var.get() not in age_options:
            age_var.set(age_options[0])

        tk.Label(main_frame, text="Write your keywords and prioritise them (1-5):", font=('Arial', 10, 'bold')).pack(pady=(15, 5))

        global keyword_fields
        keyword_fields = []
        for i in range(7):
            row_frame = tk.Frame(main_frame)
            row_frame.pack(pady=2)
            ent = tk.Entry(row_frame, width=30)
            ent.pack(side=tk.LEFT, padx=5)
            prio_var = tk.IntVar(value=1)
            prio_menu = ttk.Combobox(row_frame, textvariable=prio_var, values=[1, 2, 3, 4, 5], state="readonly", width=3)
            prio_menu.pack(side=tk.LEFT, padx=5)
            keyword_fields.append((ent, prio_var))

        done_btn = tk.Button(main_frame, text="Done", command=on_done, bg="#4CAF50", fg="white", font=('Arial', 11, 'bold'), width=15)
        done_btn.pack(pady=20)

    def on_done():
        log_event("Start Time")
        data = {"language": lang_var.get(), "age_group": age_var.get(), "keywords": []}
        for entry, priority in keyword_fields:
            word = entry.get().strip()
            if word: data["keywords"].append({"word": word, "priority": priority.get()})
                
        if data["language"] == "English":
            show_loading_screen()
            def run_search():
                global GLOBAL_NEWS_LIST
                top_5_news, df = nl.search_english_news(data["keywords"], data["age_group"], USER_EMOTION)
                GLOBAL_NEWS_LIST = top_5_news
                root.after(0, lambda: show_results_ui(top_5_news) if top_5_news else reset_ui_on_error())
            threading.Thread(target=run_search, daemon=True).start()

    def show_loading_screen():
        for widget in main_frame.winfo_children(): widget.destroy()
        tk.Label(main_frame, text="Searching and analyzing news...", font=('Arial', 14, 'bold')).pack(expand=True, pady=20)
        spinner_label = tk.Label(main_frame, text="◐", font=('Arial', 30))
        spinner_label.pack(expand=True)
        def animate_spinner(angle=0):
            chars = ["◐", "◓", "◑", "◒"]
            if spinner_label.winfo_exists():
                spinner_label.config(text=chars[angle % 4])
                root.after(200, lambda: animate_spinner(angle + 1))
        animate_spinner()

    def reset_ui_on_error():
        for widget in main_frame.winfo_children(): widget.destroy()
        tk.Label(main_frame, text="No news found.", fg="red").pack(expand=True)

    def show_results_ui(top_5_news):
        for widget in main_frame.winfo_children(): widget.destroy()
        log_event("News List Loaded")

        tk.Label(main_frame, text="Select a news article for you:", font=('Arial', 12, 'bold')).pack(pady=(10, 5))
        titles = [article['Title'] for article in top_5_news]
        selected_title = tk.StringVar()
        combo = ttk.Combobox(main_frame, textvariable=selected_title, values=titles, state="readonly", width=80)
        combo.pack(pady=5)
        
        text_frame = tk.Frame(main_frame)
        text_frame.pack(pady=10, fill=tk.BOTH, expand=True)
        scrollbar = tk.Scrollbar(text_frame); scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        news_text = tk.Text(text_frame, wrap=tk.WORD, yscrollcommand=scrollbar.set, font=('Arial', 11), height=15)
        news_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.config(command=news_text.yview)

        def on_combo_select(event):
            chosen_title = selected_title.get()
            log_event("Selection Changed", chosen_title)
            for article in top_5_news:
                if article['Title'] == chosen_title:
                    news_text.config(state=tk.NORMAL)
                    news_text.delete(1.0, tk.END)
                    news_text.insert(tk.END, article.get('Full_Text', 'Turinio nėra.'))
                    news_text.config(state=tk.DISABLED)
                    break

        combo.bind("<<ComboboxSelected>>", on_combo_select)
        if titles: combo.current(0); on_combo_select(None)

        def on_finish_reading():
            log_event("Finished Reading")
            show_rating_ui(USER_EMOTION)
        tk.Button(main_frame, text="Finish", command=on_finish_reading, bg="#f44336", fg="white", font=('Arial', 11, 'bold'), width=15).pack(pady=15)

    def show_rating_ui(emotion):
        for widget in main_frame.winfo_children(): widget.destroy()
        tk.Label(main_frame, text=f"Rate your {emotion} now:", font=('Arial', 14, 'bold')).pack(pady=(80, 20))
        rating_var = tk.StringVar(value="10") 
        ttk.Combobox(main_frame, textvariable=rating_var, values=list(range(1, 11)), state="readonly", font=('Arial', 12), width=5).pack(pady=10)
        
        def on_final_finish():
            global final_emotion_rating
            final_emotion_rating = rating_var.get()
            log_event("Emotion Rated", f"{USER_EMOTION} = {final_emotion_rating}/10")
            log_event("End Time")
            
            print("\nPradedamas pilnas duomenu apdorojimas (Face + Voice)...")
            
            start_t = get_time_from_log("Start Time")
            end_t = get_time_from_log("End Time")
            
            face_df = ml.get_face_emotion_data(start_t, end_t)
            voice_df = ml.get_voice_emotion_data(start_t, end_t)
            
            merged_df = ml.merge_emotion_dataframes(face_df, voice_df)
            db_col = ml.get_db_column_by_emotion(USER_EMOTION)
            
            if not merged_df.empty and db_col:
                clean_df, final_end_t = ml.harmonize_and_extend_session(
                    merged_df, db_col, initial_emotion_rating, final_emotion_rating, end_t
                )
                
                plot_path = ml.create_session_plot(clean_df, USER_EMOTION, session_log)
                pdf_path, raw_csv_path = ml.generate_radar_pdf_report(clean_df)
                TARGET_EMAIL = 'virgis12345@gmail.com'
                print("Siunciame 1 is 3 laiska...")
                ml.send_first_email(TARGET_EMAIL, age_var.get(), USER_EMOTION, start_t, final_end_t, GLOBAL_NEWS_LIST, plot_path)
                
                if pdf_path:
                    print("Siunciame 2 is 3 laiska (su PDF)...")
                    ml.send_second_email(TARGET_EMAIL, age_var.get(), USER_EMOTION, start_t, final_end_t, GLOBAL_NEWS_LIST, plot_path, pdf_path)
                
                if pdf_path and raw_csv_path:
                    print("Siunciame 3 is 3 laiska (Pilna analitika + CSV)...")
                    ml.send_third_email(TARGET_EMAIL, age_var.get(), USER_EMOTION, start_t, final_end_t, GLOBAL_NEWS_LIST, plot_path, pdf_path, raw_csv_path)

                print("\nVisos ataskaitos sekmingai issiustos.")
                
                if plot_path and os.path.exists(plot_path): os.remove(plot_path)
                if pdf_path and os.path.exists(pdf_path): os.remove(pdf_path)
                
            else:
                print("Klaida: Nepavyko gauti arba apjungti pakankamai duomenu (Face/Voice).")

            root.destroy()

        tk.Button(main_frame, text="Finish", command=on_final_finish, bg="#4CAF50", fg="white", font=('Arial', 12, 'bold'), width=15).pack(pady=30)

    # --- LANGO PALEIDIMAS ---
    global root, main_frame, lang_var, age_var
    root = tk.Tk(); root.title("User Profile Setup")
    root.geometry('750x550')
    main_frame = tk.Frame(root); main_frame.pack(fill=tk.BOTH, expand=True, padx=20, pady=20)
    lang_var = tk.StringVar(value="English"); age_var = tk.StringVar(value="Family")
    show_initial_rating_ui(USER_EMOTION)
    root.mainloop()

# Leidžia paleisti main.py tiesiogiai savarankiškam testavimui
if __name__ == "__main__":
    start_navigation()