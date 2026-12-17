from collections import deque
from datetime import datetime
import time
import pandas as pd
import requests
import streamlit as st

st.set_page_config(page_title="IoT Tank Monitoring Dashboard", layout="wide")

CUS_STATUS_URL = "http://localhost:8080/api/status"
CUS_COMMAND_URL = "http://localhost:8080/api/command"

# Coda FIFO di massimo 30 misurazioni: le più vecchie vengono scartate automaticamente
if "water_history" not in st.session_state:
    st.session_state.water_history = deque(maxlen=30)

if "last_feedback" not in st.session_state:
    st.session_state.last_feedback = None


def get_status_from_cus():
    try:
        response = requests.get(CUS_STATUS_URL, timeout=1)
        if response.status_code == 200:
            return response.json()
    except requests.RequestException:
        pass
    return None


def send_command(command: str):
    try:
        response = requests.post(
            CUS_COMMAND_URL,
            data=command,
            timeout=2,
        )
        if response.ok:
            st.session_state.last_feedback = ("success", f"Comando inviato al CUS: {command}")
        else:
            st.session_state.last_feedback = (
                "error",
                f"Errore nell'invio del comando: HTTP {response.status_code}",
            )
    except requests.RequestException:
        st.session_state.last_feedback = (
            "error",
            "NOT AVAILABLE: impossibile comunicare con il CUS.",
        )


st.title("💧 IoT Tank Monitoring Dashboard")

if st.session_state.last_feedback:
    kind, msg = st.session_state.last_feedback
    if kind == "success":
        st.success(msg)
    else:
        st.error(msg)

current_data = get_status_from_cus()
cus_available = current_data is not None

if cus_available:
    current_mode = str(current_data.get("workMode", "AUTOMATIC")).upper()
    current_valve_target = int(current_data.get("valveOpenPercentage", 0))
    current_valve_pos = int(current_data.get("valveCurrentPercentage", 0))
    current_level = float(current_data.get("waterLevel", 0.0))
    problem_state = str(current_data.get("problemsState", "NOT_AVAILABLE"))

    send_confirm_html = bool(current_data.get("sendConfirmHtml", False))
    need_state_confirm = bool(current_data.get("needStateConfirm", False))
    need_valve_confirm = bool(current_data.get("needValveConfirm", False))
    work_mode_wcs = str(current_data.get("workModeWCS", current_mode)).upper()
    valve_wcs = int(current_data.get("valveOpenPercentageWCS", current_valve_target))
    dbs_inactive = bool(current_data.get("dbsInactive", False))

    # Inserisce la nuova misurazione nella coda delle ultime 30 letture
    now_str = datetime.now().strftime("%H:%M:%S.%f")[:-4]
    st.session_state.water_history.append({
        "timestamp": now_str,
        "waterLevel": current_level,
    })
else:
    current_mode = "AUTOMATIC"
    current_valve_target = 0
    current_valve_pos = 0
    current_level = 0.0
    problem_state = "NOT_AVAILABLE"
    send_confirm_html = False
    need_state_confirm = False
    need_valve_confirm = False
    work_mode_wcs = current_mode
    valve_wcs = 0
    dbs_inactive = False

# --- GRAFICO TEMPORALE IN ALTO AL CENTRO (coda ultime 30 misurazioni) ---
left_sp, center_col, right_sp = st.columns([1, 2, 1])
with center_col:
    st.subheader("📈 Livello Acqua (ultime 30 misurazioni)")
    if len(st.session_state.water_history) > 0:
        df_water = pd.DataFrame(list(st.session_state.water_history)).set_index("timestamp")
        st.line_chart(df_water["waterLevel"], height=250, use_container_width=True)
    else:
        st.info("In attesa di misurazioni dal CUS...")

st.divider()

# Stato connessione
if cus_available:
    st.success("CUS connesso.")
    if dbs_inactive:
        st.warning("DBS era inattivo: le richieste del WCS possono essere gestite automaticamente.")
else:
    st.error(
        "⚠️ NOT AVAILABLE — Impossibile comunicare con il CUS. "
        "I dati visualizzati non sono aggiornati."
    )

# --- HANDSHAKE WCS -> DBS ---
if cus_available and send_confirm_html and (need_state_confirm or need_valve_confirm):
    hs_type = (
        "ALL (Modalità + Valvola)"
        if (need_state_confirm and need_valve_confirm)
        else ("STATE (Modalità)" if need_state_confirm else "VALVE (Valvola)")
    )
    st.warning(f"🔔 Richiesta di Handshake dal WCS — Tipo: **{hs_type}**")

    if need_state_confirm:
        st.write(f"**Cambio modalità richiesto dal WCS:** `{current_mode}` → `{work_mode_wcs}`")
        c1, c2 = st.columns(2)
        with c1:
            if st.button("✅ Accetta Cambio Modalità", key="hs_acc_mode", use_container_width=True):
                send_command("hsMode=ACCEPT")
                st.rerun()
        with c2:
            if st.button("❌ Rifiuta Cambio Modalità", key="hs_rej_mode", use_container_width=True):
                send_command("hsMode=REJECT")
                st.rerun()

    if need_valve_confirm:
        st.write(f"**Apertura valvola richiesta dal WCS:** `{current_valve_target}%` → `{valve_wcs}%`")
        c1, c2 = st.columns(2)
        with c1:
            if st.button("✅ Accetta Apertura Valvola", key="hs_acc_valve", use_container_width=True):
                send_command("hsValve=ACCEPT")
                st.rerun()
        with c2:
            if st.button("❌ Rifiuta Apertura Valvola", key="hs_rej_valve", use_container_width=True):
                send_command("hsValve=REJECT")
                st.rerun()

    if need_state_confirm and need_valve_confirm:
        c_all1, c_all2 = st.columns(2)
        with c_all1:
            if st.button("✅ Accetta Tutto (ALL)", key="hs_acc_all", use_container_width=True):
                send_command("hsMode=ACCEPT&hsValve=ACCEPT")
                st.rerun()
        with c_all2:
            if st.button("❌ Rifiuta Tutto (ALL)", key="hs_rej_all", use_container_width=True):
                send_command("hsMode=REJECT&hsValve=REJECT")
                st.rerun()

    st.divider()

# --- PANNELLO DI CONTROLLO ---
st.subheader("Pannello di Controllo")

col1, col2 = st.columns(2)
with col1:
    if st.button("Passa a Manuale", use_container_width=True, disabled=not cus_available):
        send_command("workMode=MANUAL")
        st.rerun()

with col2:
    if st.button("Passa ad Automatico", use_container_width=True, disabled=not cus_available):
        send_command("workMode=AUTOMATIC")
        st.rerun()

slider_key = f"valve_slider_{current_mode}_{current_valve_target}"
valve_val = st.slider(
    "Apertura Valvola Obiettivo (%)",
    min_value=0,
    max_value=100,
    value=max(0, min(100, current_valve_target)),
    disabled=(current_mode != "MANUAL" or not cus_available),
    key=slider_key,
)

if st.button(
    "Invia Apertura Valvola",
    disabled=(current_mode != "MANUAL" or not cus_available),
    use_container_width=True,
):
    send_command(f"valve={valve_val}")
    st.rerun()

st.divider()

# --- STATO DEL SISTEMA ---
st.subheader("Stato del Sistema")

m1, m2, m3 = st.columns(3)
with m1:
    st.metric(
        "Livello Acqua",
        f"{current_level:.2f} L" if cus_available else "NOT AVAILABLE",
    )
with m2:
    st.metric(
        "Apertura Obiettivo",
        f"{current_valve_target} %" if cus_available else "NOT AVAILABLE",
    )
with m3:
    st.metric(
        "Posizione Corrente Valvola",
        f"{current_valve_pos} %" if cus_available else "NOT AVAILABLE",
    )

s1, s2 = st.columns(2)
with s1:
    st.info(f"Modalità Attuale (workMode): {current_mode}")
    if not cus_available:
        st.warning("La modalità mostrata è un valore predefinito, non lo stato reale del CUS.")

with s2:
    if problem_state.upper() == "OK":
        st.success(f"Stato Sistema (problemsState): {problem_state}")
    else:
        st.error(f"Stato Sistema (problemsState): {problem_state}")

time.sleep(1)
st.rerun()