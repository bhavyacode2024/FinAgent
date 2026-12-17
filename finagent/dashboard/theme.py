"""Visual theme for the FinAgent Streamlit dashboard (Glassy Dashboard V2 light glassmorphism).

Pure-Python helpers (CSS string, HTML snippet builders, Plotly styling) so the
look-and-feel is isolated from financial logic and can be unit tested offline.
"""

from html import escape
from typing import Any, Literal

Tone = Literal["pos", "neg", "neutral"]

# Emerald, matte obsidian charcoal, deep teal, warm amber, royal indigo, mint
COLORWAY = ["#059669", "#18181b", "#0d9488", "#d97706", "#4f46e5", "#10b981"]
THEME_VERSION = "glass_v2_gui_v5"

THEME_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');

:root {
    --fa-canvas-top: #f7f4ef;
    --fa-canvas-mid: #ece6dc;
    --fa-canvas-bot: #dfd7ca;
    --fa-glass-hi: rgba(255, 255, 255, 0.86);
    --fa-glass-lo: rgba(255, 255, 255, 0.66);
    --fa-glass-nested: rgba(255, 255, 255, 0.88);
    --fa-border-bright: rgba(255, 255, 255, 0.94);
    --fa-border-subtle: rgba(24, 24, 27, 0.07);
    --fa-ink-primary: #18181b;
    --fa-ink-secondary: #3f3f46;
    --fa-ink-muted: #64748b;
    --fa-emerald-deep: #047857;
    --fa-emerald: #059669;
    --fa-teal: #0d9488;
    --fa-mint: #10b981;
    --fa-amber: #d97706;
    --fa-crimson: #dc2626;
}

/* ------------------------------------------------------------------ */
/* Safe GPU Motion Keyframes (never hide elements at opacity: 0)      */
/* ------------------------------------------------------------------ */
@keyframes faRiseIn {
    0% {
        opacity: 0.96;
        transform: translateY(10px);
    }
    100% {
        opacity: 1;
        transform: translateY(0px);
    }
}
@keyframes faBarFill {
    0% { transform: scaleX(0.25); transform-origin: left center; }
    100% { transform: scaleX(1); transform-origin: left center; }
}
@keyframes faProgressGleam {
    0% { background-position: 0% 50%; }
    50% { background-position: 100% 50%; }
    100% { background-position: 0% 50%; }
}

html, body, .stApp {
    font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
    color: var(--fa-ink-primary);
}
[data-testid="stIconMaterial"], .material-icons, .material-symbols-rounded {
    font-family: 'Material Symbols Rounded', 'Material Icons' !important;
}
.stApp {
    background:
        radial-gradient(920px 540px at 6% 0%, rgba(16, 185, 129, 0.16), transparent 60%),
        radial-gradient(880px 540px at 95% 4%, rgba(196, 154, 108, 0.24), transparent 58%),
        radial-gradient(960px 620px at 50% 98%, rgba(13, 148, 136, 0.12), transparent 64%),
        linear-gradient(145deg, var(--fa-canvas-top) 0%, var(--fa-canvas-mid) 52%, var(--fa-canvas-bot) 100%);
}
#MainMenu, footer { visibility: hidden; }
header[data-testid="stHeader"] { background: transparent; }
.block-container {
    padding-top: 1.35rem;
    padding-bottom: 3rem;
    max-width: 1480px;
}

/* Frosted Crystal Glass Surface Utility + Diagonal Specular Sheen */
.fa-glass, .fa-hero, .fa-balance-card, .fa-kpi, .fa-limit-card, .fa-exec-brief {
    position: relative;
    overflow: hidden;
    backdrop-filter: blur(20px) saturate(175%);
    -webkit-backdrop-filter: blur(20px) saturate(175%);
}
.fa-balance-card::after, .fa-kpi::after, .fa-hero::after {
    content: "";
    position: absolute;
    top: -120%;
    left: -55%;
    width: 48%;
    height: 320%;
    background: linear-gradient(
        105deg,
        transparent 0%,
        rgba(255, 255, 255, 0.08) 35%,
        rgba(255, 255, 255, 0.55) 50%,
        rgba(255, 255, 255, 0.08) 65%,
        transparent 100%
    );
    transform: rotate(22deg) translateX(-140%);
    transition: transform 0.70s cubic-bezier(0.22, 1, 0.36, 1);
    pointer-events: none;
}
.fa-balance-card:hover::after, .fa-kpi:hover::after, .fa-hero:hover::after {
    transform: rotate(22deg) translateX(460%);
}

.fa-glass {
    background: linear-gradient(145deg, var(--fa-glass-hi), var(--fa-glass-lo));
    border: 1px solid var(--fa-border-bright);
    border-radius: 22px;
    box-shadow:
        0 16px 38px rgba(24, 24, 27, 0.07),
        inset 0 1.5px 0 rgba(255, 255, 255, 0.96),
        inset 0 -1px 0 rgba(24, 24, 27, 0.04);
}

/* Hero Banner (Glassy Top Greeting Shell) */
.fa-hero {
    padding: 1.35rem 1.75rem;
    margin-bottom: 1.05rem;
    border-radius: 24px;
    background: linear-gradient(135deg, rgba(255, 255, 255, 0.88), rgba(255, 255, 255, 0.68));
    border: 1px solid var(--fa-border-bright);
    box-shadow:
        0 18px 42px rgba(24, 24, 27, 0.07),
        inset 0 1.5px 0 rgba(255, 255, 255, 0.98),
        inset 0 -1px 0 rgba(24, 24, 27, 0.04);
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 1rem;
    animation: faRiseIn 0.38s cubic-bezier(0.22, 1, 0.36, 1) both;
}
.fa-hero-left { min-width: 260px; flex: 1 1 auto; }
.fa-hero h1 {
    margin: 0;
    font-size: 1.85rem;
    font-weight: 800;
    letter-spacing: -0.025em;
    color: var(--fa-ink-primary);
}
.fa-hero p {
    margin: 0.3rem 0 0 0;
    color: var(--fa-ink-secondary);
    font-size: 0.90rem;
    font-weight: 500;
}
.fa-hero-badges {
    display: flex;
    flex-wrap: wrap;
    gap: 0.45rem;
    align-items: center;
}
.fa-badge {
    display: inline-flex;
    align-items: center;
    padding: 0.30rem 0.78rem;
    border-radius: 999px;
    font-size: 0.71rem;
    font-weight: 700;
    letter-spacing: 0.04em;
    color: var(--fa-ink-primary);
    background: rgba(255, 255, 255, 0.85);
    border: 1px solid rgba(24, 24, 27, 0.08);
    box-shadow: 0 3px 10px rgba(24, 24, 27, 0.05);
    backdrop-filter: blur(12px);
    transition: transform .22s cubic-bezier(.22, 1, .36, 1), background .22s ease;
}
.fa-badge:hover {
    transform: translateY(-2px);
    background: #ffffff;
}
.fa-badge.live {
    color: #065f46;
    background: rgba(16, 185, 129, 0.16);
    border-color: rgba(5, 150, 105, 0.34);
}

/* Bento Balance Card (Left Hero Tile) */
.fa-balance-card {
    padding: 1.35rem 1.45rem;
    border-radius: 24px;
    min-height: 252px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    background: linear-gradient(150deg, var(--fa-glass-hi), var(--fa-glass-lo));
    border: 1px solid var(--fa-border-bright);
    box-shadow:
        0 18px 42px rgba(24, 24, 27, 0.08),
        inset 0 1.5px 0 rgba(255, 255, 255, 0.98),
        inset 0 -1px 0 rgba(24, 24, 27, 0.04);
    transition: transform .28s cubic-bezier(.22, 1, .36, 1), box-shadow .28s ease, border-color .28s ease;
    animation: faRiseIn 0.62s cubic-bezier(0.22, 1, 0.36, 1) 0.06s both;
}
.fa-balance-card:hover {
    transform: translateY(-6px) scale(1.008);
    box-shadow: 0 26px 52px rgba(24, 24, 27, 0.12);
    border-color: #ffffff;
}
.fa-balance-top {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 0.5rem;
}
.fa-balance-title {
    font-size: 0.80rem;
    font-weight: 700;
    color: var(--fa-ink-muted);
    text-transform: uppercase;
    letter-spacing: 0.06em;
}
.fa-currency-pill {
    padding: 0.22rem 0.68rem;
    border-radius: 999px;
    font-size: 0.72rem;
    font-weight: 700;
    color: #ffffff;
    background: #18181b;
    border: 1px solid rgba(24, 24, 27, 0.9);
    box-shadow: 0 3px 10px rgba(24, 24, 27, 0.14);
}
.fa-balance-val {
    font-size: 2.08rem;
    font-weight: 800;
    color: var(--fa-ink-primary);
    letter-spacing: -0.03em;
    line-height: 1.15;
    margin: 0.15rem 0 0.55rem 0;
}
.fa-mini-grid {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 0.6rem;
    margin-top: 1rem;
}
.fa-mini-tile {
    padding: 0.68rem 0.75rem;
    border-radius: 15px;
    background: var(--fa-glass-nested);
    border: 1px solid var(--fa-border-subtle);
    box-shadow: 0 4px 12px rgba(24, 24, 27, 0.04);
    backdrop-filter: blur(14px);
    transition: transform .22s cubic-bezier(.22, 1, .36, 1), background .22s ease, border-color .22s ease;
}
.fa-mini-tile:hover {
    transform: translateY(-3px);
    background: #ffffff;
    border-color: rgba(5, 150, 105, 0.28);
}
.fa-mini-tile .mlbl {
    font-size: 0.68rem;
    font-weight: 700;
    color: var(--fa-ink-muted);
    text-transform: uppercase;
    letter-spacing: 0.04em;
}
.fa-mini-tile .mval {
    font-size: 0.90rem;
    font-weight: 700;
    color: var(--fa-ink-primary);
    margin-top: 0.18rem;
    overflow-wrap: anywhere;
}

/* KPI Glass Cards (+ Signature Emerald Featured Card) */
.fa-kpi {
    padding: 1.05rem 1.18rem;
    border-radius: 22px;
    min-height: 120px;
    margin-bottom: 0.72rem;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    background: linear-gradient(155deg, var(--fa-glass-hi), var(--fa-glass-lo));
    border: 1px solid var(--fa-border-bright);
    box-shadow:
        0 14px 36px rgba(24, 24, 27, 0.06),
        inset 0 1.5px 0 rgba(255, 255, 255, 0.98),
        inset 0 -1px 0 rgba(24, 24, 27, 0.04);
    transition: transform .28s cubic-bezier(.22, 1, .36, 1), box-shadow .28s ease, border-color .28s ease;
    animation: faRiseIn 0.64s cubic-bezier(0.22, 1, 0.36, 1) 0.12s both;
}
.fa-kpi:hover {
    transform: translateY(-6px) scale(1.012);
    box-shadow: 0 24px 48px rgba(24, 24, 27, 0.11);
    border-color: rgba(5, 150, 105, 0.45);
}
.fa-kpi.featured {
    background:
        radial-gradient(120% 120% at 12% 8%, rgba(52, 211, 153, 0.32) 0%, transparent 55%),
        linear-gradient(140deg, #0d9488 0%, #059669 55%, #047857 100%);
    border: 1px solid rgba(255, 255, 255, 0.48);
    box-shadow:
        0 18px 40px rgba(5, 150, 105, 0.28),
        inset 0 1.5px 0 rgba(255, 255, 255, 0.42);
}
.fa-kpi.featured:hover {
    border-color: rgba(255, 255, 255, 0.78);
    box-shadow: 0 26px 52px rgba(5, 150, 105, 0.38);
}
.fa-kpi .lbl {
    color: var(--fa-ink-muted);
    font-size: 0.72rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.07em;
}
.fa-kpi.featured .lbl { color: rgba(255, 255, 255, 0.90); }
.fa-kpi .val {
    color: var(--fa-ink-primary);
    font-size: 1.48rem;
    font-weight: 800;
    margin: 0.30rem 0 0.42rem 0;
    letter-spacing: -0.02em;
    overflow-wrap: anywhere;
}
.fa-kpi.featured .val { color: #ffffff; }
.fa-kpi .dlt {
    display: inline-block;
    align-self: flex-start;
    width: fit-content;
    padding: 0.16rem 0.58rem;
    border-radius: 999px;
    font-size: 0.74rem;
    font-weight: 700;
}
.fa-kpi .dlt.pos { color: #047857; background: rgba(16, 185, 129, 0.16); }
.fa-kpi .dlt.neg { color: #b91c1c; background: rgba(239, 68, 68, 0.15); }
.fa-kpi .dlt.neutral { color: #3f3f46; background: rgba(24, 24, 27, 0.08); }
.fa-kpi.featured .dlt {
    color: #ffffff !important;
    background: rgba(255, 255, 255, 0.24) !important;
}

/* Risk Capacity Progress Card */
.fa-limit-card {
    padding: 1.05rem 1.25rem;
    border-radius: 22px;
    background: linear-gradient(135deg, var(--fa-glass-hi), var(--fa-glass-lo));
    border: 1px solid var(--fa-border-bright);
    box-shadow: 0 12px 32px rgba(24, 24, 27, 0.06), inset 0 1.5px 0 rgba(255, 255, 255, 0.96);
    margin-bottom: 1rem;
    animation: faRiseIn 0.68s cubic-bezier(0.22, 1, 0.36, 1) 0.16s both;
    transition: transform .25s cubic-bezier(.22, 1, .36, 1), box-shadow .25s ease;
}
.fa-limit-card:hover {
    transform: translateY(-3px);
    box-shadow: 0 18px 40px rgba(24, 24, 27, 0.09);
}
.fa-limit-row { margin-top: 0.55rem; }
.fa-limit-meta {
    display: flex;
    justify-content: space-between;
    font-size: 0.80rem;
    font-weight: 600;
    color: var(--fa-ink-secondary);
    margin-bottom: 0.30rem;
}
.fa-progress-track {
    width: 100%;
    height: 10px;
    border-radius: 999px;
    background: rgba(24, 24, 27, 0.09);
    overflow: hidden;
    box-shadow: inset 0 1px 2px rgba(24, 24, 27, 0.08);
}
.fa-progress-fill {
    height: 100%;
    border-radius: 999px;
    background: linear-gradient(90deg, #0f766e, #10b981, #059669);
    background-size: 200% 100%;
    animation:
        faBarFill 0.85s cubic-bezier(0.22, 1, 0.36, 1) both,
        faProgressGleam 4s ease infinite;
}
.fa-progress-fill.warn {
    background: linear-gradient(90deg, #d97706, #f59e0b, #d97706);
    background-size: 200% 100%;
}
.fa-progress-fill.danger {
    background: linear-gradient(90deg, #dc2626, #ef4444, #dc2626);
    background-size: 200% 100%;
}

/* Executive Brief Bento Strip */
.fa-exec-brief {
    background: linear-gradient(135deg, var(--fa-glass-hi), var(--fa-glass-lo));
    border: 1px solid var(--fa-border-bright);
    border-radius: 22px;
    padding: 1.15rem 1.35rem;
    margin-bottom: 1.1rem;
    box-shadow: 0 14px 36px rgba(24, 24, 27, 0.07), inset 0 1.5px 0 rgba(255, 255, 255, 0.96);
    animation: faRiseIn 0.72s cubic-bezier(0.22, 1, 0.36, 1) 0.20s both;
}
.fa-exec-cols {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
    gap: 0.85rem;
    margin-top: 0.65rem;
}
.fa-exec-tile {
    background: var(--fa-glass-nested);
    padding: 0.9rem 1rem;
    border-radius: 16px;
    border: 1px solid var(--fa-border-subtle);
    box-shadow: 0 4px 14px rgba(24, 24, 27, 0.04);
    backdrop-filter: blur(14px);
    transition: transform .24s cubic-bezier(.22, 1, .36, 1), background .24s ease, box-shadow .24s ease;
}
.fa-exec-tile:hover {
    transform: translateY(-4px);
    background: #ffffff;
    box-shadow: 0 12px 26px rgba(24, 24, 27, 0.07);
}

/* Floating Pill Navigation Tabs */
.stTabs [data-baseweb="tab-list"] {
    gap: 6px;
    padding: 6px;
    border-radius: 999px;
    width: fit-content;
    max-width: 100%;
    background: rgba(255, 255, 255, 0.82);
    border: 1px solid var(--fa-border-bright);
    box-shadow: 0 12px 30px rgba(24, 24, 27, 0.07), inset 0 1px 0 rgba(255, 255, 255, 0.96);
    backdrop-filter: blur(24px) saturate(170%);
    -webkit-backdrop-filter: blur(24px) saturate(170%);
    flex-wrap: wrap;
}
.stTabs [data-baseweb="tab"] {
    height: 38px;
    padding: 0 16px;
    border-radius: 999px;
    color: var(--fa-ink-secondary);
    font-weight: 600;
    font-size: 0.84rem;
    background: transparent;
    transition: transform .22s cubic-bezier(.22, 1, .36, 1), background .22s ease, color .22s ease;
}
.stTabs [data-baseweb="tab"]:hover {
    color: var(--fa-ink-primary);
    background: rgba(24, 24, 27, 0.05);
    transform: translateY(-1px);
}
.stTabs [aria-selected="true"] {
    color: #ffffff !important;
    background: linear-gradient(135deg, #18181b 0%, #27272a 100%) !important;
    box-shadow: 0 6px 18px rgba(24, 24, 27, 0.22);
}
.stTabs [data-baseweb="tab-highlight"], .stTabs [data-baseweb="tab-border"] { display: none; }
.stTabs [data-baseweb="tab-panel"] { padding-top: 0.95rem; }

/* Frosted Pearl Sidebar */
section[data-testid="stSidebar"] {
    background: linear-gradient(180deg, rgba(255, 255, 255, 0.86), rgba(247, 244, 238, 0.88));
    border-right: 1px solid var(--fa-border-bright);
    backdrop-filter: blur(26px) saturate(170%);
    -webkit-backdrop-filter: blur(26px) saturate(170%);
}
section[data-testid="stSidebar"] h2, section[data-testid="stSidebar"] h3 { color: var(--fa-ink-primary); }
div[role="radiogroup"] label p,
[data-testid="stCheckbox"] label p,
[data-testid="stCaptionContainer"] p {
    color: var(--fa-ink-secondary) !important;
    font-weight: 500 !important;
}

/* Native Streamlit Metric Cards, Inputs & Interactive Buttons */
[data-testid="stMetric"] {
    background: linear-gradient(145deg, var(--fa-glass-hi), var(--fa-glass-lo));
    border: 1px solid var(--fa-border-bright);
    border-radius: 18px;
    padding: 0.85rem 1.05rem;
    box-shadow: 0 10px 26px rgba(24, 24, 27, 0.05), inset 0 1px 0 rgba(255, 255, 255, 0.94);
    backdrop-filter: blur(16px);
}
[data-testid="stMetricLabel"] p, [data-testid="stMetricLabel"] label {
    color: var(--fa-ink-muted) !important;
    font-weight: 700 !important;
    font-size: 0.74rem !important;
    text-transform: uppercase;
    letter-spacing: 0.04em;
}
[data-testid="stMetricValue"] {
    color: var(--fa-ink-primary) !important;
    font-weight: 800 !important;
    letter-spacing: -0.02em;
}
[data-testid="stWidgetLabel"] p, [data-testid="stWidgetLabel"] label {
    color: var(--fa-ink-primary) !important;
    font-weight: 600 !important;
    font-size: 0.84rem !important;
}
div[data-baseweb="input"], div[data-baseweb="base-input"], div[data-baseweb="select"] > div {
    background: rgba(255, 255, 255, 0.92) !important;
    border: 1px solid rgba(24, 24, 27, 0.14) !important;
    border-radius: 12px !important;
    color: var(--fa-ink-primary) !important;
    box-shadow: 0 2px 8px rgba(24, 24, 27, 0.04);
    transition: border-color 0.18s ease, box-shadow 0.18s ease;
}
div[data-baseweb="input"]:focus-within,
div[data-baseweb="base-input"]:focus-within,
div[data-baseweb="select"] > div:focus-within {
    border-color: var(--fa-emerald) !important;
    box-shadow: 0 0 0 3px rgba(5, 150, 105, 0.16) !important;
}
div[data-baseweb="input"] input, div[data-baseweb="base-input"] input {
    color: var(--fa-ink-primary) !important;
    font-weight: 600 !important;
}
.stButton > button {
    border-radius: 999px !important;
    border: 1px solid rgba(24, 24, 27, 0.12) !important;
    background: rgba(255, 255, 255, 0.88) !important;
    color: var(--fa-ink-primary) !important;
    font-weight: 600 !important;
    backdrop-filter: blur(14px);
    box-shadow: 0 6px 18px rgba(24, 24, 27, 0.06);
    transition: transform .22s cubic-bezier(.22, 1, .36, 1), box-shadow .22s ease, background .22s ease !important;
}
.stButton > button:hover {
    transform: translateY(-2px);
    background: #18181b !important;
    color: #ffffff !important;
    border-color: #18181b !important;
    box-shadow: 0 10px 24px rgba(24, 24, 27, 0.18) !important;
}

/* Charts, Tables, Alerts, Expanders */
h2, h3 { letter-spacing: -0.02em; color: var(--fa-ink-primary); }
[data-testid="stDataFrame"], [data-testid="stTable"], .stPlotlyChart {
    border-radius: 22px;
    overflow: hidden;
    border: 1px solid var(--fa-border-bright);
    background: linear-gradient(145deg, rgba(255, 255, 255, 0.84), rgba(255, 255, 255, 0.66));
    box-shadow: 0 12px 32px rgba(24, 24, 27, 0.06), inset 0 1px 0 rgba(255, 255, 255, 0.95);
    backdrop-filter: blur(24px) saturate(170%);
    -webkit-backdrop-filter: blur(24px) saturate(170%);
    animation: faRiseIn 0.65s cubic-bezier(0.22, 1, 0.36, 1) both;
    transition: transform .25s cubic-bezier(.22, 1, .36, 1), box-shadow .25s ease;
}
.stPlotlyChart:hover {
    transform: translateY(-3px);
    box-shadow: 0 18px 40px rgba(24, 24, 27, 0.09);
}
.stAlert {
    border-radius: 18px;
    border: 1px solid var(--fa-border-bright);
    backdrop-filter: blur(18px);
}
[data-testid="stExpander"] {
    border-radius: 20px !important;
    border: 1px solid var(--fa-border-bright) !important;
    background: rgba(255, 255, 255, 0.78) !important;
    backdrop-filter: blur(22px) saturate(160%);
    -webkit-backdrop-filter: blur(22px) saturate(160%);
}
[data-testid="stCodeBlock"], pre {
    border-radius: 14px !important;
    border: 1px solid var(--fa-border-subtle) !important;
    background: rgba(255, 255, 255, 0.84) !important;
}
code { border-radius: 6px; }

/* Respect OS Reduced Motion Preference */
@media (prefers-reduced-motion: reduce) {
    *, *::before, *::after {
        animation-duration: 0.01ms !important;
        animation-iteration-count: 1 !important;
        transition-duration: 0.01ms !important;
    }
}

/* Yahoo Finance-style Moving Ticker Taskbar (Crystal Glass V2) */
.fa-ticker-wrap {
    display: flex;
    align-items: center;
    width: 100%;
    margin-bottom: 1.05rem;
    background: rgba(255, 255, 255, 0.82);
    border: 1px solid var(--fa-border-bright);
    border-radius: 999px;
    box-shadow: 0 12px 30px rgba(24, 24, 27, 0.07), inset 0 1px 0 rgba(255, 255, 255, 0.96);
    backdrop-filter: blur(24px) saturate(175%);
    -webkit-backdrop-filter: blur(24px) saturate(175%);
    overflow: hidden;
    position: relative;
    height: 42px;
    animation: faRiseIn 0.58s cubic-bezier(0.22, 1, 0.36, 1) 0.04s both;
}
.fa-ticker-badge {
    flex-shrink: 0;
    z-index: 5;
    background: linear-gradient(135deg, #0f766e, #059669);
    color: #ffffff;
    font-size: 0.69rem;
    font-weight: 700;
    letter-spacing: 0.07em;
    padding: 0 15px;
    height: 100%;
    display: flex;
    align-items: center;
    gap: 7px;
    box-shadow: 3px 0 14px rgba(5, 150, 105, 0.18);
    text-transform: uppercase;
}
.fa-pulse-dot {
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background-color: #a7f3d0;
    box-shadow: 0 0 8px #ffffff;
    animation: faPulse 1.8s infinite ease-in-out;
}
@keyframes faPulse {
    0%, 100% { opacity: 1; transform: scale(1); }
    50% { opacity: 0.35; transform: scale(0.85); }
}
.fa-ticker-viewport {
    overflow: hidden;
    white-space: nowrap;
    width: 100%;
    position: relative;
    display: flex;
}
.fa-ticker-content {
    display: flex;
    align-items: center;
    animation: faTickerScroll 45s linear infinite;
    will-change: transform;
}
.fa-ticker-wrap:hover .fa-ticker-content {
    animation-play-state: paused;
}
@keyframes faTickerScroll {
    0% { transform: translateX(0); }
    100% { transform: translateX(-50%); }
}
.fa-ticker-item {
    display: inline-flex;
    align-items: center;
    gap: 7px;
    padding: 0 18px;
    font-size: 0.80rem;
    color: #3f3f46;
    border-right: 1px solid rgba(24, 24, 27, 0.08);
    flex-shrink: 0;
}
.fa-ticker-item .sym {
    font-weight: 700;
    color: #18181b;
    letter-spacing: 0.01em;
}
.fa-ticker-item .price {
    font-family: 'JetBrains Mono', 'SF Mono', Consolas, monospace;
    font-weight: 600;
    color: #18181b;
}
.fa-ticker-item .chg.pos {
    color: #059669;
    font-weight: 700;
    font-size: 0.75rem;
}
.fa-ticker-item .chg.neg {
    color: #dc2626;
    font-weight: 700;
    font-size: 0.75rem;
}
.fa-ticker-item .chg.neutral {
    color: #71717a;
    font-weight: 600;
    font-size: 0.75rem;
}
.fa-ticker-item .news-tag {
    background: rgba(5, 150, 105, 0.12);
    color: #065f46;
    font-size: 0.66rem;
    font-weight: 700;
    padding: 2px 8px;
    border-radius: 999px;
    border: 1px solid rgba(5, 150, 105, 0.24);
    text-transform: uppercase;
    letter-spacing: 0.04em;
}
.fa-ticker-item .news-headline {
    color: #3f3f46;
    font-style: normal;
    font-weight: 500;
}
</style>
"""


def ticker_tape_html(
    market_items: list[dict[str, Any]],
    news_items: list[dict[str, str]],
    badge_label: str = "LIVE MARKET",
) -> str:
    """Moving ticker taskbar (Yahoo Finance style); all text is HTML-escaped."""
    elements: list[str] = []

    for m in market_items:
        sym = escape(str(m.get("symbol", "")))
        name = escape(str(m.get("name", "")))
        price = escape(str(m.get("price", "")))
        chg = escape(str(m.get("change", "")))
        tone = m.get("tone", "neutral")
        arrow = "▲" if tone == "pos" else ("▼" if tone == "neg" else "•")
        lbl = f"{name} ({sym})" if name and name != sym else sym
        elements.append(
            '<div class="fa-ticker-item">'
            f'<span class="sym">{lbl}</span>'
            f'<span class="price">{price}</span>'
            f'<span class="chg {tone}">{arrow} {chg}</span>'
            "</div>"
        )

    for n in news_items:
        tag = escape(str(n.get("tag", "NEWS")))
        headline = escape(str(n.get("headline", "")))
        elements.append(
            '<div class="fa-ticker-item">'
            f'<span class="news-tag">{tag}</span>'
            f'<span class="news-headline">{headline}</span>'
            "</div>"
        )

    if not elements:
        elements.append(
            '<div class="fa-ticker-item">'
            '<span class="news-headline">Market feed active</span>'
            "</div>"
        )

    single_track = "".join(elements)
    full_track = f'<div class="fa-ticker-content">{single_track}{single_track}</div>'

    return (
        '<div class="fa-ticker-wrap">'
        f'<div class="fa-ticker-badge"><span class="fa-pulse-dot"></span>{escape(badge_label)}</div>'
        f'<div class="fa-ticker-viewport">{full_track}</div>'
        "</div>"
    )


def hero_html(title: str, subtitle: str, badges: list[str]) -> str:
    """Frosted glass hero banner; all text is HTML-escaped."""
    chips = []
    for b in badges:
        is_live = "LIVE" in b.upper()
        cls = "fa-badge live" if is_live else "fa-badge"
        chips.append(f'<span class="{cls}">{escape(b)}</span>')
    return (
        '<div class="fa-hero">'
        f'<div class="fa-hero-left"><h1>{escape(title)}</h1><p>{escape(subtitle)}</p></div>'
        f'<div class="fa-hero-badges">{"".join(chips)}</div>'
        "</div>"
    )


def kpi_card_html(
    label: str,
    value: str,
    delta: str,
    tone: Tone = "neutral",
    featured: bool = False,
) -> str:
    """Glassy V2 KPI card (supports emerald featured variant); all text is HTML-escaped."""
    card_cls = "fa-kpi featured" if featured else "fa-kpi"
    return (
        f'<div class="{card_cls}">'
        f'<div class="lbl">{escape(label)}</div>'
        f'<div class="val">{escape(value)}</div>'
        f'<div class="dlt {tone}">{escape(delta)}</div>'
        "</div>"
    )


def bento_balance_card_html(
    equity_str: str,
    currency_label: str,
    return_delta: str,
    return_tone: Tone,
    cash_str: str,
    invested_str: str,
    verdict: str,
) -> str:
    """Left hero wallet-style Bento card matching Glassy Dashboard V2."""
    pill_cls = f"dlt {return_tone}"
    tone_styles = {
        "pos": "background:rgba(16,185,129,0.14);color:#047857;",
        "neg": "background:rgba(239,68,68,0.14);color:#b91c1c;",
        "neutral": "background:rgba(24,24,27,0.07);color:#52525b;",
    }
    pill_style = tone_styles.get(return_tone, tone_styles["neutral"])
    verdict_color = "#059669" if verdict.upper() == "APPROVE" else "#dc2626"
    return (
        '<div class="fa-balance-card">'
        '<div class="fa-balance-top">'
        '<span class="fa-balance-title">Total Virtual Balance</span>'
        f'<span class="fa-currency-pill">{escape(currency_label)}</span>'
        "</div>"
        f'<div class="fa-balance-val">{escape(equity_str)}</div>'
        f'<span class="{pill_cls}" style="display:inline-block;align-self:flex-start;width:fit-content;'
        f'padding:0.18rem 0.62rem;border-radius:999px;font-size:0.75rem;font-weight:700;{pill_style}">'
        f"{escape(return_delta)}</span>"
        '<div class="fa-mini-grid">'
        '<div class="fa-mini-tile"><div class="mlbl">Cash Reserve</div>'
        f'<div class="mval">{escape(cash_str)}</div></div>'
        '<div class="fa-mini-tile"><div class="mlbl">Invested</div>'
        f'<div class="mval">{escape(invested_str)}</div></div>'
        '<div class="fa-mini-tile"><div class="mlbl">Risk Gate</div>'
        f'<div class="mval" style="color:{verdict_color};">{escape(verdict)}</div></div>'
        "</div></div>"
    )


def risk_limit_meter_html(
    var_pct: float,
    max_var_limit: float,
    var_dollar_str: str,
    cash_weight: float,
    min_cash_weight: float,
) -> str:
    """Progress-bar risk budget widget inspired by Glassy V2 'Monthly Spending Limit'."""
    var_ratio = min(100.0, max(0.0, (var_pct / max_var_limit) * 100.0)) if max_var_limit > 0 else 0.0
    var_cls = "fa-progress-fill"
    if var_ratio >= 95.0:
        var_cls = "fa-progress-fill danger"
    elif var_ratio >= 75.0:
        var_cls = "fa-progress-fill warn"

    cash_ratio = min(100.0, max(0.0, cash_weight * 100.0))
    cash_ok = cash_weight >= min_cash_weight
    cash_cls = "fa-progress-fill" if cash_ok else "fa-progress-fill danger"

    return (
        '<div class="fa-limit-card">'
        '<div class="fa-balance-title" style="margin-bottom:0.4rem;">Deterministic Risk Budget Utilization</div>'
        '<div class="fa-limit-row">'
        '<div class="fa-limit-meta">'
        f"<span>1-Day 95% VaR ({escape(var_dollar_str)} · {var_pct:.2%})</span>"
        f"<span>Limit: {max_var_limit:.2%} ({var_ratio:.0f}% used)</span>"
        "</div>"
        f'<div class="fa-progress-track"><div class="{var_cls}" style="width:{var_ratio:.1f}%;"></div></div>'
        "</div>"
        '<div class="fa-limit-row">'
        '<div class="fa-limit-meta">'
        f"<span>Safe Cash Reserve ({cash_weight:.1%})</span>"
        f"<span>Min Buffer: {min_cash_weight:.1%}</span>"
        "</div>"
        f'<div class="fa-progress-track"><div class="{cash_cls}" style="width:{cash_ratio:.1f}%;"></div></div>'
        "</div></div>"
    )


def executive_brief_html(
    risk_status: str,
    revision_iterations: int,
    alloc_summary_str: str,
    cash_balance_str: str,
    cash_weight: float,
    rationale_summary: str,
    var_dollar_str: str,
    var_pct: float,
) -> str:
    """Light frosted glass Plain-English Executive Summary."""
    is_ok = risk_status.upper() == "APPROVE"
    rg_color = "#059669" if is_ok else "#dc2626"
    verdict_word = "PASSED" if is_ok else "NEEDS REVISION"
    return (
        '<div class="fa-exec-brief">'
        '<div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;">'
        '<div style="font-size:1.0rem;font-weight:800;color:#18181b;display:flex;align-items:center;gap:8px;">'
        "<span>📋</span> Plain-English Executive Summary"
        '<span style="font-size:0.68rem;font-weight:700;color:#065f46;background:rgba(16,185,129,0.14);'
        'padding:3px 9px;border-radius:999px;letter-spacing:0.05em;">FOR NON-FINANCE REVIEWERS</span>'
        "</div>"
        '<div style="font-size:0.80rem;font-weight:600;color:#52525b;">'
        f'Deterministic Risk Gate: <span style="color:{rg_color};font-weight:800;">{escape(risk_status)}</span> '
        f"({revision_iterations} review cycle(s))"
        "</div></div>"
        '<div class="fa-exec-cols">'
        '<div class="fa-exec-tile">'
        '<div style="font-size:0.72rem;font-weight:800;color:#059669;text-transform:uppercase;margin-bottom:4px;">🎯 What FinAgent Decided</div>'
        f'<div style="font-size:0.85rem;color:#27272a;line-height:1.45;">Proposed allocating <strong>{escape(alloc_summary_str)}</strong> '
        f'while retaining <strong>{escape(cash_balance_str)} ({cash_weight:.0%})</strong> in safe virtual cash.</div>'
        "</div>"
        '<div class="fa-exec-tile">'
        '<div style="font-size:0.72rem;font-weight:800;color:#18181b;text-transform:uppercase;margin-bottom:4px;">🧠 Why The AI Decided This</div>'
        f'<div style="font-size:0.85rem;color:#3f3f46;line-height:1.45;">{escape(rationale_summary)}</div>'
        "</div>"
        '<div class="fa-exec-tile">'
        '<div style="font-size:0.72rem;font-weight:800;color:#0d9488;text-transform:uppercase;margin-bottom:4px;">🛡️ Is Your Money Safe?</div>'
        f'<div style="font-size:0.85rem;color:#3f3f46;line-height:1.45;"><strong>{verdict_word}</strong>: On 95% of typical trading days, '
        f'maximum projected 1-day loss is capped at <strong>{escape(var_dollar_str)} ({var_pct:.1%})</strong>.</div>'
        "</div></div></div>"
    )


def tone_for_number(value: float) -> Tone:
    """Positive -> green, negative -> red, zero -> neutral."""
    if value > 0:
        return "pos"
    if value < 0:
        return "neg"
    return "neutral"


def tone_for_verdict(verdict: str) -> Tone:
    """Risk-gate verdict colouring: APPROVE green, REVISE/REJECTED red, else neutral."""
    v = verdict.upper()
    if v == "APPROVE":
        return "pos"
    if v in {"REVISE", "REJECTED"}:
        return "neg"
    return "neutral"


def style_figure(fig: Any, height: int = 380) -> Any:
    """Apply the transparent light-glass Plotly style to a figure and return it."""
    fig.update_layout(
        template="plotly_white",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        colorway=COLORWAY,
        height=height,
        bargap=0.28,
        barcornerradius=7,
        margin=dict(l=16, r=16, t=62, b=16),
        font=dict(
            family="Plus Jakarta Sans, -apple-system, Segoe UI, sans-serif",
            color="#3f3f46",
        ),
        title=dict(font=dict(size=14, color="#18181b"), x=0.01, xanchor="left"),
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.01,
            xanchor="right",
            x=1,
            font=dict(size=11),
        ),
        hoverlabel=dict(bgcolor="#18181b", font_color="#ffffff", font_size=12),
    )
    fig.update_xaxes(gridcolor="rgba(24,24,27,0.06)", zeroline=False)
    fig.update_yaxes(gridcolor="rgba(24,24,27,0.06)", zeroline=False)
    return fig
