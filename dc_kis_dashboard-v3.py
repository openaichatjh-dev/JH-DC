"""
2027 DC 퇴직연금 실시간 대시보드 (모바일 최적화 v3)
- 한국투자증권 KIS Open API 실시간 현재가 · iNAV · 괴리율 · 추적오차 · 구성종목 Top 10
- [v3 신규] 20일·60일 시장 평단(VWAP), 52주 고점 대비 낙폭(MDD), 목표 비중 대비 매수 필요 금액/주수
- 모바일 전용 2x2 컴팩트 KPI · 카드형 종목 리스트(가로스크롤 없음)
- 겹침 없는 깔끔한 캔들차트 (보조지표 토글 + 천원단위 가격축 + 하단 범례)
- 메인 화면에서 바로 수정하는 내 평단·수량 입력 (사이드바 안 열어도 됨)
"""

from __future__ import annotations

import datetime as dt
import json
import os
import time
from pathlib import Path
from typing import Any

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import requests
import streamlit as st

# ---------------------------------------------------------------------------
# 1. 기본 설정 및 CSS (모바일 컴팩트 디자인)
# ---------------------------------------------------------------------------
st.set_page_config(page_title="2027 DC 실시간", page_icon="📈", layout="wide", initial_sidebar_state="collapsed")

st.markdown("""
<style>
  .block-container { padding-top: 1.2rem !important; padding-bottom: 4.5rem !important; padding-left: 0.9rem !important; padding-right: 0.9rem !important; max-width: 900px; }
  .dc-kpi-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; margin: 10px 0 14px; }
  @media (min-width: 640px) { .dc-kpi-grid { grid-template-columns: repeat(4, minmax(0, 1fr)); } }
  .dc-kpi { background: #161b26; border: 1px solid #263042; border-radius: 14px; padding: 12px 14px; }
  .dc-kpi-label { font-size: 12px; color: #94a3b8; margin-bottom: 4px; }
  .dc-kpi-val { font-size: 20px; font-weight: 700; color: #f8fafc; font-variant-numeric: tabular-nums; line-height: 1.2; }
  .dc-kpi-sub { font-size: 12px; margin-top: 4px; color: #94a3b8; font-variant-numeric: tabular-nums; }
  .pos { color: #34d399 !important; }
  .neg { color: #fb7185 !important; }
  .warn { color: #fbbf24 !important; }
  .muted { color: #94a3b8 !important; }

  .dc-gauge-wrap { background: #161b26; border: 1px solid #263042; border-radius: 14px; padding: 12px 14px; margin-bottom: 14px; }
  .dc-gauge-top { display: flex; justify-content: space-between; font-size: 12px; margin-bottom: 8px; color: #e2e8f0; font-weight: 600; }
  .dc-gauge-bg { position: relative; height: 10px; border-radius: 999px; background: #263042; overflow: hidden; }
  .dc-gauge-fill { height: 100%; border-radius: 999px; }
  .dc-gauge-mark { position: absolute; top: 0; bottom: 0; width: 2px; background: #fbbf24; left: 70%; }

  .dc-card { background: #161b26; border: 1px solid #263042; border-radius: 14px; padding: 12px 14px; margin-bottom: 10px; }
  .dc-card-top { display: flex; justify-content: space-between; align-items: flex-start; gap: 8px; }
  .dc-name { font-size: 14px; font-weight: 700; color: #f8fafc; }
  .dc-code { font-size: 11px; font-family: monospace; color: #94a3b8; background: #0f141e; padding: 1px 6px; border-radius: 6px; margin-left: 4px; }
  .dc-badge { font-size: 11px; font-weight: 600; padding: 1px 7px; border-radius: 999px; margin-left: 4px; }
  .b-risk { background: rgba(244,63,94,0.16); color: #fda4af; }
  .b-safe { background: rgba(56,189,248,0.16); color: #7dd3fc; }
  .dc-price { text-align: right; font-variant-numeric: tabular-nums; }
  .dc-price-main { font-size: 15px; font-weight: 700; color: #f8fafc; }
  .dc-price-chg { font-size: 12px; font-weight: 600; }

  .dc-card-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 6px; margin-top: 9px; padding-top: 9px; border-top: 1px solid #222c3c; font-size: 12px; font-variant-numeric: tabular-nums; }
  .dc-sub-l { font-size: 10.5px; color: #8b9bb4; display: block; margin-bottom: 2px; }
  .dc-sub-v { font-weight: 600; color: #e2e8f0; }

  .dc-stat-bar { display: flex; justify-content: space-between; align-items: center; margin-top: 8px; padding: 7px 10px; background: #0f141e; border-radius: 9px; font-size: 11.5px; color: #cbd5e1; font-variant-numeric: tabular-nums; gap: 6px; flex-wrap: wrap; }
  .dc-buy-tag { font-size: 11px; font-weight: 700; padding: 2px 8px; border-radius: 999px; background: rgba(52,211,153,0.14); color: #6ee7b7; border: 1px solid rgba(52,211,153,0.3); }
  .dc-trim-tag { font-size: 11px; font-weight: 700; padding: 2px 8px; border-radius: 999px; background: rgba(251,113,133,0.14); color: #fda4af; border: 1px solid rgba(251,113,133,0.3); }

  .dc-sig-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; margin: 10px 0; }
  @media (min-width: 640px) { .dc-sig-grid { grid-template-columns: repeat(4, minmax(0, 1fr)); } }
  .dc-pill-row { display: flex; flex-wrap: wrap; gap: 6px; margin: 8px 0 4px; }
  .dc-pill { font-size: 12px; font-weight: 600; padding: 4px 10px; border-radius: 999px; background: #1e2536; border: 1px solid #303b52; color: #e2e8f0; font-variant-numeric: tabular-nums; }
  .dc-pill-tp { border-color: rgba(52,211,153,0.45); color: #6ee7b7; }
  .dc-pill-sl { border-color: rgba(251,113,133,0.45); color: #fda4af; }
  .dc-pill-vwap { border-color: rgba(251,191,36,0.45); color: #fcd34d; }
</style>
""", unsafe_allow_html=True)

KIS_BASE_URL = "https://openapi.koreainvestment.com:9443"
PORTFOLIO_FILE = Path("my_dc_portfolio.json")

DEFAULT_ASSETS = [
    {"code": "360750", "name": "TIGER 미국S&P500", "type": "위험", "target_pct": 50.0, "is_etf": True, "avg_price": 24530, "qty": 0, "target_gain": 15.0, "stop_loss": 10.0},
    {"code": "232080", "name": "TIGER 코스닥150", "type": "위험", "target_pct": 10.0, "is_etf": True, "avg_price": 12525, "qty": 0, "target_gain": 12.0, "stop_loss": 9.0},
    {"code": "0072R0", "name": "TIGER KRX금현물", "type": "위험", "target_pct": 10.0, "is_etf": True, "avg_price": 10350, "qty": 0, "target_gain": 15.0, "stop_loss": 10.0},
    {"code": "BOND20Y", "name": "개인투자용 국채(20년)", "type": "안전", "target_pct": 10.0, "is_etf": False, "avg_price": 10000, "qty": 0, "target_gain": 0.0, "stop_loss": 0.0},
    {"code": "0238P0", "name": "TIGER S&P500미국채혼합50", "type": "안전", "target_pct": 10.0, "is_etf": True, "avg_price": 9810, "qty": 0, "target_gain": 10.0, "stop_loss": 7.0},
    {"code": "0043B0", "name": "TIGER 머니마켓액티브", "type": "안전", "target_pct": 10.0, "is_etf": True, "avg_price": 102410, "qty": 0, "target_gain": 4.0, "stop_loss": 2.0},
    {"code": "CASH", "name": "현금 / 대기자금", "type": "안전", "target_pct": 0.0, "is_etf": False, "avg_price": 1, "qty": 120000000, "target_gain": 0.0, "stop_loss": 0.0},
]


def load_portfolio() -> list[dict[str, Any]]:
    if PORTFOLIO_FILE.exists():
        try:
            return json.loads(PORTFOLIO_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return [dict(item) for item in DEFAULT_ASSETS]


def save_portfolio(items: list[dict[str, Any]]) -> None:
    try:
        PORTFOLIO_FILE.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def fmt_won_short(n: float) -> str:
    abs_n = abs(n)
    sign = "-" if n < 0 else ""
    if abs_n >= 100_000_000:
        return f"{sign}{abs_n/100_000_000:.2f}억"
    if abs_n >= 10_000:
        return f"{sign}{abs_n/10_000:,.0f}만"
    return f"{sign}{abs_n:,.0f}원"


# ---------------------------------------------------------------------------
# 2. 한국투자증권 KIS Open API 클라이언트 (안정성 강화)
# ---------------------------------------------------------------------------
@st.cache_data(ttl=60 * 60 * 12, show_spinner=False)
def get_kis_access_token(app_key: str, app_secret: str) -> str:
    url = f"{KIS_BASE_URL}/oauth2/tokenP"
    payload = {"grant_type": "client_credentials", "appkey": app_key, "appsecret": app_secret}
    resp = requests.post(url, json=payload, timeout=10)
    resp.raise_for_status()
    data = resp.json()
    if "access_token" not in data:
        raise RuntimeError(f"토큰 발급 실패: {data}")
    return data["access_token"]


def kis_headers(token: str, app_key: str, app_secret: str, tr_id: str) -> dict[str, str]:
    return {
        "content-type": "application/json; charset=utf-8",
        "authorization": f"Bearer {token}",
        "appkey": app_key,
        "appsecret": app_secret,
        "tr_id": tr_id,
        "custtype": "P",
    }


@st.cache_data(ttl=15, show_spinner=False)
def fetch_etf_snapshot(token: str, app_key: str, app_secret: str, code: str) -> dict[str, Any]:
    url = f"{KIS_BASE_URL}/uapi/etfetn/v1/quotations/inquire-price"
    params = {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": code}
    resp = requests.get(url, headers=kis_headers(token, app_key, app_secret, "FHPST02400000"), params=params, timeout=10)
    resp.raise_for_status()
    body = resp.json()
    if body.get("rt_cd") != "0":
        raise RuntimeError(body.get("msg1", "조회 실패"))
    out = body.get("output", {})

    def f_float(k: str, default: float = 0.0) -> float:
        try:
            return float(str(out.get(k, default)).replace(",", ""))
        except Exception:
            return default

    price = f_float("stck_prpr")
    nav = f_float("nav")
    disparity = f_float("dprt")
    if disparity == 0.0 and nav > 0 and price > 0:
        disparity = round(((price - nav) / nav) * 100.0, 2)

    return {
        "price": price,
        "change_pct": f_float("prdy_ctrt"),
        "nav": nav,
        "disparity_pct": disparity,
        "tracking_err": f_float("trc_errt"),
        "volume": int(f_float("acml_vol")),
    }


@st.cache_data(ttl=90, show_spinner=False)
def fetch_ohlcv(token: str, app_key: str, app_secret: str, code: str, period: str = "D", lookback_days: int = 130) -> pd.DataFrame:
    """일봉/주봉 조회 (500 일시 오류 시 자동 1회 재시도)."""
    url = f"{KIS_BASE_URL}/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice"
    end_dt = dt.date.today()
    start_dt = end_dt - dt.timedelta(days=lookback_days if period == "D" else 520)
    params = {
        "FID_COND_MRKT_DIV_CODE": "J",
        "FID_INPUT_ISCD": code,
        "FID_INPUT_DATE_1": start_dt.strftime("%Y%m%d"),
        "FID_INPUT_DATE_2": end_dt.strftime("%Y%m%d"),
        "FID_PERIOD_DIV_CODE": period,
        "FID_ORG_ADJ_PRC": "0",
    }

    last_err = None
    for _ in range(2):
        try:
            resp = requests.get(url, headers=kis_headers(token, app_key, app_secret, "FHKST03010100"), params=params, timeout=12)
            resp.raise_for_status()
            body = resp.json()
            if body.get("rt_cd") != "0":
                raise RuntimeError(body.get("msg1", "차트 조회 실패"))
            rows = body.get("output2", [])
            if not rows:
                return pd.DataFrame()
            df = pd.DataFrame(rows)
            df = df[df["stck_bsop_date"].astype(str).str.len() == 8].copy()
            df["date"] = pd.to_datetime(df["stck_bsop_date"], format="%Y%m%d")
            for col, src in [("open", "stck_oprc"), ("high", "stck_hgpr"), ("low", "stck_lwpr"), ("close", "stck_clpr"), ("volume", "acml_vol")]:
                df[col] = pd.to_numeric(df[src], errors="coerce")
            return df.dropna(subset=["close"]).sort_values("date").reset_index(drop=True)[["date", "open", "high", "low", "close", "volume"]]
        except Exception as exc:
            last_err = exc
            time.sleep(0.4)
    raise RuntimeError(f"잠시 후 새로고침해 주세요 ({last_err})")


@st.cache_data(ttl=600, show_spinner=False)
def fetch_market_stats(token: str, app_key: str, app_secret: str, code: str, cur_price: float) -> dict[str, float]:
    """20일·60일 VWAP(시장 평균 매수가 추정) 및 52주(약 1년) 고점 대비 낙폭(MDD)·위치 계산."""
    stats = {"vwap20": 0.0, "vwap60": 0.0, "high52": 0.0, "low52": 0.0, "dd_pct": 0.0, "pos_pct": 50.0, "disp60": 0.0}
    try:
        df = fetch_ohlcv(token, app_key, app_secret, code, period="D", lookback_days=370)
        if df.empty:
            return stats

        typical = (df["high"] + df["low"] + df["close"]) / 3.0
        vol = df["volume"].fillna(0)

        for days, key in [(20, "vwap20"), (60, "vwap60")]:
            sub_t = typical.tail(days)
            sub_v = vol.tail(days)
            v_sum = float(sub_v.sum())
            stats[key] = float((sub_t * sub_v).sum() / v_sum) if v_sum > 0 else float(sub_t.mean())

        if len(df) >= 60:
            ma60 = float(df["close"].tail(60).mean())
            if ma60 > 0 and cur_price > 0:
                stats["disp60"] = ((cur_price / ma60) - 1.0) * 100.0

        high52 = float(df["high"].max())
        low52 = float(df["low"].min())
        stats["high52"] = high52
        stats["low52"] = low52
        if cur_price > 0 and high52 > 0:
            stats["dd_pct"] = ((cur_price - high52) / high52) * 100.0
        if high52 > low52 and cur_price > 0:
            stats["pos_pct"] = max(0.0, min(100.0, ((cur_price - low52) / (high52 - low52)) * 100.0))
    except Exception:
        pass
    return stats


@st.cache_data(ttl=300, show_spinner=False)
def fetch_etf_components(token: str, app_key: str, app_secret: str, code: str) -> pd.DataFrame:
    url = f"{KIS_BASE_URL}/uapi/etfetn/v1/quotations/inquire-component-stock-price"
    params = {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": code, "FID_COND_SCR_DIV_CODE": "11216"}
    resp = requests.get(url, headers=kis_headers(token, app_key, app_secret, "FHKST121600C0"), params=params, timeout=10)
    resp.raise_for_status()
    body = resp.json()
    if body.get("rt_cd") != "0":
        return pd.DataFrame()
    rows = body.get("output2", [])
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows)
    keep = {}
    if "hts_kor_isnm" in df.columns:
        keep["종목"] = df["hts_kor_isnm"]
    if "etf_cnfg_issu_rlim" in df.columns:
        keep["비중(%)"] = pd.to_numeric(df["etf_cnfg_issu_rlim"], errors="coerce")
    if "prdy_ctrt" in df.columns:
        keep["등락(%)"] = pd.to_numeric(df["prdy_ctrt"], errors="coerce")
    out_df = pd.DataFrame(keep)
    if "비중(%)" in out_df.columns:
        out_df = out_df.sort_values("비중(%)", ascending=False)
    return out_df.head(10).reset_index(drop=True)


# ---------------------------------------------------------------------------
# 3. 보조지표 & 모바일 최적화 차트
# ---------------------------------------------------------------------------
def add_indicators(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["ma5"] = out["close"].rolling(5).mean()
    out["ma20"] = out["close"].rolling(20).mean()
    out["ma60"] = out["close"].rolling(60).mean()
    std20 = out["close"].rolling(20).std()
    out["bb_upper"] = out["ma20"] + 2 * std20
    out["bb_lower"] = out["ma20"] - 2 * std20
    delta = out["close"].diff()
    gain = delta.clip(lower=0).rolling(14).mean()
    loss = (-delta.clip(upper=0)).rolling(14).mean()
    out["rsi14"] = 100 - (100 / (1 + (gain / loss.replace(0, pd.NA))))
    out["disp20"] = ((out["close"] / out["ma20"]) - 1) * 100
    return out


def judge_signal(last: pd.Series, disparity_nav: float) -> tuple[str, str]:
    rsi = float(last["rsi14"]) if pd.notna(last.get("rsi14")) else 50.0
    disp = float(last["disp20"]) if pd.notna(last.get("disp20")) else 0.0
    nav_msg = ""
    if disparity_nav >= 0.4:
        nav_msg = f" · 괴리율 {disparity_nav:+.2f}%(고평가 주의, 지정가!)"
    elif disparity_nav <= -0.4:
        nav_msg = f" · 괴리율 {disparity_nav:+.2f}%(저평가)"

    if rsi <= 35 or disp <= -5.0:
        return "과매도·매수구간", f"RSI {rsi:.1f} / 20일 이격 {disp:+.1f}%{nav_msg}"
    if rsi >= 70 or disp >= 8.0:
        return "과열·익절검토", f"RSI {rsi:.1f} / 20일 이격 {disp:+.1f}%{nav_msg}"
    return "중립·보유구간", f"RSI {rsi:.1f} / 20일 이격 {disp:+.1f}%{nav_msg}"


def build_mobile_chart(
    df: pd.DataFrame,
    show_ma: bool,
    show_bb: bool,
    show_lines: bool,
    avg_price: float,
    target_gain: float,
    stop_loss: float,
    vwap60: float = 0.0,
) -> go.Figure:
    view = df.tail(60).copy()
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.74, 0.26], vertical_spacing=0.05)

    fig.add_trace(
        go.Candlestick(
            x=view["date"], open=view["open"], high=view["high"], low=view["low"], close=view["close"],
            name="캔들",
            increasing_line_color="#f43f5e", increasing_fillcolor="#f43f5e",
            decreasing_line_color="#38bdf8", decreasing_fillcolor="#38bdf8",
        ),
        row=1, col=1,
    )

    if show_ma:
        fig.add_trace(go.Scatter(x=view["date"], y=view["ma5"], name="MA5", line=dict(width=1.3, color="#fbbf24")), row=1, col=1)
        fig.add_trace(go.Scatter(x=view["date"], y=view["ma20"], name="MA20", line=dict(width=1.5, color="#34d399")), row=1, col=1)
        fig.add_trace(go.Scatter(x=view["date"], y=view["ma60"], name="MA60", line=dict(width=1.3, color="#a78bfa")), row=1, col=1)

    if show_bb:
        fig.add_trace(go.Scatter(x=view["date"], y=view["bb_upper"], name="BB", line=dict(width=1, dash="dot", color="rgba(148,163,184,0.65)"), showlegend=True), row=1, col=1)
        fig.add_trace(go.Scatter(x=view["date"], y=view["bb_lower"], name="BB하단", line=dict(width=1, dash="dot", color="rgba(148,163,184,0.65)"), showlegend=False), row=1, col=1)

    if show_lines and avg_price > 0:
        fig.add_hline(y=avg_price, line_dash="dash", line_color="rgba(226,232,240,0.65)", line_width=1.1, row=1, col=1)
        if target_gain > 0:
            fig.add_hline(y=avg_price * (1 + target_gain / 100), line_dash="dot", line_color="#34d399", line_width=1.3, row=1, col=1)
        if stop_loss > 0:
            fig.add_hline(y=avg_price * (1 - stop_loss / 100), line_dash="dot", line_color="#fb7185", line_width=1.3, row=1, col=1)

    if show_lines and vwap60 > 0:
        fig.add_hline(y=vwap60, line_dash="dashdot", line_color="rgba(251,191,36,0.75)", line_width=1.2, row=1, col=1)

    fig.add_trace(go.Scatter(x=view["date"], y=view["rsi14"], name="RSI", line=dict(width=1.5, color="#818cf8"), showlegend=False), row=2, col=1)
    fig.add_hline(y=70, line_dash="dot", line_color="rgba(251,113,133,0.6)", line_width=1, row=2, col=1)
    fig.add_hline(y=30, line_dash="dot", line_color="rgba(52,211,153,0.6)", line_width=1, row=2, col=1)

    fig.update_layout(
        template="plotly_dark",
        paper_bgcolor="#111622",
        plot_bgcolor="#111622",
        height=440,
        xaxis_rangeslider_visible=False,
        margin=dict(l=4, r=4, t=12, b=36),
        legend=dict(orientation="h", yanchor="top", y=-0.12, xanchor="center", x=0.5, font=dict(size=11, color="#cbd5e1")),
        hovermode="x unified",
    )
    fig.update_xaxes(showgrid=False, tickformat="%m/%d", tickfont=dict(size=10, color="#94a3b8"))
    fig.update_yaxes(side="right", tickformat=",", tickfont=dict(size=10, color="#94a3b8"), gridcolor="rgba(148,163,184,0.12)", row=1, col=1)
    fig.update_yaxes(side="right", range=[0, 100], tickvals=[30, 50, 70], tickfont=dict(size=10, color="#94a3b8"), gridcolor="rgba(148,163,184,0.12)", title_text="RSI", title_font=dict(size=10, color="#94a3b8"), row=2, col=1)
    return fig


# ---------------------------------------------------------------------------
# 4. 상단 헤더 & API 연결
# ---------------------------------------------------------------------------
c_t, c_r = st.columns([3, 1])
with c_t:
    st.markdown("### 2027 DC 실시간 대시보드")
with c_r:
    if st.button("↻ 새로고침", use_container_width=True):
        fetch_etf_snapshot.clear()
        fetch_ohlcv.clear()
        fetch_market_stats.clear()
        st.rerun()

default_key = st.secrets.get("KIS_APP_KEY", os.getenv("KIS_APP_KEY", "")) if hasattr(st, "secrets") else os.getenv("KIS_APP_KEY", "")
default_secret = st.secrets.get("KIS_APP_SECRET", os.getenv("KIS_APP_SECRET", "")) if hasattr(st, "secrets") else os.getenv("KIS_APP_SECRET", "")

with st.sidebar:
    st.header("한투 Open API 설정")
    app_key = st.text_input("APP KEY", value=default_key, type="password")
    app_secret = st.text_input("APP SECRET", value=default_secret, type="password")

if not app_key or not app_secret:
    st.info("Streamlit `Secrets` 또는 왼쪽 사이드바에 한투 `KIS_APP_KEY`·`KIS_APP_SECRET`을 입력해 주세요.")
    st.stop()

try:
    token = get_kis_access_token(app_key, app_secret)
except Exception as exc:
    st.error(f"API 토큰 발급 실패: {exc}")
    st.stop()

portfolio = load_portfolio()

# 실시간 ETF 시세 수집 + 시장 평단(VWAP)·52주 MDD 수집
snapshots: dict[str, dict[str, Any]] = {}
market_stats: dict[str, dict[str, float]] = {}
for item in portfolio:
    if item["is_etf"]:
        try:
            snap = fetch_etf_snapshot(token, app_key, app_secret, item["code"])
            snapshots[item["code"]] = snap
            market_stats[item["code"]] = fetch_market_stats(token, app_key, app_secret, item["code"], snap["price"])
        except Exception as exc:
            st.warning(f"{item['name']} 조회 오류: {exc}")

# 포트폴리오 집계
rows = []
total_cost = total_val = risky_val = sp_val = mix50_val = 0.0
for item in portfolio:
    snap = snapshots.get(item["code"])
    cur = snap["price"] if snap else float(item["avg_price"] or 1)
    cost = item["qty"] * item["avg_price"]
    val = item["qty"] * cur
    pnl = val - cost
    ret = (pnl / cost * 100.0) if cost > 0 else 0.0
    total_cost += cost
    total_val += val
    if item["type"] == "위험":
        risky_val += val
    if item["code"] == "360750":
        sp_val += val
    if item["code"] == "0238P0":
        mix50_val += val
    rows.append({
        "item": item,
        "snap": snap,
        "mstat": market_stats.get(item["code"], {}),
        "cur": cur,
        "cost": cost,
        "val": val,
        "pnl": pnl,
        "ret": ret,
    })

for r in rows:
    r["weight"] = (r["val"] / total_val * 100.0) if total_val > 0 else 0.0
    target_val = total_val * (r["item"]["target_pct"] / 100.0)
    r["gap_won"] = target_val - r["val"]
    r["gap_qty"] = int(round(r["gap_won"] / r["cur"])) if r["cur"] > 0 else 0

total_pnl = total_val - total_cost
total_ret = (total_pnl / total_cost * 100.0) if total_cost > 0 else 0.0
risky_pct = (risky_val / total_val * 100.0) if total_val > 0 else 0.0
eff_sp_pct = ((sp_val + mix50_val * 0.5) / total_val * 100.0) if total_val > 0 else 0.0
headroom = total_val * 0.70 - risky_val

# ---------------------------------------------------------------------------
# 5. 모바일 컴팩트 2x2 KPI + 70% 한도 게이지
# ---------------------------------------------------------------------------
pnl_cls = "pos" if total_pnl > 0 else ("neg" if total_pnl < 0 else "")
r_cls = "neg" if risky_pct > 70 else ("warn" if risky_pct >= 65 else "pos")
gauge_color = "#f43f5e" if risky_pct > 70 else ("#fbbf24" if risky_pct >= 65 else "#10b981")

st.markdown(f"""
<div class="dc-kpi-grid">
  <div class="dc-kpi">
    <div class="dc-kpi-label">총 평가금액</div>
    <div class="dc-kpi-val">{fmt_won_short(total_val)}</div>
    <div class="dc-kpi-sub">원금 {fmt_won_short(total_cost)}</div>
  </div>
  <div class="dc-kpi">
    <div class="dc-kpi-label">총 평가손익</div>
    <div class="dc-kpi-val {pnl_cls}">{'+' if total_pnl > 0 else ''}{fmt_won_short(total_pnl)}</div>
    <div class="dc-kpi-sub {pnl_cls}">{total_ret:+.2f}%</div>
  </div>
  <div class="dc-kpi">
    <div class="dc-kpi-label">위험자산 비중</div>
    <div class="dc-kpi-val {r_cls}">{risky_pct:.1f}%</div>
    <div class="dc-kpi-sub {r_cls}">{'한도 초과' if risky_pct > 70 else f'여유 {fmt_won_short(max(0, headroom))}'}</div>
  </div>
  <div class="dc-kpi">
    <div class="dc-kpi-label">실질 S&amp;P500</div>
    <div class="dc-kpi-val">{eff_sp_pct:.1f}%</div>
    <div class="dc-kpi-sub">채혼 50% 합산</div>
  </div>
</div>

<div class="dc-gauge-wrap">
  <div class="dc-gauge-top">
    <span>DC 위험자산 70% 한도</span>
    <span class="{r_cls}">{risky_pct:.1f}% / 70%</span>
  </div>
  <div class="dc-gauge-bg">
    <div class="dc-gauge-fill" style="width:{min(100, risky_pct):.1f}%; background:{gauge_color};"></div>
    <div class="dc-gauge-mark"></div>
  </div>
</div>
""", unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# 6. 탭 구성 (모바일 한 손 조작)
# ---------------------------------------------------------------------------
tab_live, tab_chart, tab_edit = st.tabs(["실시간 시세", "차트·손익비", "내 평단·수량"])

with tab_live:
    for r in rows:
        it = r["item"]
        snap = r["snap"]
        ms = r["mstat"]
        b_cls = "b-risk" if it["type"] == "위험" else "b-safe"
        chg = snap["change_pct"] if snap else 0.0
        chg_cls = "pos" if chg > 0 else ("neg" if chg < 0 else "")
        if snap:
            nav_str = f"{snap['nav']:,.0f}"
            disp = snap["disparity_pct"]
            disp_cls = "neg" if abs(disp) >= 0.5 else ("warn" if abs(disp) >= 0.3 else "pos")
            disp_str = f"{disp:+.2f}%"
        else:
            nav_str = "-"
            disp_cls = ""
            disp_str = "-"

        # 목표 비중 대비 매수/매도 필요 금액·주수
        if it["target_pct"] > 0 and it["is_etf"]:
            if r["gap_won"] > 50_000:
                action_html = f'<span class="dc-buy-tag">매수 {fmt_won_short(r["gap_won"])} ({r["gap_qty"]:,}주)</span>'
            elif r["gap_won"] < -50_000:
                action_html = f'<span class="dc-trim-tag">축소 {fmt_won_short(abs(r["gap_won"]))} ({abs(r["gap_qty"]):,}주)</span>'
            else:
                action_html = '<span class="muted">목표 비중 도달</span>'
        else:
            action_html = f'<span class="muted">대기/비ETF</span>'

        # VWAP(시장 평단) & 52주 고점 대비 낙폭
        vwap_html = ""
        if ms and ms.get("vwap60", 0) > 0:
            v20 = ms.get("vwap20", 0)
            v60 = ms.get("vwap60", 0)
            dd = ms.get("dd_pct", 0.0)
            dd_cls = "pos" if dd <= -10 else ("warn" if dd <= -5 else "muted")
            v_cls = "pos" if r["cur"] < v60 else "neg"
            vwap_html = f"""
            <div class="dc-stat-bar">
              <span>시장평단 20일 <b>{v20:,.0f}</b> · 60일 <b class="{v_cls}">{v60:,.0f}</b></span>
              <span>52주 고점대비 <b class="{dd_cls}">{dd:+.1f}%</b></span>
            </div>
            """

        rp_cls = "pos" if r["pnl"] > 0 else ("neg" if r["pnl"] < 0 else "")
        st.markdown(f"""
        <div class="dc-card">
          <div class="dc-card-top">
            <div>
              <span class="dc-name">{it['name']}</span>
              <span class="dc-code">{it['code']}</span>
              <span class="dc-badge {b_cls}">{it['type']}</span>
            </div>
            <div class="dc-price">
              <div class="dc-price-main">{r['cur']:,.0f}원</div>
              <div class="dc-price-chg {chg_cls}">{chg:+.2f}%</div>
            </div>
          </div>
          <div class="dc-card-grid">
            <div><span class="dc-sub-l">iNAV / 괴리율</span><span class="dc-sub-v">{nav_str} · <span class="{disp_cls}">{disp_str}</span></span></div>
            <div><span class="dc-sub-l">보유 / 수익률</span><span class="dc-sub-v">{it['qty']:,} · <span class="{rp_cls}">{r['ret']:+.1f}%</span></span></div>
            <div style="text-align:right;"><span class="dc-sub-l">비중 (목표 {it['target_pct']:.0f}%)</span><span class="dc-sub-v">{r['weight']:.1f}%</span></div>
          </div>
          {vwap_html}
          <div style="display:flex; justify-content:space-between; align-items:center; margin-top:7px; font-size:11px;">
            <span class="muted">목표 대비</span>
            {action_html}
          </div>
        </div>
        """, unsafe_allow_html=True)
    st.caption("※ 시장평단(VWAP): 최근 20·60거래일 거래량 가중 평균가. 현재가가 60일 평단 아래(초록색)면 최근 분기 매수자보다 싸게 사는 구간입니다.")

with tab_chart:
    etf_items = [x for x in portfolio if x["is_etf"]]
    labels = [f"{x['name']} ({x['code']})" for x in etf_items]
    c_sel, c_per = st.columns([2.2, 1])
    sel_label = c_sel.selectbox("종목 선택", labels, index=1, label_visibility="collapsed")
    period = c_per.radio("봉", ["일봉", "주봉"], horizontal=True, label_visibility="collapsed")

    sel_item = etf_items[labels.index(sel_label)]
    sel_code = sel_item["code"]
    sel_snap = snapshots.get(sel_code, {})
    sel_ms = market_stats.get(sel_code, {})

    try:
        ohlcv = fetch_ohlcv(token, app_key, app_secret, sel_code, period="D" if period == "일봉" else "W")
        ohlcv = add_indicators(ohlcv)
    except Exception as exc:
        st.error(f"차트 조회 오류: {exc}")
        ohlcv = pd.DataFrame()

    if not ohlcv.empty:
        last = ohlcv.iloc[-1]
        cur_p = float(sel_snap.get("price", last["close"]))
        entry_p = float(sel_item["avg_price"]) if sel_item["avg_price"] > 0 else cur_p
        tp_p = entry_p * (1 + sel_item["target_gain"] / 100)
        sl_p = entry_p * (1 - sel_item["stop_loss"] / 100)
        rr = max(0.0, tp_p - cur_p) / max(1.0, cur_p - sl_p) if cur_p > sl_p else 0.0
        disp_nav = float(sel_snap.get("disparity_pct", 0.0))
        vwap60 = float(sel_ms.get("vwap60", 0.0))
        verdict, reason = judge_signal(last, disp_nav)
        v_cls = "pos" if "매수" in verdict else ("neg" if "과열" in verdict else "")
        d_cls = "neg" if abs(disp_nav) >= 0.5 else ("warn" if abs(disp_nav) >= 0.3 else "pos")

        st.markdown(f"""
        <div class="dc-sig-grid">
          <div class="dc-kpi"><div class="dc-kpi-label">구간 판독</div><div class="dc-kpi-val {v_cls}" style="font-size:15px;">{verdict}</div></div>
          <div class="dc-kpi"><div class="dc-kpi-label">실시간 괴리율</div><div class="dc-kpi-val {d_cls}" style="font-size:17px;">{disp_nav:+.2f}%</div><div class="dc-kpi-sub">iNAV {sel_snap.get('nav', 0.0):,.0f}</div></div>
          <div class="dc-kpi"><div class="dc-kpi-label">손익비 (R:R)</div><div class="dc-kpi-val" style="font-size:17px;">{rr:.2f} : 1</div><div class="dc-kpi-sub">현재 {cur_p:,.0f}원</div></div>
          <div class="dc-kpi"><div class="dc-kpi-label">52주 고점대비</div><div class="dc-kpi-val" style="font-size:17px;">{sel_ms.get('dd_pct', 0.0):+.1f}%</div><div class="dc-kpi-sub">RSI {last['rsi14']:.1f}</div></div>
        </div>
        <div class="dc-pill-row">
          <span class="dc-pill">내 평단 {entry_p:,.0f}원</span>
          <span class="dc-pill dc-pill-vwap">60일 시장평단 {vwap60:,.0f}원</span>
          <span class="dc-pill dc-pill-tp">익절(+{sel_item['target_gain']:.0f}%) {tp_p:,.0f}원</span>
          <span class="dc-pill dc-pill-sl">손절(-{sel_item['stop_loss']:.0f}%) {sl_p:,.0f}원</span>
        </div>
        """, unsafe_allow_html=True)

        st.caption(reason)

        t1, t2, t3 = st.columns(3)
        show_ma = t1.checkbox("이평선", value=True)
        show_bb = t2.checkbox("볼린저", value=False)
        show_lines = t3.checkbox("기준선·평단", value=True)

        fig = build_mobile_chart(ohlcv, show_ma, show_bb, show_lines, entry_p, sel_item["target_gain"], sel_item["stop_loss"], vwap60=vwap60)
        st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})

    with st.expander(f"{sel_item['name']} 구성종목 Top 10"):
        comp_df = fetch_etf_components(token, app_key, app_secret, sel_code)
        if comp_df.empty:
            st.caption("구성종목 데이터가 제공되지 않는 상품입니다.")
        else:
            st.dataframe(comp_df, use_container_width=True, hide_index=True)

with tab_edit:
    st.caption("실제 매수한 뒤 평단가·수량을 입력하고 맨 아래 **저장하기**를 누르세요. (사이드바 안 열어도 됩니다)")
    edited_rows = []
    for it in portfolio:
        with st.expander(f"{it['name']} ({it['code']}) — 보유 {it['qty']:,}", expanded=False):
            c1, c2 = st.columns(2)
            avg = c1.number_input("평단가(원)", min_value=0.0, value=float(it["avg_price"]), step=10.0, key=f"m_avg_{it['code']}")
            qty = c2.number_input("수량(주/원)", min_value=0, value=int(it["qty"]), step=1, key=f"m_qty_{it['code']}")
            c3, c4 = st.columns(2)
            tg = c3.number_input("익절 목표(+%)", min_value=0.0, value=float(it["target_gain"]), step=0.5, key=f"m_tg_{it['code']}")
            sl = c4.number_input("손절 기준(-%)", min_value=0.0, value=float(it["stop_loss"]), step=0.5, key=f"m_sl_{it['code']}")
            upd = dict(it)
            upd.update({"avg_price": avg, "qty": qty, "target_gain": tg, "stop_loss": sl})
            edited_rows.append(upd)

    if st.button("💾 보유 내역 저장하기", type="primary", use_container_width=True):
        save_portfolio(edited_rows)
        st.success("저장했습니다! 실시간 시세 탭에서 바로 반영됩니다.")
        st.rerun()
