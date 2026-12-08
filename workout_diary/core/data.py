"""데이터 계층: 기록 입출력, 파생 지표 계산, 분석 함수

기록은 core/storage.py를 통해 읽고 쓴다 (구글 시트 또는 로컬 CSV).
- workout_log : 날짜, 운동명, 세트, 횟수, 무게(kg), 메모
- exercises   : 운동명, 부위, 구분, 장비   (운동명으로 기록과 연결)
- running_log : 날짜, 거리(km), 시간(분:초), 메모   (러닝 기록, 근력 기록과 별도 관리)
- inbody      : 측정일, 인바디점수, 체중, 골격근량, 체지방량, 체지방률, BMI, 기초대사량 등 (인바디 측정 결과)
- settings    : weekly_goal, targets, run_weekly_km
아래 두 파일은 앱에서 수정하지 않으므로 data/ 폴더에서 바로 읽는다.
- goals.json   : 연간 목표(벤치·스쿼트 1RM, 골격근량, 인바디점수, 러닝 페이스)와 분기별 중간 목표
- plan_2027.md : 목표를 위한 운동 계획 (화면에 그대로 보여 줌)
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from html import escape

import numpy as np
import pandas as pd

from core import storage
from core.storage import DATA_DIR

GOALS_FILE = DATA_DIR / "goals.json"
PLAN_FILE = DATA_DIR / "plan_2027.md"

LOG_COLS = ["날짜", "운동명", "세트", "횟수", "무게(kg)", "메모"]
EX_COLS = ["운동명", "부위", "구분", "장비"]
RUN_COLS = ["날짜", "거리(km)", "시간", "메모"]
INBODY_COLS = ["측정일", "인바디점수", "체중(kg)", "골격근량(kg)", "체지방량(kg)", "체지방률(%)", "BMI",
               "기초대사량(kcal)", "복부지방률", "내장지방레벨", "체수분(L)", "단백질(kg)", "무기질(kg)"]
# 지표별 '좋아지는 방향' (+1: 높을수록 좋음, -1: 낮을수록 좋음, 0: 판단하지 않음)
INBODY_GOOD = {"인바디점수": 1, "체중(kg)": 0, "골격근량(kg)": 1, "체지방량(kg)": -1, "체지방률(%)": -1, "BMI": 0,
               "기초대사량(kcal)": 1, "복부지방률": -1, "내장지방레벨": -1, "체수분(L)": 1, "단백질(kg)": 1, "무기질(kg)": 1}
# 20~30대 남성 평균·기준선 (인바디 차트의 점선)
#   avg: 선 값, kind: "평균"/"기준", label: 선 이름, band: 정상 범위(선택)
#   ratio=True면 '체중 × 비율'로 측정일마다 계산 (같은 체중의 평균 남성과 비교)
INBODY_REF = {
    "인바디점수": {"avg": 70, "kind": "평균", "label": "성인 평균 70점", "src": "InBody 공식 블로그"},
    "체지방률(%)": {"avg": 22.9, "kind": "평균", "label": "20~30대 남성 평균 22.9%", "band": (10, 20),
                  "band_label": "인바디 권장 범위 10~20%", "src": "Korean J Intern Med 2015 · InBody 결과지 해석"},
    "BMI": {"avg": 24.9, "kind": "평균", "label": "20~30대 남성 평균 24.9", "band": (18.5, 22.9),
            "band_label": "정상 18.5~22.9 (대한비만학회)", "src": "Korean J Intern Med 2015 · 대한비만학회 2022"},
    "내장지방레벨": {"avg": 10, "kind": "기준", "label": "인바디 권장 10 미만", "src": "InBody 결과지 해석"},
    "복부지방률": {"avg": 0.90, "kind": "기준", "label": "WHO 남성 복부비만 기준 0.90", "src": "WHO 2008"},
    "골격근량(kg)": {"avg": 0.4353, "ratio": True, "kind": "평균", "label": "같은 체중 20~30대 평균(체중의 43.5%)",
                  "src": "Korean J Intern Med 2015"},
    "체지방량(kg)": {"avg": 0.229, "ratio": True, "kind": "평균", "label": "같은 체중 20~30대 평균(체중의 22.9%)",
                  "src": "Korean J Intern Med 2015"},
}
# 출처: 학술지(국민건강영양조사 기반 논문) · 학회 진료지침 · WHO 보고서 · 인바디 제조사 공식 자료
INBODY_REF_SRC = {
    "Korean J Intern Med 2015": "https://pmc.ncbi.nlm.nih.gov/articles/PMC4855102/",
    "대한비만학회 2022": "https://pmc.ncbi.nlm.nih.gov/articles/PMC10088549/",
    "WHO 2008": "https://www.who.int/publications/i/item/9789241501491",
    "InBody 결과지 해석": "https://au.inbody.com/result-sheet-interpretation/",
    "InBody 공식 블로그": "https://www.inbody.in/blog/?p=3884",
}
# 대한비만학회 2022 BMI 분류 (한국인 기준)
BMI_KSSO = [(18.5, "저체중"), (23.0, "정상"), (25.0, "비만 전단계"), (30.0, "1단계 비만"), (35.0, "2단계 비만"),
            (float("inf"), "3단계 비만")]


def bmi_class(v: float) -> str:
    return next(label for limit, label in BMI_KSSO if v < limit)


def inbody_ref_value(name: str, row) -> float | None:
    """측정 1회(row)에 대한 평균/기준값"""
    r = INBODY_REF.get(name)
    if not r:
        return None
    return round(r["avg"] * row["체중(kg)"], 1) if r.get("ratio") else r["avg"]


def inbody_vs_ref(ib: pd.DataFrame) -> pd.DataFrame:
    """최근 측정값 vs 20~30대 남성 평균·기준 비교표"""
    last = ib.iloc[-1]
    rows = []
    for name, r in INBODY_REF.items():
        ref, v = inbody_ref_value(name, last), last[name]
        good, diff = INBODY_GOOD.get(name, 0), v - inbody_ref_value(name, last)
        if name == "BMI":  # 근육이 많으면 높게 나오는 지표라 판정과 함께 주의 문구
            verdict = f"{bmi_class(v)} (대한비만학회)"
        elif "band" in r and good == 0:
            verdict = "정상 범위" if r["band"][0] <= v <= r["band"][1] else "범위 밖"
        elif r["kind"] == "기준":
            verdict = "기준 통과 ✅" if v < ref else "기준 초과 ⚠️"
        else:
            better = diff * good > 0
            verdict = ("평균 이상 ✅" if good > 0 else "평균보다 적음 ✅") if better else \
                      ("평균 이하" if good > 0 else "평균보다 많음")
        rows.append({"항목": name, "내 수치": v, "비교선": ref, "구분": r["kind"], "차이": round(diff, 2),
                     "판정": verdict, "출처": r["src"]})
    return pd.DataFrame(rows)


PARTS = ["가슴", "등", "하체", "어깨", "팔", "기타"]
PART_COLORS = {
    "가슴": "#4C6EF5", "등": "#12B886", "하체": "#F03E3E",
    "어깨": "#F59F00", "팔": "#7950F2", "기타": "#868E96",
}
WEEKDAYS = ["월", "화", "수", "목", "금", "토", "일"]
# 데이터 출처 구분: 이 날짜까지의 근력 기록은 실제 루틴(종목·세트·횟수·벤치/스쿼트 1RM 변화)을 바탕으로
# scripts/make_sample_data.py로 재구성한 데이터(그 외 무게·쉬는 요일은 추정), 다음 날부터는 앱에 직접 입력한 실제 기록
RECON_UNTIL = date(2026, 11, 30)


def data_source(d: date) -> str:
    return "재구성" if d <= RECON_UNTIL else "실제"
DEFAULT_SETTINGS = {"weekly_goal": 4, "targets": {}, "run_weekly_km": 10.0}
RUN_COLOR = "#F76707"


# =====================================================================
# 데이터 입출력 — 실제 저장 위치(구글 시트 / 로컬 CSV)는 core/storage.py가 결정
# =====================================================================
def _date_sorted(df: pd.DataFrame, cols: list[str], date_col: str) -> pd.DataFrame:
    """저장 직전 정리: 필요한 열만, 날짜는 'YYYY-MM-DD' 글자로, 날짜순 정렬"""
    out = df[cols].dropna(subset=[date_col]).copy()
    out[date_col] = pd.to_datetime(out[date_col]).dt.strftime("%Y-%m-%d")
    if "메모" in out.columns:
        out["메모"] = out["메모"].fillna("")
    return out.sort_values(date_col, kind="stable")


def load_exercises() -> pd.DataFrame:
    ex = storage.read_table("exercises", EX_COLS)
    return ex.dropna(subset=["운동명"]).drop_duplicates("운동명").reset_index(drop=True)


def load_raw_log() -> pd.DataFrame:
    return storage.read_table("workout_log", LOG_COLS)


def load_log() -> pd.DataFrame:
    """기록 + 운동 마스터를 합치고 파생 지표(볼륨, 추정 1RM)를 붙인 분석용 데이터"""
    return enrich(load_raw_log(), load_exercises())


def enrich(log: pd.DataFrame, ex: pd.DataFrame) -> pd.DataFrame:
    extra = ["부위", "구분", "장비", "볼륨", "추정1RM", "출처"]
    if log.empty:
        return pd.DataFrame(columns=LOG_COLS + extra)
    df = log.copy()  # 인덱스 = 저장소의 행 번호 (수정·삭제 시 사용)
    df["날짜"] = pd.to_datetime(df["날짜"]).dt.date
    df["메모"] = df["메모"].fillna("").astype(str)
    df["세트"] = pd.to_numeric(df["세트"], errors="coerce").fillna(0).astype(int)
    df["횟수"] = pd.to_numeric(df["횟수"], errors="coerce").fillna(0).astype(int)
    df["무게(kg)"] = pd.to_numeric(df["무게(kg)"], errors="coerce").fillna(0.0).astype(float)
    info = ex.set_index("운동명")
    df["부위"] = df["운동명"].map(info["부위"]).fillna("기타")
    df["구분"] = df["운동명"].map(info["구분"]).fillna("-")
    df["장비"] = df["운동명"].map(info["장비"]).fillna("-")
    df["볼륨"] = df["세트"] * df["횟수"] * df["무게(kg)"]  # 맨몸 운동은 0 (횟수로 따로 추적)
    df["추정1RM"] = estimate_1rm(df["무게(kg)"], df["횟수"])
    df["출처"] = df["날짜"].map(data_source)
    return df


def save_log(df: pd.DataFrame) -> None:
    storage.write_table("workout_log", _date_sorted(df, LOG_COLS, "날짜"), LOG_COLS)


def append_record(record: dict) -> None:
    storage.append_rows("workout_log", _date_sorted(pd.DataFrame([record]), LOG_COLS, "날짜"), LOG_COLS)


def save_exercises(ex: pd.DataFrame) -> None:
    ex = ex.dropna(subset=["운동명"])
    ex = ex[ex["운동명"].astype(str).str.strip() != ""].drop_duplicates("운동명")
    storage.write_table("exercises", ex[EX_COLS], EX_COLS)


def add_exercise(name: str, part: str, kind: str, equip: str = "-") -> None:
    ex = load_exercises()
    if name not in set(ex["운동명"]):
        storage.append_rows("exercises", pd.DataFrame([[name, part, kind, equip]], columns=EX_COLS), EX_COLS)


def load_inbody() -> pd.DataFrame:
    """인바디 측정 기록 (측정일 순)"""
    df = storage.read_table("inbody", INBODY_COLS)
    if df.empty:
        return pd.DataFrame(columns=INBODY_COLS)
    df["측정일"] = pd.to_datetime(df["측정일"]).dt.date
    for c in INBODY_COLS[1:]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df.sort_values("측정일").reset_index(drop=True)


def save_inbody(df: pd.DataFrame) -> None:
    storage.write_table("inbody", _date_sorted(df, INBODY_COLS, "측정일"), INBODY_COLS)


def inbody_periods(inbody: pd.DataFrame, log: pd.DataFrame, run: pd.DataFrame) -> pd.DataFrame:
    """인바디 측정 구간별(이전 측정 다음날 ~ 이번 측정일) 운동량과 몸 변화"""
    rows = []
    for i in range(1, len(inbody)):
        prev, cur = inbody.iloc[i - 1], inbody.iloc[i]
        start, end = prev["측정일"] + timedelta(days=1), cur["측정일"]
        g = log[(log["날짜"] >= start) & (log["날짜"] <= end)] if not log.empty else log
        r = run[(run["날짜"] >= start) & (run["날짜"] <= end)] if not run.empty else run

        def rm(name):  # 구간 마지막 시점까지의 최고 추정 1RM
            h = log[(log["운동명"] == name) & (log["날짜"] <= end)] if not log.empty else log
            return float(h["추정1RM"].max()) if not h.empty else np.nan

        rows.append({
            "구간": f"{prev['측정일']:%m/%d} → {cur['측정일']:%m/%d}",
            "기간(일)": (end - prev["측정일"]).days,
            "운동일": int(g["날짜"].nunique()) if not g.empty else 0,
            "총 볼륨(kg)": float(g["볼륨"].sum()) if not g.empty else 0.0,
            "러닝(km)": float(r["거리(km)"].sum()) if not r.empty else 0.0,
            "벤치 1RM": rm("벤치프레스"), "스쿼트 1RM": rm("스쿼트"),
            "골격근량 변화": cur["골격근량(kg)"] - prev["골격근량(kg)"],
            "체지방량 변화": cur["체지방량(kg)"] - prev["체지방량(kg)"],
            "비고": (f"운동 기록은 {log['날짜'].min():%m/%d}부터" if not log.empty and log["날짜"].min() > start
                   else ""),
        })
    return pd.DataFrame(rows)


def load_goals() -> dict:
    if not GOALS_FILE.exists():
        return {}
    return json.loads(GOALS_FILE.read_text(encoding="utf-8"))


def load_plan() -> str:
    return PLAN_FILE.read_text(encoding="utf-8") if PLAN_FILE.exists() else ""


def goal_status(goals: dict, log: pd.DataFrame, inbody: pd.DataFrame, run: pd.DataFrame | None = None) -> pd.DataFrame:
    """목표별 현재값·달성률·남은 양·남은 기간에 필요한 월 변화량
    kind: exercise(추정 1RM 최고값) · inbody(최근 측정값) · run(거리 구간 최고 페이스, 초/km — 낮을수록 좋음)"""
    rows = []
    year = int(goals.get("year", date.today().year + 1))
    end = date(year, 12, 31)
    months_left = max(1, round((end - date.today()).days / 30.4))
    for g in goals.get("goals", []):
        if g["kind"] == "exercise":
            h = log[log["운동명"] == g["key"]] if not log.empty else log
            current = float(h["추정1RM"].max()) if not h.empty else np.nan
            when = h.loc[h["추정1RM"].idxmax(), "날짜"] if not h.empty else None
        elif g["kind"] == "run":
            h = run[run["구간"] == g["key"]].dropna(subset=["페이스초"]) if run is not None and not run.empty else None
            current = float(h["페이스초"].min()) if h is not None and not h.empty else np.nan
            when = h.loc[h["페이스초"].idxmin(), "날짜"] if h is not None and not h.empty else None
        else:
            current = float(inbody.iloc[-1][g["key"]]) if not inbody.empty else np.nan
            when = inbody.iloc[-1]["측정일"] if not inbody.empty else None
        base, target = float(g["baseline"]), float(g["target"])
        span = target - base  # 페이스처럼 낮을수록 좋은 목표는 음수
        progress = 0.0 if pd.isna(current) or span == 0 else min(1.0, max(0.0, (current - base) / span))
        left = np.nan if pd.isna(current) else max(0.0, (target - current) * (1 if span >= 0 else -1))
        # 목표 대비 현재 수준 (출발점과 무관): 95kg / 120kg = 79%. 페이스는 낮을수록 좋아 목표 ÷ 현재
        if pd.isna(current) or current <= 0:
            level = 0.0
        else:
            level = min(1.0, current / target if span >= 0 else target / current)
        rows.append({"목표": g["name"], "종류": g["kind"], "단위": g["unit"], "시작": base, "현재": current,
                     "목표값": target, "달성률": progress, "목표대비": level, "남은 양": left,
                     "월 필요량": left / months_left,
                     "기준일": when, "남은 개월": months_left})
    return pd.DataFrame(rows)


def lift_gain(log: pd.DataFrame, name: str) -> tuple[float, float] | None:
    """운동 기록을 시작한 첫날의 추정 1RM과 지금까지의 최고 추정 1RM (기록이 2일 미만이면 None)"""
    if log.empty:
        return None
    s = session_max(log[log["운동명"] == name]).sort_values("날짜")
    if len(s) < 2:
        return None
    return float(s["추정1RM"].iloc[0]), float(s["추정1RM"].max())


def forecast_lift(log: pd.DataFrame, name: str, target: float, weeks: int = 8) -> dict | None:
    """최근 N주 '주별 최고 추정 1RM'에 직선 회귀(최소제곱법)를 적용해 목표 도달 시점을 예측한다.
    - 기울기(slope): 한 주에 오르는 1RM(kg), R²: 직선이 기록을 얼마나 잘 설명하는지(1에 가까울수록 잘 맞음)
    - 시작점은 지금까지의 최고 1RM, 그 뒤로 같은 속도로 오른다고 가정 (실제로는 무거울수록 느려질 수 있음)
    기록이 4주 미만이면 None"""
    h = log[log["운동명"] == name] if not log.empty else log
    w = _weekly_1rm(h)
    if w.empty:
        return None
    recent = w[w["주차"] >= w["주차"].max() - timedelta(weeks=weeks - 1)]
    if len(recent) < 4:
        return None
    slope, intercept, r2 = _fit(recent)
    current, last_day = float(h["추정1RM"].max()), h["날짜"].max()
    out = {"slope": float(slope), "r2": r2, "weeks": weeks, "current": current, "from": last_day,
           "target": float(target), "reached": current >= target, "eta": None,
           "recon": recent["주차"].min() <= RECON_UNTIL}  # 예측에 재구성 데이터가 섞였는지
    if not out["reached"] and slope > 0.05:  # 거의 안 오르면 예측하지 않는다
        out["eta"] = last_day + timedelta(days=round((target - current) / slope * 7))
    return out


def _weekly_1rm(h: pd.DataFrame) -> pd.DataFrame:
    """한 운동의 주(월요일 시작)별 최고 추정 1RM"""
    if h.empty:
        return pd.DataFrame(columns=["주차", "추정1RM"])
    s = session_max(h)
    s["주차"] = s["날짜"].map(week_start)
    return s.groupby("주차", as_index=False)["추정1RM"].max().sort_values("주차").reset_index(drop=True)


def _fit(w: pd.DataFrame) -> tuple[float, float, float]:
    """주차(x, 첫 주 = 0) → 1RM(y) 직선 회귀: 기울기, 절편, R²"""
    x = np.array([(d - w["주차"].iloc[0]).days / 7 for d in w["주차"]], dtype=float)
    y = w["추정1RM"].to_numpy(dtype=float)
    slope, intercept = np.polyfit(x, y, 1)
    resid = y - (slope * x + intercept)
    r2 = float(1 - (resid ** 2).sum() / ((y - y.mean()) ** 2).sum()) if y.var() > 0 else 0.0
    return float(slope), float(intercept), r2


def backtest_lift(log: pd.DataFrame, name: str, holdout: int = 4, weeks: int = 8) -> dict | None:
    """예측 방법 검증(백테스트): 마지막 holdout주를 '모르는 척' 가리고, 그 전 weeks주로 같은 방법의 직선을 그려
    가린 주의 1RM을 예측한 뒤 실제 기록과 비교한다.
    - MAE(평균 절대 오차): 예측이 평균 몇 kg 빗나갔는지
    - MAPE(평균 절대 백분율 오차): 실제 값 대비 몇 % 빗나갔는지"""
    h = log[log["운동명"] == name] if not log.empty else log
    w = _weekly_1rm(h)
    if len(w) < holdout + 4:
        return None
    cut = w["주차"].max() - timedelta(weeks=holdout - 1)  # 이 주부터 가린다
    train, test = w[w["주차"] < cut], w[w["주차"] >= cut]
    train = train[train["주차"] >= train["주차"].max() - timedelta(weeks=weeks - 1)]
    if len(train) < 4 or test.empty:
        return None
    slope, intercept, r2 = _fit(train)
    x0 = train["주차"].iloc[0]
    test = test.copy()
    test["예측"] = [round(slope * (d - x0).days / 7 + intercept, 1) for d in test["주차"]]
    test = test.rename(columns={"추정1RM": "실제"})
    test["오차"] = (test["예측"] - test["실제"]).round(1)
    real = h.loc[h["날짜"] > RECON_UNTIL, "날짜"]  # 그 주에 앱으로 입력한 실제 기록이 하나라도 있으면 '실제'
    test["출처"] = test["주차"].map(
        lambda d: "실제" if ((real >= d) & (real <= d + timedelta(days=6))).any() else "재구성")
    return {"table": test[["주차", "실제", "예측", "오차", "출처"]].reset_index(drop=True),
            "mae": float(test["오차"].abs().mean()),
            "mape": float((test["오차"].abs() / test["실제"]).mean() * 100),
            "train_from": train["주차"].min(), "train_to": train["주차"].max() + timedelta(days=6),
            "slope": slope, "r2": r2, "holdout": holdout, "weeks": len(train)}


def check_lift(hist: pd.DataFrame, weight: float, reps: int) -> str | None:
    """입력값이 지금까지 기록과 비교해 지나치게 크면 확인 문구를 돌려준다 (오타 방지)"""
    if hist.empty:
        return f"처음 기록하는 운동인데 **{weight:g}kg**예요. 단위(kg)와 숫자를 확인해 주세요." if weight > 250 else None
    if is_bodyweight(hist) and weight == 0:
        best = int(hist["횟수"].max())
        if reps > best * 1.5 and reps - best >= 5:
            return f"지금까지 최고 **{best}회**인데 **{reps}회**를 입력했어요. 숫자가 맞는지 확인해 주세요."
        return None
    best = float(hist["무게(kg)"].max())
    if best > 0 and weight > best * 1.15 and weight - best >= 5:
        return (f"지금까지 최고 무게 **{best:g}kg**보다 **{(weight / best - 1) * 100:.0f}%** 무거운 "
                f"**{weight:g}kg**를 입력했어요. 오타가 아닌지 확인해 주세요.")
    return None


def check_run(run: pd.DataFrame, km: float, seconds: float) -> str | None:
    """러닝 페이스가 사람이 내기 어려운 값이거나 최고 기록보다 지나치게 빠르면 확인 문구"""
    if not km or not seconds:
        return None
    pace = seconds / km
    if pace < 150:
        return f"페이스 **{fmt_pace(pace)}/km**는 세계 기록보다 빨라요. 시간(분·초)을 확인해 주세요."
    if pace > 15 * 60:
        return f"페이스 **{fmt_pace(pace)}/km**는 걷기보다 느려요. 거리와 시간을 확인해 주세요."
    d = run.dropna(subset=["페이스초"]) if not run.empty else run
    d = d[d["구간"] == dist_group(km)] if not d.empty else d
    if not d.empty:
        best = float(d["페이스초"].min())
        if pace < best * 0.92:
            return (f"{dist_group(km)} 최고 페이스 **{fmt_pace(best)}**보다 **{best - pace:.0f}초** 빨라요. "
                    f"한 번에 이만큼 빨라지기는 어려우니 시간을 다시 확인해 주세요.")
    return None


def load_settings() -> dict:
    return {**DEFAULT_SETTINGS, **storage.read_settings()}


def save_settings(settings: dict) -> None:
    storage.write_settings(settings)


# =====================================================================
# 러닝 기록 (거리·시간 → 페이스·속도 계산)
# =====================================================================
def parse_time(text) -> float:
    """'27:45' 또는 '1:02:10' → 초. 잘못된 값은 NaN"""
    try:
        parts = [float(p) for p in str(text).strip().split(":")]
    except ValueError:
        return float("nan")
    if not parts or len(parts) > 3 or any(p < 0 for p in parts):
        return float("nan")
    sec = 0.0
    for p in parts:
        sec = sec * 60 + p
    return sec


def fmt_duration(sec: float) -> str:
    """초 → 'mm:ss' (1시간 이상이면 'h:mm:ss')"""
    if sec is None or pd.isna(sec):
        return "-"
    sec = int(round(sec))
    h, m, s = sec // 3600, sec % 3600 // 60, sec % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def fmt_pace(sec_per_km: float) -> str:
    """초/km → 5'12\" 형식"""
    if sec_per_km is None or pd.isna(sec_per_km):
        return "-"
    sec = int(round(sec_per_km))
    return f"{sec // 60}'{sec % 60:02d}\""


def dist_group(km: float) -> str:
    """거리 구간: 2.5~4km → 3km, 4km 이상 → 5km, 그 외 → 기타 (GPS 오차로 3.08km 등이 나와도 같은 구간)"""
    if 2.5 <= km < 4:
        return "3km"
    if km >= 4:
        return "5km"
    return "기타"


def load_raw_run() -> pd.DataFrame:
    return storage.read_table("running_log", RUN_COLS)


def load_run() -> pd.DataFrame:
    """러닝 기록 + 파생 지표(초, 페이스, 속도)"""
    return enrich_run(load_raw_run())


def enrich_run(raw: pd.DataFrame) -> pd.DataFrame:
    extra = ["구간", "초", "페이스초", "페이스", "속도"]
    if raw.empty:
        return pd.DataFrame(columns=RUN_COLS + extra)
    df = raw.copy()
    df["날짜"] = pd.to_datetime(df["날짜"]).dt.date
    df["메모"] = df["메모"].fillna("").astype(str)
    df["거리(km)"] = pd.to_numeric(df["거리(km)"], errors="coerce").fillna(0.0).astype(float)
    df["시간"] = df["시간"].fillna("").astype(str)
    df["구간"] = df["거리(km)"].map(dist_group)
    df["초"] = df["시간"].map(parse_time)
    ok = (df["거리(km)"] > 0) & (df["초"] > 0)
    df["페이스초"] = np.where(ok, df["초"] / df["거리(km)"].where(ok, 1), np.nan)
    df["페이스"] = df["페이스초"].map(fmt_pace)
    df["속도"] = np.where(ok, np.round(df["거리(km)"] / (df["초"].where(ok, 1) / 3600), 1), np.nan)
    return df


def save_run(df: pd.DataFrame) -> None:
    storage.write_table("running_log", _date_sorted(df, RUN_COLS, "날짜"), RUN_COLS)


def append_run(record: dict) -> None:
    storage.append_rows("running_log", _date_sorted(pd.DataFrame([record]), RUN_COLS, "날짜"), RUN_COLS)


def run_weekly(run: pd.DataFrame) -> pd.DataFrame:
    """주(월요일 시작)별 러닝 횟수·거리·평균 페이스. 안 뛴 주도 0으로 채운다."""
    cols = ["주차", "횟수", "거리", "평균페이스초"]
    if run.empty:
        return pd.DataFrame(columns=cols)
    d = run.dropna(subset=["페이스초"]).copy()
    if d.empty:
        return pd.DataFrame(columns=cols)
    d["주차"] = d["날짜"].map(week_start)
    w = d.groupby("주차").agg(횟수=("날짜", "count"), 거리=("거리(km)", "sum"), 초=("초", "sum"))
    w["평균페이스초"] = w["초"] / w["거리"]
    weeks = pd.date_range(min(w.index), week_start(date.today()), freq="7D").date
    w = w.reindex(weeks).rename_axis("주차").reset_index()
    w[["횟수", "거리"]] = w[["횟수", "거리"]].fillna(0)
    return w[cols]


def run_bests(run: pd.DataFrame) -> pd.DataFrame:
    """거리 구간별 최고 기록(가장 빠른 페이스)과 가장 느린 기록"""
    cols = ["구간", "거리(km)", "최고 기록", "페이스", "달성일", "가장 느린 페이스", "횟수"]
    d = run.dropna(subset=["페이스초"])
    if d.empty:
        return pd.DataFrame(columns=cols)
    g = d.groupby("구간")["페이스초"]
    best = d.loc[g.idxmin(), ["구간", "거리(km)", "초", "페이스", "날짜"]].copy()
    best["최고 기록"] = best["초"].map(fmt_duration)
    best["가장 느린 페이스"] = best["구간"].map(g.max().map(fmt_pace))
    best["횟수"] = best["구간"].map(d.groupby("구간").size())
    order = {"3km": 0, "5km": 1, "기타": 2}
    best = best.rename(columns={"날짜": "달성일"}).sort_values("구간", key=lambda c: c.map(order))
    return best[cols]


# =====================================================================
# 계산 함수
# =====================================================================
def estimate_1rm(weight, reps):
    """Epley 공식: 1RM = 무게 × (1 + 횟수/30). 1회 수행이면 그 무게가 곧 1RM"""
    weight = np.asarray(weight, dtype=float)
    reps = np.asarray(reps, dtype=float)
    return np.round(np.where(reps <= 1, weight, weight * (1 + reps / 30)), 1)


def week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())


def filter_period(df: pd.DataFrame, weeks: int | None) -> pd.DataFrame:
    if df.empty or weeks is None:
        return df
    since = week_start(date.today()) - timedelta(weeks=weeks - 1)
    return df[df["날짜"] >= since]


def filter_days(df: pd.DataFrame, days: int, end: date | None = None) -> pd.DataFrame:
    """end(기본 오늘)를 포함한 최근 N일 기록"""
    if df.empty:
        return df
    end = end or date.today()
    start = end - timedelta(days=days - 1)
    return df[(df["날짜"] >= start) & (df["날짜"] <= end)]


def daily_frame(df: pd.DataFrame, run: pd.DataFrame, days: int = 7) -> pd.DataFrame:
    """최근 N일 일별 요약 (쉰 날 포함): 날짜, 요일, 부위, 운동 수, 세트, 볼륨, 러닝 거리"""
    end = date.today()
    rows = []
    for i in range(days):
        d = end - timedelta(days=days - 1 - i)
        g = df[df["날짜"] == d] if not df.empty else df
        r = run[run["날짜"] == d] if not run.empty else run
        rows.append({
            "날짜": d, "표시": f"{d:%m/%d}({WEEKDAYS[d.weekday()]})",
            "부위": (" · ".join(dict.fromkeys(g["부위"])) if not g.empty
                     else "러닝만" if not r.empty else "기록 전" if d == end else "휴식"),
            "운동 수": int(g["운동명"].nunique()) if not g.empty else 0,
            "세트": int(g["세트"].sum()) if not g.empty else 0,
            "볼륨": float(g["볼륨"].sum()) if not g.empty else 0.0,
            "러닝(km)": float(r["거리(km)"].sum()) if not r.empty else 0.0,
        })
    return pd.DataFrame(rows)


def weekly_summary(df: pd.DataFrame) -> pd.DataFrame:
    """주(월요일 시작)별 운동일수·볼륨. 운동하지 않은 주도 0으로 채운다."""
    if df.empty:
        return pd.DataFrame(columns=["주차", "운동일수", "볼륨"])
    days = df.groupby("날짜")["볼륨"].sum().reset_index()
    days["주차"] = days["날짜"].map(week_start)
    w = days.groupby("주차").agg(운동일수=("날짜", "nunique"), 볼륨=("볼륨", "sum"))
    weeks = pd.date_range(min(w.index), week_start(date.today()), freq="7D").date
    return w.reindex(weeks, fill_value=0).rename_axis("주차").reset_index()


def volume_until(df: pd.DataFrame, start: date, end: date) -> float:
    """start~end(포함) 기간의 총 볼륨"""
    if df.empty:
        return 0.0
    return float(df.loc[(df["날짜"] >= start) & (df["날짜"] <= end), "볼륨"].sum())


def goal_streak(weekly: pd.DataFrame, goal: int) -> int:
    """주간 목표를 연속으로 달성한 주 수 (진행 중인 이번 주는 달성했을 때만 포함)"""
    streak = 0
    rows = weekly.sort_values("주차", ascending=False).reset_index(drop=True)
    for i, row in rows.iterrows():
        if row["운동일수"] >= goal:
            streak += 1
        elif i == 0 and row["주차"] == week_start(date.today()):
            continue  # 이번 주는 아직 진행 중
        else:
            break
    return streak


def is_bodyweight(rows: pd.DataFrame) -> bool:
    """무게 없이(0kg) 기록된 맨몸 운동인지"""
    return not rows.empty and float(rows["무게(kg)"].max()) == 0.0


def session_max(df: pd.DataFrame) -> pd.DataFrame:
    """운동명·날짜별 최고 무게, 최고 추정 1RM, 최고 횟수"""
    s = (df.groupby(["운동명", "날짜"], as_index=False)
           .agg(부위=("부위", "first"), 최고무게=("무게(kg)", "max"), 추정1RM=("추정1RM", "max"),
                최고횟수=("횟수", "max"), 총세트=("세트", "sum"), 볼륨=("볼륨", "sum")))
    bw = s.groupby("운동명")["최고무게"].transform("max") == 0
    s["맨몸"] = bw
    s["기록값"] = np.where(bw, s["최고횟수"], s["최고무게"])  # 성장 판단 기준: 무게, 맨몸이면 횟수
    return s


def fmt_record(value: float, bodyweight: bool) -> str:
    return f"{value:g}회" if bodyweight else f"{value:g} kg"


def pr_events(df: pd.DataFrame) -> pd.DataFrame:
    """최고 무게(PR)를 갱신한 순간들"""
    cols = ["날짜", "부위", "운동명", "이전", "신기록", "향상"]
    if df.empty:
        return pd.DataFrame(columns=cols)
    s = session_max(df).sort_values(["운동명", "날짜"])
    s["이전최고"] = s.groupby("운동명")["기록값"].transform(lambda x: x.cummax().shift())
    ev = s[s["이전최고"].notna() & (s["기록값"] > s["이전최고"])].copy()
    if ev.empty:
        return pd.DataFrame(columns=cols)
    ev["이전"] = [fmt_record(v, b) for v, b in zip(ev["이전최고"], ev["맨몸"])]
    ev["신기록"] = [fmt_record(v, b) for v, b in zip(ev["기록값"], ev["맨몸"])]
    ev["향상"] = ["+" + fmt_record(n - p, b) for n, p, b in zip(ev["기록값"], ev["이전최고"], ev["맨몸"])]
    return ev.sort_values("날짜", ascending=False)[cols]


def personal_records(df: pd.DataFrame, targets: dict | None = None) -> pd.DataFrame:
    """운동별 최고 기록표 (+ 목표 달성률)"""
    if df.empty:
        return pd.DataFrame()
    bw = df.groupby("운동명")["무게(kg)"].transform("max") == 0
    key = np.where(bw, df["횟수"], df["무게(kg)"])  # 맨몸 운동은 최고 횟수 기준
    idx = pd.Series(key, index=df.index).groupby(df["운동명"]).idxmax()
    best = df.loc[idx, ["부위", "운동명", "장비", "무게(kg)", "횟수", "날짜"]]
    best = best.rename(columns={"무게(kg)": "최고무게", "날짜": "달성일"})
    best["최고기록"] = [fmt_record(r, True) if w == 0 else f"{w:g} kg × {r}회"
                        for w, r in zip(best["최고무게"], best["횟수"])]
    best["최고추정1RM"] = best["운동명"].map(df.groupby("운동명")["추정1RM"].max()).replace(0, np.nan)
    best["운동횟수"] = best["운동명"].map(df.groupby("운동명")["날짜"].nunique())
    targets = targets or {}
    best["목표무게"] = best["운동명"].map(targets)
    best["달성률"] = (best["최고무게"] / best["목표무게"]).clip(upper=1.0)
    order = {p: i for i, p in enumerate(PARTS)}
    return best.sort_values(["부위", "최고무게"], key=lambda c: c.map(order) if c.name == "부위" else -c)


def heatmap_frame(df: pd.DataFrame, weeks: int = 16) -> pd.DataFrame:
    """최근 N주 달력 히트맵용 데이터 (차트용이라 영문 컬럼 사용)"""
    today = date.today()
    start = week_start(today) - timedelta(weeks=weeks - 1)
    vol = df.groupby("날짜")["볼륨"].sum() if not df.empty else pd.Series(dtype=float)
    parts = df.groupby("날짜")["부위"].agg(lambda s: ", ".join(dict.fromkeys(s))) if not df.empty else pd.Series(dtype=str)
    rows = []
    for i in range((today - start).days + 1):
        d = start + timedelta(days=i)
        rows.append({
            "date": d.isoformat(),
            "week": week_start(d).strftime("%m/%d"),
            "weekday": WEEKDAYS[d.weekday()],
            "volume": float(vol.get(d, 0.0)),
            "parts": parts.get(d, "휴식"),
        })
    return pd.DataFrame(rows)


def insights(df: pd.DataFrame, weekly: pd.DataFrame, goal: int) -> list[tuple[str, str]]:
    """데이터를 바탕으로 자동 생성하는 분석 코멘트 (아이콘, 문장)"""
    out: list[tuple[str, str]] = []
    if df.empty:
        return out
    today = date.today()

    # 1) 마지막 운동 이후 경과일
    gap = (today - df["날짜"].max()).days
    if gap >= 3:
        out.append(("⏰", f"마지막 운동 후 <b>{gap}일</b>이 지났어요. 가볍게라도 다시 시작해 봐요."))

    # 2) 이번 주 목표 진행 상황 + 지난주(완료된 주) 볼륨 변화
    if not weekly.empty:
        done = int(weekly.iloc[-1]["운동일수"])
        if done >= goal:
            out.append(("🎯", f"이번 주 목표 <b>{goal}일</b>을 달성했어요! 지금 페이스를 유지해요."))
        else:
            out.append(("🗓️", f"이번 주 <b>{done}일</b> 운동했어요. 목표까지 <b>{goal - done}일</b> 남았어요."))
    if len(weekly) >= 3:
        last_v, prev_v = weekly.iloc[-2]["볼륨"], weekly.iloc[-3]["볼륨"]
        if prev_v > 0:
            rate = (last_v - prev_v) / prev_v * 100
            if abs(rate) < 3:
                out.append(("➖", "지난주 총 볼륨은 그 전 주와 <b>비슷했어요</b>. 꾸준함이 유지되고 있어요."))
            else:
                icon = "📈" if rate > 0 else "📉"
                out.append((icon, f"지난주 총 볼륨은 그 전 주보다 <b>{abs(rate):.0f}%</b> {'늘었어요' if rate > 0 else '줄었어요'}."))

    # 3) 최근 4주 부위 밸런스
    recent = filter_period(df, 4)
    if not recent.empty:
        share = recent.groupby("부위")["날짜"].nunique()
        share = share.reindex([p for p in PARTS if p != "기타"], fill_value=0)
        share = share / share.sum()
        weak = share.idxmin()
        if share.min() < 0.15:
            out.append(("⚖️", f"최근 4주 <b>{escape(weak)}</b> 운동 비중이 <b>{share.min() * 100:.0f}%</b>로 낮아요. 균형을 맞춰 보세요."))

    # 4) 가장 많이 성장한 운동 (복합 운동의 추정 1RM 기준, 4회 이상 수행)
    #    가벼운 고립 운동은 2.5kg만 올라도 %가 크게 튀므로 제외
    s = session_max(df).sort_values("날짜")
    compound = set(df.loc[df["구분"] == "복합", "운동명"])
    growth = []
    for name, g in s[s["운동명"].isin(compound) & ~s["맨몸"]].groupby("운동명"):
        if len(g) >= 4:
            first, best = g["추정1RM"].iloc[:2].mean(), g["추정1RM"].iloc[-3:].mean()
            if first > 0:
                growth.append((name, (best - first) / first * 100))
    if growth:
        name, rate = max(growth, key=lambda x: x[1])
        out.append(("🚀", f"가장 많이 성장한 운동은 <b>{escape(name)}</b>! 추정 1RM이 <b>{rate:+.0f}%</b> 늘었어요."))
    bw = s[s["맨몸"]]
    for name, g in bw.groupby("운동명"):
        if len(g) >= 4:
            out.append(("🤸", f"맨몸 운동 <b>{escape(name)}</b>는 최고 <b>{int(g['최고횟수'].iloc[:2].mean())}회 → "
                              f"{int(g['최고횟수'].iloc[-3:].max())}회</b>로 늘었어요."))
            break

    # 5) 최근 PR
    ev = pr_events(df)
    recent_pr = ev[ev["날짜"] >= today - timedelta(days=14)]
    if not recent_pr.empty:
        out.append(("🏆", f"최근 2주 동안 PR을 <b>{len(recent_pr)}번</b> 갱신했어요."))

    # 6) 가장 꾸준한 요일
    wd = pd.Series([d.weekday() for d in df["날짜"].unique()]).value_counts()
    out.append(("📅", f"주로 <b>{WEEKDAYS[wd.idxmax()]}요일</b>에 운동해요."))
    return out
