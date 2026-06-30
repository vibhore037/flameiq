"""
config.py
==========
Central configuration for the DHT Fractionator Flare Prediction prototype.
Edit this file whenever your historian export changes column names,
file location, or you want to tune model thresholds.

Nothing else in the project should contain hardcoded tag names or
file paths -- everything reads from here.
"""

import os

# ----------------------------------------------------------------------
# 1. FILE LOCATIONS
# ----------------------------------------------------------------------
# Path to the Excel file exported from your historian (PI / Honeywell PHD).
# Change this to wherever the file lives on your machine.
HISTORIAN_EXCEL_PATH = os.environ.get(
    "DHT_HISTORIAN_FILE",
    r"C:\Users\31980250\Desktop\51F6D950.xlsm"   # live PHD-linked workbook (refreshed every 10 min on-network)
)

# Row number (0-indexed) where the actual column headers start.
# In your file: row 0 is blank, row 1-2 are tag descriptions, row 3 is the
# real header row ("700FC1302N_DSL.AI.OUT.VALUE - Average" etc.)
HEADER_ROW = 3

# Folder where the trained model and outputs are stored
PROJECT_DIR   = os.path.dirname(os.path.abspath(__file__))
MODEL_DIR     = os.path.join(PROJECT_DIR, "models")
OUTPUT_DIR    = os.path.join(PROJECT_DIR, "outputs")
MODEL_PATH    = os.path.join(MODEL_DIR, "model_a.pkl")
FEAT_COLS_PATH= os.path.join(MODEL_DIR, "feat_cols.txt")

# ----------------------------------------------------------------------
# 2. TAG MAPPING  (historian column name  ->  friendly internal name)
# ----------------------------------------------------------------------
# This is the SINGLE place that maps your actual PI/historian tag names
# to the short names used everywhere else in the code.
# If your historian export ever renames a column, fix it HERE only.

TAG_MAP = {
    "Timestamp":                                   "ts",
    "Unnamed: 30":                                  "flare_flag",          # 1 = flaring, 0 = normal

    # ---- Upstream tier ----
    "700FC1302N_DSL.AI.OUT.VALUE - Average":        "vgo_feed",            # VGO feed rate
    "700FC4504N.AI.OUT.VALUE - Average":            "vgo_circ",            # VGO circulation
    "700FC1201N.AI.OUT.VALUE - Average":            "dsl_feed",            # Diesel feed rate
    "700FC3605N.ai.out.value - Average":            "dsl_circ",            # Diesel circulation
    "700TC3406.pv - Average":                       "frac_inlet_temp",     # Fractionator inlet temp
    "700FC3305N.ai.out.value - Average":            "lp_steam",            # LP steam to fractionator
    "700TC3307nk.ai.out.value - Average":           "stripper_ovhd_temp",  # Stripper overhead temp
    "700Ti3706n.pv - Average":                      "vgo_dsl_stripper_ovhd",

    # ---- Column tier ----
    "700Ti3306.pv - Average":                       "frac_btm_temp",       # Fractionator bottom temp
    "700PDI3305.pv - Average":                      "pdi_15_26",           # PDI 15th-26th tray
    "700PDI3303.pv - Average":                      "pdi_16_top",          # PDI 16th-top
    "700ti3303.pv - Average":                       "pa_inlet_temp",       # Pump-around inlet temp
    "700ti3814.pv - Average":                       "pa_outlet_temp",      # Pump-around outlet temp
    "700FC3802_dsl.ai.out.value - Average":         "pa_flow",             # Pump-around flow
    "700fc3501.pv - Average":                       "naphtha_flow",        # Naphtha draw flow
    "700fc3602.pv - Average":                       "reflux_flow",         # Reflux flow
    "700fc3505n.pv - Average":                      "water_flow",

    # ---- Direct precursor / near-flare tier ----
    "700Tc3302.pv - Average":                       "ovhd_afc_temp",
    "700Tc3501.pv - Average":                       "condenser_outlet_temp",
    "700pc3501.pv - Average":                       "oh_drum_pressure",    # EXCLUDED from model features (absolute)
    "700pc3501AR.op - Average":                     "normal_pc_op",        # EXCLUDED (near-outcome)
    "700pc3501.op - Average":                       "flare_cv_op",         # EXCLUDED (outcome / leakage)

    # ---- Flare outcome measurements (used for episode detection & cost ONLY,
    #      never fed into the prediction model) ----
    "700fi6802.pv - Average":                       "flare_flow_vol",
    "700pi6802.pv - Average":                       "flare_header_press",
    "700mwi6802.pv - Average":                       "flare_mw",
    "Nm3/hr":                                        "flare_nm3hr",
    "kg/hr":                                         "flare_kghr",
    "Unnamed: 29":                                   "loss_rs_hr",          # Rs/hr cost, if present in file
    "Loss in Rs/hr":                                 "loss_rs_hr",          # same cost col in the "more data" workbook
}

# ----------------------------------------------------------------------
# 3. FEATURE ENGINEERING SETTINGS
# ----------------------------------------------------------------------
# Raw signals used as the base for rolling-window feature engineering.
# Flare CV OP, OH drum pressure (absolute), and all flare_* columns are
# DELIBERATELY excluded here -- they are outcome variables, not predictors.
BASE_SIGNALS = [
    "vgo_feed", "dsl_feed", "frac_inlet_temp", "frac_btm_temp",
    "lp_steam", "pdi_15_26", "pdi_16_top",
    "pa_inlet_temp", "pa_outlet_temp", "pa_flow",
    "stripper_ovhd_temp", "condenser_outlet_temp",
    "naphtha_flow", "reflux_flow",
]

ROC_WINDOWS  = [15, 30]     # minutes, for rate-of-change features
STD_WINDOW   = 30           # minutes, for rolling std feature
HISTORY_MIN  = 90           # minutes of history the feature engine needs
HORIZON_MIN  = 45           # minutes ahead the model is trained to predict

# ----------------------------------------------------------------------
# 4. ALERT THRESHOLDS
# ----------------------------------------------------------------------
THRESH_WATCH    = 0.40
THRESH_ADVISORY = 0.60
THRESH_WARNING  = 0.75

# ----------------------------------------------------------------------
# 5. COST CALCULATION (Layer 1 — real-time flare accounting)
# ----------------------------------------------------------------------
# Edit this with your actual fuel gas valuation. This is a placeholder.
FLARE_GAS_PRICE_RS_PER_KG = 45.0   # Rs per kg of flared gas (EDIT THIS)

# The workbook itself values flare loss as Rs/hr = kg/hr * 18 (column "Loss in Rs/hr").
# operations_service uses THIS basis so the dashboard matches the spreadsheet.
FLARE_LOSS_RS_PER_KG = 18.0        # Rs per kg flared (workbook basis; EDIT to match accounting)

# ----------------------------------------------------------------------
# 6. EMISSION / ENERGY / SAVINGS FACTORS  (EDIT to plant-specific values)
# ----------------------------------------------------------------------
# CO2 from complete flare combustion of hydrocarbon gas: carbon mass fraction
# ~0.85 * (44/12) ≈ 3.1 kg CO2 per kg flared. Adjust for your gas composition.
FLARE_CO2_KG_PER_KG   = 3.1        # kg CO2 per kg flared hydrocarbon
# Net heating value of the flared gas (energy wasted when flared).
FLARE_NHV_MJ_PER_KG   = 46.0       # MJ per kg flared (≈12.8 kWh/kg)
# Savings scenario: of the flare volume the early-warning model flags in time,
# the fraction an operator can realistically avoid by acting on the alert.
# This is a SCENARIO assumption, clearly labelled as such in the dashboard.
MITIGATION_FRACTION   = 0.50       # 0..1 avoidable share of detected flaring
EARLYWARN_DETECTION_RATE = 0.71    # measured held-out detection rate (see anomaly back-test)
