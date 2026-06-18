import random
import time
import threading

# Globalūs kintamieji, skirti valdyti foninį "diskotekos" ciklą
_disco_colors = [(0, 0, 0, 0)] * 10
_disco_running = False
_disco_thread = None

def get_color_by_emotion_db(conn, emotion_db_name):
    """
    Ieško spalvos pagal emotion_db. Jei neranda (arba paduodamas tuščias tekstas), 
    ištraukia visiškai atsitiktinę spalvą iš lentelės.
    """
    QUERY = """
        SELECT R_F, G_F, B_F, W_F, R_T, G_T, B_T, W_T 
        FROM Emo_Col 
        WHERE Emotion2_Id = (SELECT Id FROM emotions WHERE emotion_db = ?) 
        ORDER BY RANDOM() LIMIT 1
    """
    cursor = conn.cursor()
    try:
        cursor.execute(QUERY, (emotion_db_name,))
        result = cursor.fetchone()
    except Exception as e:
        print(f"DB klaida spalvose: {e}")
        return (0, 0, 0, 0)

    # Jei nerado pagal emociją, traukiame bet kokią atsitiktinę iš visos lentelės
    if result is None:
        try:
            cursor.execute("SELECT R_F, G_F, B_F, W_F, R_T, G_T, B_T, W_T FROM Emo_Col ORDER BY RANDOM() LIMIT 1")
            result = cursor.fetchone()
        except:
            return (0, 0, 0, 0)
        
        if result is None:
            return (0, 0, 0, 0)

    R_F, G_F, B_F, W_F, R_T, G_T, B_T, W_T = result
    
    red_var = random.randint(min(R_F, R_T), max(R_F, R_T))
    green_var = random.randint(min(G_F, G_T), max(G_F, G_T))
    blue_var = random.randint(min(B_F, B_T), max(B_F, B_T))
    
    # Baltas kanalas nunulinamas
    return (red_var, green_var, blue_var, 0)


def update_disco_colors(conn, emotions_list):
    """
    Priima sąrašą su emotion_db vardais (pvz. iš LASSO). 
    Paskaičiuoja 10 spalvų masyvą. Jei paduota mažiau nei 10 emocijų, 
    trūkstamos spalvos priskiriamos atsitiktinai.
    """
    global _disco_colors
    new_colors = []
    
    # 1. Paimame spalvas pagal atsiųstas emocijas
    for emo in emotions_list:
        col = get_color_by_emotion_db(conn, emo)
        new_colors.append(col)
        
    # 2. Papildome masyvą iki 10 atsitiktinėmis spalvomis (paduodame bet kokį tekstą)
    while len(new_colors) < 10:
        col = get_color_by_emotion_db(conn, "RANDOM_FILLER")
        new_colors.append(col)
        
    # Saugiai pakeičiame globalų masyvą, kurį naudoja foninis ciklas
    _disco_colors = new_colors[:10]


def safe_send_artnet(artnet, data):
    """
    Saugiai išsiunčia duomenis į QLC+. 
    Jei Art-Net objektas nesukurtas, ignoruoja.
    """
    try:
        if artnet is not None:
            artnet.set(data)
            artnet.show()
    except Exception:
        pass


def _disco_loop(artnet):
    """
    Vidinis foninis ciklas. Kas 2 sekundes perjungs spalvą iš _disco_colors masyvo.
    """
    global _disco_running, _disco_colors
    idx = 0
    while _disco_running:
        # Paimame dabartinę spalvą iš 10-uko
        r, g, b, w = _disco_colors[idx % 10]
        
        # Ruošiame 5 kanalų paketą
        data = [0] * 512
        data[0] = r
        data[1] = g
        data[2] = b
        data[3] = w
        data[4] = 0  # Stroboskopas išjungtas
        
        safe_send_artnet(artnet, data)
        idx += 1
        
        # Laukiame 2 sekundes prieš kitą perjungimą
        # Skaidome laukimą dalimis (po 0.1s), kad programos uždarymas suveiktų greitai
        for _ in range(20):
            if not _disco_running:
                break
            time.sleep(0.1)


def start_disco(artnet):
    """
    Paleidžia foninį diskotekos ciklą, jei jis dar neveikia.
    """
    global _disco_running, _disco_thread
    if not _disco_running:
        _disco_running = True
        _disco_thread = threading.Thread(target=_disco_loop, args=(artnet,))
        _disco_thread.daemon = True
        _disco_thread.start()
        print(">>> Diskotekos sviesu ciklas paleistas.")


def stop_disco():
    """
    Sustabdo foninį diskotekos ciklą (naudojama baigiant programos darbą).
    """
    global _disco_running
    _disco_running = False
    if _disco_thread:
        _disco_thread.join(timeout=1.0)