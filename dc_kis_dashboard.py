"""
2027 DC 퇴직연금 실시간 대시보드 (한국투자증권 KIS Open API + Streamlit)
==========================================================================
[설치 패키지 - requirements.txt]
streamlit>=1.35.0
requests>=2.31.0
pandas>=2.2.0
plotly>=5.22.0

[실행 방법]
1. pip install streamlit requests pandas plotly
2. streamlit run dc_kis_dashboard.py
3. 왼쪽 사이드바(또는 .streamlit/secrets.toml)에 한투 APP_KEY, APP_SECRET 입력

※ 주의: 한국투자증권 Open API는 실전투자 계좌 기준(openapi.koreainvestment.com:9443)으로
   ETF 현재가/NAV/괴리율(FHPST02400000), 구성종목(FHKST121600C0), 일봉/주봉(FHKST03010100)을 조회합니다.
"""

from __future__ import annotations

import datetime as dt
import json
import os
from pathlib import Path
from typing import Any

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import requests
import streamlit as st

# ---------------------------------------------------------------------------
# 1. 기본 설정 및 2027 DC 포트폴리오 정의
# ---------------------------------------------------------------------------
KIS_BASE_URL = "https://openapi.koreainvestment.com:9443"
PORTFOLIO_FILE = Path("my_dc_portfolio.json")

DEFAULT_ASSETS = [
    {"code": "360750", "name": "TIGER 미국S&P500", "type": "위험", "target_pct": 50.0, "is_etf": True, "avg_price": 24530, "qty": 0, "target_gain": 15.0, "stop_loss": 10.0},
    {"code": "232080", "name": "TIGER 코스닥150", "type": "위험", "target_pct": 10.0, "is_etf": True, "avg_price": 12525, "qty": 0, "target_gain": 12.0, "stop_loss": 9.0},
    {"code": "0072R0", "name": "TIGER KRX금현물", "type": "위험", "target_pct": 10.0, "is_etf": True, "avg_price": 10350, "qty": 0, "target_gain": 15.0, "stop_loss": 10.0},
    {"code": "BOND20Y", "name": "개인투자용 국채 (20년물)", "type": "안전", "target_pct": 10.0, "is_etf": False, "avg_price": 10000, "qty": 0, "target_gain": 0.0, "stop_loss": 0.0},
    {"code": "0238P0", "name": "TIGER 미국S&P500미국채혼합50", "type": "안전", "target_pct": 10.0, "is_etf": True, "avg_price": 9810, "qty": 0, "target_gain": 10.0, "stop_loss": 7.0},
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


# ---------------------------------------------------------------------------
# 2. 한국투자증권 KIS Open API 클라이언트
# ---------------------------------------------------------------------------
@st.cache_data(ttl=60 * 60 * 12, show_spinner=False)
def get_kis_access_token(app_key: str, app_secret: str) -> str:
    """OAuth2 접근 토큰 발급 (12시간 캐시)."""
    url = f"{KIS_BASE_URL}/oauth2/tokenP"
    payload = {
        "grant_type": "client_credentials",
        "appkey": app_key,
        "appsecret": app_secret,
    }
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
    """
    ETF/ETN 현재가 조회 (TR_ID: FHPST02400000)
    실시간 현재가, NAV(iNAV), 괴리율, 추적오차율, 거래량, 등락률 반환.
    """
    url = f"{KIS_BASE_URL}/uapi/etfetn/v1/quotations/inquire-price"
    params = {
        "FID_COND_MRKT_DIV_CODE": "J",
        "FID_INPUT_ISCD": code,
    }
    resp = requests.get(url, headers=kis_headers(token, app_key, app_secret, "FHPST02400000"), params=params, timeout=10)
    resp.raise_for_status()
    body = resp.json()
    if body.get("rt_cd") != "0":
        raise RuntimeError(body.get("msg1", "ETF 현재가 조회 실패"))
    out = body.get("output", {})

    def f_float(k: str, default: float = 0.0) -> float:
        try:
            return float(str(out.get(k, default)).replace(",", ""))
        except Exception:
            return default

    price = f_float("stck_prpr")
    nav = f_float("nav")
    # KIS 응답 필드: dprt(괴리율), trc_errt(추적오차율), prdy_ctrt(전일대비율), acml_vol(거래량)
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
        "raw": out,
    }


@st.cache_data(ttl=60, show_spinner=False)
def fetch_ohlcv(token: str, app_key: str, app_secret: str, code: str, period: str = "D", days: int = 200) -> pd.DataFrame:
    """
    국내주식/ETF 기간별 시세 조회 (TR_ID: FHKST03010100)
    period: 'D'(일봉) 또는 'W'(주봉)
    """
    url = f"{KIS_BASE_URL}/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice"
    end_dt = dt.date.today()
    start_dt = end_dt - dt.timedelta(days=days if period == "D" else days * 4)
    params = {
        "FID_COND_MRKT_DIV_CODE": "J",
        "FID_INPUT_ISCD": code,
        "FID_INPUT_DATE_1": start_dt.strftime("%Y%m%d"),
        "FID_INPUT_DATE_2": end_dt.strftime("%Y%m%d"),
        "FID_PERIOD_DIV_CODE": period,
        "FID_ORG_ADJ_PRC": "0",
    }
    resp = requests.get(url, headers=kis_headers(token, app_key, app_secret, "FHKST03010100"), params=params, timeout=10)
    resp.raise_for_status()
    body = resp.json()
    if body.get("rt_cd") != "0":
        raise RuntimeError(body.get("msg1", "차트 데이터 조회 실패"))

    rows = body.get("output2", [])
    if not rows:
        return pd.DataFrame()

    df = pd.DataFrame(rows)
    df = df[df["stck_bsop_date"].astype(str).str.len() == 8].copy()
    df["date"] = pd.to_datetime(df["stck_bsop_date"], format="%Y%m%d")
    for col, src in [("open", "stck_oprc"), ("high", "stck_hgpr"), ("low", "stck_lwpr"), ("close", "stck_clpr"), ("volume", "acml_vol")]:
        df[col] = pd.to_numeric(df[src], errors="coerce")
    df = df.dropna(subset=["close"]).sort_values("date").reset_index(drop=True)
    return df[["date", "open", "high", "low", "close", "volume"]]


@st.cache_data(ttl=300, show_spinner=False)
def fetch_etf_components(token: str, app_key: str, app_secret: str, code: str) -> pd.DataFrame:
    """ETF 구성종목 시세 조회 (TR_ID: FHKST121600C0)."""
    url = f"{KIS_BASE_URL}/uapi/etfetn/v1/quotations/inquire-component-stock-price"
    params = {
        "FID_COND_MRKT_DIV_CODE": "J",
        "FID_INPUT_ISCD": code,
        "FID_COND_SCR_DIV_CODE": "11216",
    }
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
        keep["구성종목명"] = df["hts_kor_isnm"]
    if "stck_shrn_iscd" in df.columns:
        keep["종목코드"] = df["stck_shrn_iscd"]
    if "etf_cnfg_issu_rlim" in df.columns:
        keep["비중(%)"] = pd.to_numeric(df["etf_cnfg_issu_rlim"], errors="coerce")
    if "stck_prpr" in df.columns:
        keep["현재가(원)"] = pd.to_numeric(df["stck_prpr"], errors="coerce")
    if "prdy_ctrt" in df.columns:
        keep["등락률(%)"] = pd.to_numeric(df["prdy_ctrt"], errors="coerce")
    out_df = pd.DataFrame(keep)
    if "비중(%)" in out_df.columns:
        out_df = out_df.sort_values("비중(%)", ascending=False)
    return out_df.head(15).reset_index(drop=True)


# ---------------------------------------------------------------------------
# 3. 보조지표 계산 (MA5/20/60, 볼린저밴드, RSI 14, 이격도, 구간 판독)
# ---------------------------------------------------------------------------
def add_indicators(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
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
    rs = gain / loss.replace(0, pd.NA)
    out["rsi14"] = 100 - (100 / (1 + rs))
    out["disp20"] = ((out["close"] / out["ma20"]) - 1) * 100
    return out


def judge_signal(last_row: pd.Series, disparity_nav: float) -> tuple[str, str]:
    rsi = float(last_row["rsi14"]) if pd.notna(last_row.get("rsi14")) else 50.0
    disp20 = float(last_row["disp20"]) if pd.notna(last_row.get("disp20")) else 0.0

    nav_warn = ""
    if disparity_nav >= 0.5:
        nav_warn = f" (주의: 괴리율 +{disparity_nav:.2f}% 고평가 — 지정가 대기 권장)"
    elif disparity_nav <= -0.5:
        nav_warn = f" (참고: 괴리율 {disparity_nav:.2f}% 저평가 구간)"

    if rsi <= 35 or disp20 <= -5.0:
        return "과매도 · 분할매수 구간", f"RSI {rsi:.1f}, 20일 이격도 {disp20:+.1f}%로 단기 눌림 구간입니다.{nav_warn}"
    if rsi >= 70 or disp20 >= 8.0:
        return "과열 · 부분익절 검토", f"RSI {rsi:.1f}, 20일 이격도 {disp20:+.1f}%로 단기 과열 구간입니다.{nav_warn}"
    return "중립 · 보유 / 정액적립", f"RSI {rsi:.1f}, 20일 이격도 {disp20:+.1f}%로 안정적 추세 구간입니다.{nav_warn}"


def build_candle_chart(df: pd.DataFrame, title: str, avg_price: float, target_gain: float, stop_loss: float) -> go.Figure:
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.72, 0.28], vertical_spacing=0.06)

    fig.add_trace(
        go.Candlestick(
            x=df["date"], open=df["open"], high=df["high"], low=df["low"], close=df["close"],
            name="캔들", increasing_line_color="#ef4444", decreasing_line_color="#3b82f6",
        ),
        row=1, col=1,
    )
    for col, name, color in [("ma5", "MA5", "#f59e0b"), ("ma20", "MA20", "#10b981"), ("ma60", "MA60", "#a855f7")]:
        fig.add_trace(go.Scatter(x=df["date"], y=df[col], name=name, line=dict(width=1.4, color=color)), row=1, col=1)

    fig.add_trace(go.Scatter(x=df["date"], y=df["bb_upper"], name="BB상단", line=dict(width=1, dash="dot", color="#94a3b8")), row=1, col=1)
    fig.add_trace(go.Scatter(x=df["date"], y=df["bb_lower"], name="BB하단", line=dict(width=1, dash="dot", color="#94a3b8")), row=1, col=1)

    if avg_price > 0:
        fig.add_hline(y=avg_price, line_dash="dash", line_color="#e2e8f0", annotation_text=f"평단 {avg_price:,.0f}", row=1, col=1)
        if target_gain > 0:
            tp = avg_price * (1 + target_gain / 100)
            fig.add_hline(y=tp, line_dash="dot", line_color="#22c55e", annotation_text=f"익절(+{target_gain:.0f}%) {tp:,.0f}", row=1, col=1)
        if stop_loss > 0:
            sl = avg_price * (1 - stop_loss / 100)
            fig.add_hline(y=sl, line_dash="dot", line_color="#f43f5e", annotation_text=f"손절(-{stop_loss:.0f}%) {sl:,.0f}", row=1, col=1)

    fig.add_trace(go.Scatter(x=df["date"], y=df["rsi14"], name="RSI(14)", line=dict(width=1.6, color="#818cf8")), row=2, col=1)
    fig.add_hline(y=70, line_dash="dot", line_color="#f43f5e", row=2, col=1)
    fig.add_hline(y=30, line_dash="dot", line_color="#22c55e", row=2, col=1)

    fig.update_layout(
        title=title,
        template="plotly_dark",
        height=560,
        xaxis_rangeslider_visible=False,
        margin=dict(l=12, r=12, t=42, b=12),
        legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="right", x=1),
    )
    fig.update_yaxes(title_text="가격(원)", row=1, col=1)
    fig.update_yaxes(title_text="RSI", range=[0, 100], row=2, col=1)
    return fig


# ---------------------------------------------------------------------------
# 4. Streamlit UI
# ---------------------------------------------------------------------------
st.set_page_config(page_title="2027 DC 실시간 대시보드", page_icon="📈", layout="wide")
st.title("2027 DC 퇴직연금 실시간 대시보드")
st.caption("한국투자증권 Open API 실시간 현재가 · iNAV · 괴리율 · 구성종목 · 보조지표 차트")

# 사이드바: API 키 & 내 보유 내역 편집
with st.sidebar:
    st.header("1. 한투 Open API 연결")
    default_key = st.secrets.get("KIS_APP_KEY", os.getenv("KIS_APP_KEY", "")) if hasattr(st, "secrets") else os.getenv("KIS_APP_KEY", "")
    default_secret = st.secrets.get("KIS_APP_SECRET", os.getenv("KIS_APP_SECRET", "")) if hasattr(st, "secrets") else os.getenv("KIS_APP_SECRET", "")

    app_key = st.text_input("APP KEY", value=default_key, type="password")
    app_secret = st.text_input("APP SECRET", value=default_secret, type="password")

    if st.button("실시간 시세 새로고침", use_container_width=True):
        fetch_etf_snapshot.clear()
        fetch_ohlcv.clear()
        st.rerun()

    st.divider()
    st.header("2. 내 보유 평단 · 수량")
    portfolio = load_portfolio()
    edited_rows = []
    for item in portfolio:
        with st.expander(f"{item['name']} ({item['code']})", expanded=False):
            avg = st.number_input("평단가(원)", min_value=0.0, value=float(item["avg_price"]), step=10.0, key=f"avg_{item['code']}")
            qty = st.number_input("수량(주/원)", min_value=0, value=int(item["qty"]), step=1, key=f"qty_{item['code']}")
            tg = st.number_input("익절 목표(+%)", min_value=0.0, value=float(item["target_gain"]), step=0.5, key=f"tg_{item['code']}")
            sl = st.number_input("손절 기준(-%)", min_value=0.0, value=float(item["stop_loss"]), step=0.5, key=f"sl_{item['code']}")
            updated = dict(item)
            updated.update({"avg_price": avg, "qty": qty, "target_gain": tg, "stop_loss": sl})
            edited_rows.append(updated)

    if st.button("보유 내역 저장", type="primary", use_container_width=True):
        save_portfolio(edited_rows)
        st.success("저장 완료!")
        st.rerun()

if not app_key or not app_secret:
    st.info(
        "왼쪽 사이드바에 한국투자증권 **APP KEY**와 **APP SECRET**을 입력하면 "
        "5개 TIGER ETF의 **실시간 현재가·iNAV·괴리율·구성종목·캔들차트**가 즉시 로드됩니다.\n\n"
        "• 발급 경로: 한국투자증권 홈페이지/앱 → KIS Developers → Open API 신청 (무료)"
    )
    st.stop()

# 토큰 발급
try:
    token = get_kis_access_token(app_key, app_secret)
except Exception as exc:
    st.error(f"한투 API 토큰 발급 오류: {exc}")
    st.stop()

# 실시간 ETF 스냅샷 조회
snapshots: dict[str, dict[str, Any]] = {}
for item in edited_rows:
    if item["is_etf"]:
        try:
            snapshots[item["code"]] = fetch_etf_snapshot(token, app_key, app_secret, item["code"])
        except Exception as exc:
            st.warning(f"{item['name']}({item['code']}) 조회 오류: {exc}")

# 포트폴리오 집계
summary_rows = []
total_cost = 0.0
total_val = 0.0
risky_val = 0.0
sp_val = 0.0
mix50_val = 0.0

for item in edited_rows:
    snap = snapshots.get(item["code"])
    cur_price = snap["price"] if snap else float(item["avg_price"] or 1)
    cost = item["qty"] * item["avg_price"]
    val = item["qty"] * cur_price
    pnl = val - cost
    ret_pct = (pnl / cost * 100.0) if cost > 0 else 0.0

    total_cost += cost
    total_val += val
    if item["type"] == "위험":
        risky_val += val
    if item["code"] == "360750":
        sp_val += val
    if item["code"] == "0238P0":
        mix50_val += val

    summary_rows.append({
        "종목명": item["name"],
        "코드": item["code"],
        "구분": item["type"],
        "현재가": cur_price,
        "등락률(%)": snap["change_pct"] if snap else 0.0,
        "iNAV": snap["nav"] if snap else None,
        "괴리율(%)": snap["disparity_pct"] if snap else None,
        "추적오차(%)": snap["tracking_err"] if snap else None,
        "보유수량": item["qty"],
        "평단가": item["avg_price"],
        "평가금액": val,
        "손익률(%)": ret_pct,
        "목표비중(%)": item["target_pct"],
    })

summary_df = pd.DataFrame(summary_rows)
summary_df["현재비중(%)"] = (summary_df["평가금액"] / total_val * 100.0) if total_val > 0 else 0.0
summary_df["괴리(%p)"] = summary_df["현재비중(%)"] - summary_df["목표비중(%)"]

risky_pct = (risky_val / total_val * 100.0) if total_val > 0 else 0.0
eff_sp_pct = ((sp_val + mix50_val * 0.5) / total_val * 100.0) if total_val > 0 else 0.0
total_pnl = total_val - total_cost
total_ret = (total_pnl / total_cost * 100.0) if total_cost > 0 else 0.0

# 상단 KPI
k1, k2, k3, k4 = st.columns(4)
k1.metric("총 평가금액", f"{total_val:,.0f}원", f"원금 {total_cost:,.0f}원")
k2.metric("총 평가손익", f"{total_pnl:+,.0f}원", f"{total_ret:+.2f}%")
k3.metric("위험자산 비중 (한도 70%)", f"{risky_pct:.1f}%", "한도 초과!" if risky_pct > 70 else f"여유 {max(0, total_val*0.7 - risky_val)/1e4:,.0f}만원", delta_color="inverse" if risky_pct > 70 else "normal")
k4.metric("실질 S&P500 비중", f"{eff_sp_pct:.1f}%", "채권혼합 50% 합산")

# 실시간 ETF 시세 & 괴리율 테이블
st.subheader("실시간 ETF 시세 · iNAV · 괴리율 · 비중 현황")
st.dataframe(
    summary_df.style.format({
        "현재가": "{:,.0f}",
        "등락률(%)": "{:+.2f}%",
        "iNAV": lambda v: "-" if pd.isna(v) else f"{v:,.2f}",
        "괴리율(%)": lambda v: "-" if pd.isna(v) else f"{v:+.2f}%",
        "추적오차(%)": lambda v: "-" if pd.isna(v) else f"{v:.2f}%",
        "보유수량": "{:,}",
        "평단가": "{:,.0f}",
        "평가금액": "{:,.0f}",
        "손익률(%)": "{:+.2f}%",
        "목표비중(%)": "{:.1f}%",
        "현재비중(%)": "{:.1f}%",
        "괴리(%p)": "{:+.1f}%p",
    }),
    use_container_width=True,
    hide_index=True,
)

# 종목별 차트 + 보조지표 + 손익비 + 구성종목
st.divider()
st.subheader("종목 상세 차트 · 보조지표 · 구성종목")

etf_items = [x for x in edited_rows if x["is_etf"]]
c_sel, c_per = st.columns([3, 1])
selected_label = c_sel.selectbox("분석할 ETF 선택", [f"{x['name']} ({x['code']})" for x in etf_items], index=1)
period_label = c_per.radio("봉 기준", ["일봉", "주봉"], horizontal=True)

sel_item = etf_items[[f"{x['name']} ({x['code']})" for x in etf_items].index(selected_label)]
sel_code = sel_item["code"]
sel_snap = snapshots.get(sel_code, {})

try:
    ohlcv = fetch_ohlcv(token, app_key, app_secret, sel_code, period="D" if period_label == "일봉" else "W")
    ohlcv = add_indicators(ohlcv)
except Exception as exc:
    st.error(f"차트 조회 오류: {exc}")
    ohlcv = pd.DataFrame()

if not ohlcv.empty:
    last = ohlcv.iloc[-1]
    verdict, reason = judge_signal(last, float(sel_snap.get("disparity_pct", 0.0)))

    # 손익비 계산
    cur_p = float(sel_snap.get("price", last["close"]))
    entry_p = float(sel_item["avg_price"]) if sel_item["avg_price"] > 0 else cur_p
    tp_p = entry_p * (1 + sel_item["target_gain"] / 100)
    sl_p = entry_p * (1 - sel_item["stop_loss"] / 100)
    rr = max(0.0, tp_p - cur_p) / max(1.0, cur_p - sl_p) if cur_p > sl_p else 0.0

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("구간 판독", verdict)
    m2.metric("실시간 괴리율", f"{sel_snap.get('disparity_pct', 0.0):+.2f}%", f"iNAV {sel_snap.get('nav', 0.0):,.1f}")
    m3.metric("실시간 손익비 (R:R)", f"{rr:.2f} : 1", f"목표 {tp_p:,.0f} / 손절 {sl_p:,.0f}")
    m4.metric("RSI(14) / 20일 이격", f"{last['rsi14']:.1f}" if pd.notna(last["rsi14"]) else "-", f"{last['disp20']:+.1f}%" if pd.notna(last["disp20"]) else "-")

    st.info(reason)
    fig = build_candle_chart(ohlcv, f"{sel_item['name']} ({sel_code}) — {period_label}", entry_p, sel_item["target_gain"], sel_item["stop_loss"])
    st.plotly_chart(fig, use_container_width=True)

with st.expander(f"{sel_item['name']} 실제 구성종목 Top 15 보기", expanded=True):
    comp_df = fetch_etf_components(token, app_key, app_secret, sel_code)
    if comp_df.empty:
        st.caption("구성종목 데이터가 제공되지 않는 ETF(또는 장외/선물형)입니다.")
    else:
        st.dataframe(comp_df, use_container_width=True, hide_index=True)
