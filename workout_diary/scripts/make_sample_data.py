"""내 루틴 기반 운동 기록 데이터 생성 스크립트

실제 루틴(5분할, 쉬는 날은 매주 랜덤, 운동 종목, 세트 수, 12~20회, 약 5개월)을 바탕으로
data/ 폴더에 다음 4개 파일을 만든다.
  - exercises.csv   : 운동 마스터 데이터 (운동명, 부위, 구분, 장비)
  - workout_log.csv : 운동 기록 데이터 (어제까지 최근 약 5개월, 매주 5부위 모두, 주 5~6회)
  - running_log.csv : 러닝 기록 데이터 (실제 러닝 앱 기록, 2026.10~11)
  - settings.json   : 주간 목표 운동일수, 운동별 목표 무게

※ 벤치·스쿼트 1RM과 풀업 횟수의 처음/현재 값은 실제 기록, 그 밖의 무게는 기억에 의존한 추정값이다. 실제 무게를 알게 되면 아래 ROUTINE 표의
  '시작 무게', '현재 무게' 숫자만 고치고 다시 실행하면 된다.
    python scripts/make_sample_data.py
"""
import json
import random
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

random.seed(2026)
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DATA_DIR.mkdir(exist_ok=True)

# =====================================================================
# 내 루틴 (여기 숫자만 고치면 된다)
#   (운동명, 부위, 구분, 장비, 세트, 시작값, 현재값, 방식, 세트당 증가kg)
#   방식
#     "고정"     : 모든 세트 같은 무게. 시작값/현재값 = 5개월 전/지금 무게(kg)
#     "피라미드" : 세트마다 무게를 올려 마지막(탑) 세트에 '현재값'을 든다. 값 = 탑세트 무게
#                  (예: 벤치 90kg → 60×15, 70×12, 80×8, 90×5 처럼 세트별로 1줄씩 기록)
#     "상승"     : 기구 운동. 첫 세트를 '현재값'으로 시작해 세트마다 '증가kg'씩 올린다. 값 = 첫 세트 무게
#     "맨몸"     : 무게 0, 시작값/현재값 = 5개월 전/지금 횟수
#     "1RM"      : 시작값/현재값 = 처음/지금 1RM(kg). 주마다 같은 양씩 증량 (아래 '증량 기준')
#                  세트 = 1RM의 60%×15 → 70%×12 → 80%×6 → 90%×3(탑세트), 4주마다 탑세트 대신 1RM×1 측정
#     "맨몸최대" : 무게 0, 시작값/현재값 = 처음/지금 1세트 최대 횟수. 주마다 같은 양씩 증가
#                  세트 = 최대 → 85% → 75% → 70% 횟수
#   ※ 실제 정보: 벤치 1RM 40→95kg, 스쿼트 1RM 40→120kg, 풀업 최대 7→20개, 기구 첫 세트 40~50kg
#
# 증량 기준 (1RM·맨몸최대 종목) — 주(월~일) 단위로 같은 양씩 올린다
#   첫 운동 주 = 시작값, 마지막 운동 주 = 현재값, 그 사이는 '주차 ÷ 전체 주차' 비율만큼 증가
#   벤치 1RM : 22주 동안 40→95kg  → 매주 +2.5kg
#   스쿼트 1RM: 21주 동안 40→120kg → 매주 약 +3.8kg (2.5kg 단위로 반올림 → +2.5/+5kg 번갈아)
#   풀업 최대 : 22주 동안 7→20개   → 약 1.7주마다 +1개
# =====================================================================
ROUTINE = {  # 번호 = 분할 순서 (요일은 매주 쉬는 날에 따라 달라진다)
    0: [  # 1일차 - 가슴
        ("벤치프레스", "가슴", "복합", "바벨", 4, 40, 95, "1RM", 0),
        ("체스트프레스 머신", "가슴", "복합", "머신", 2, 35, 50, "상승", 5),
        ("인클라인 벤치프레스", "가슴", "복합", "바벨", 3, 40, 60, "고정", 0),
        ("인클라인 체스트프레스 머신", "가슴", "복합", "머신", 2, 30, 45, "상승", 5),
        ("체스트 플라이", "가슴", "고립", "머신", 4, 25, 40, "상승", 5),
        ("딥스", "가슴", "복합", "맨몸", 4, 8, 15, "맨몸", 0),
    ],
    1: [  # 2일차 - 등
        ("풀업", "등", "복합", "맨몸", 4, 7, 20, "맨몸최대", 0),
        ("랫풀다운 (넓은 그립)", "등", "복합", "머신", 3, 35, 50, "상승", 5),
        ("랫풀다운 (좁은 그립)", "등", "복합", "머신", 3, 35, 50, "상승", 5),
        ("시티드 로우", "등", "복합", "머신", 3, 35, 50, "상승", 5),
        ("원암 덤벨로우", "등", "복합", "덤벨", 3, 12, 22, "고정", 0),
        ("암풀다운", "등", "고립", "케이블", 3, 15, 27.5, "고정", 0),
        ("티바로우", "등", "복합", "머신", 3, 25, 40, "상승", 5),
    ],
    2: [  # 3일차 - 어깨
        ("덤벨 숄더프레스", "어깨", "복합", "덤벨", 3, 10, 18, "고정", 0),
        ("사이드 레터럴 레이즈", "어깨", "고립", "덤벨", 4, 4, 8, "고정", 0),
        ("리버스 플라이", "어깨", "고립", "머신", 4, 25, 40, "상승", 5),
        ("케이블 프론트 레이즈", "어깨", "고립", "케이블", 3, 5, 12.5, "고정", 0),
        ("숄더프레스 머신", "어깨", "복합", "머신", 3, 30, 45, "상승", 5),
        ("케이블 익스터널 로테이션", "어깨", "고립", "케이블", 3, 2.5, 7.5, "고정", 0),
    ],
    3: [  # 4일차 - 팔
        ("이지바 컬", "팔", "고립", "바벨", 4, 15, 27.5, "고정", 0),
        ("이지바 라잉 트라이셉스 익스텐션", "팔", "고립", "바벨", 4, 15, 27.5, "고정", 0),
        ("덤벨컬", "팔", "고립", "덤벨", 3, 6, 12, "고정", 0),
        ("해머컬", "팔", "고립", "덤벨", 3, 6, 12, "고정", 0),
        ("케이블 푸시다운", "팔", "고립", "케이블", 3, 15, 27.5, "고정", 0),
        ("케이블 푸시다운 (그립 변형)", "팔", "고립", "케이블", 3, 12.5, 22.5, "고정", 0),
        ("케이블 컬", "팔", "고립", "케이블", 3, 12.5, 22.5, "고정", 0),
    ],
    4: [  # 5일차 - 하체
        ("스쿼트", "하체", "복합", "바벨", 4, 40, 120, "1RM", 0),
        ("레그프레스", "하체", "복합", "머신", 3, 35, 50, "상승", 10),
        ("레그 익스텐션", "하체", "고립", "머신", 3, 30, 45, "상승", 5),
        ("레그컬", "하체", "고립", "머신", 3, 25, 40, "상승", 5),
        ("어덕션 (안쪽 허벅지)", "하체", "고립", "머신", 2, 30, 45, "상승", 5),
        ("어브덕션 (바깥 허벅지)", "하체", "고립", "머신", 2, 30, 45, "상승", 5),
    ],
}
MONTHS = 5             # 운동 기간
REPS = (12, 20)        # 세트당 반복 횟수 범위
SPLIT = ["가슴", "등", "어깨", "팔", "하체"]  # 분할 순서 (매주 이 순서로 5부위를 모두 한다)
DAYS_PER_WEEK = (5, 6)  # 주 5~6회 운동 → 쉬는 날은 매주 1~2일, 요일은 랜덤
STEP = {"바벨": 2.5, "머신": 5, "케이블": 2.5, "덤벨": 1}
PYRAMID = [(0.67, 15), (0.78, 12), (0.89, 8), (1.00, 5)]  # (마지막 세트 대비 무게 비율, 횟수)

PLAN_BY_PART = {plan[0][1]: plan for plan in ROUTINE.values()}  # 부위 → 그날 운동 목록

# ---------------- 1) 운동 마스터 ----------------
master = [tuple(r[:4]) for day in ROUTINE.values() for r in day]
ex_df = pd.DataFrame(master, columns=["운동명", "부위", "구분", "장비"])
ex_df.to_csv(DATA_DIR / "exercises.csv", index=False, encoding="utf-8-sig")

# ---------------- 2) 운동 기록 ----------------
TODAY = date.today()
END = TODAY - timedelta(days=1)  # 오늘 운동은 직접 기록하도록 어제까지만 만든다
START = TODAY - timedelta(days=round(MONTHS * 30.4))


def progressed(start: float, now: float, progress: float, step: float) -> float:
    """시작→현재 값으로 '계단식'으로 증가 (몇 주씩 같은 무게를 유지하다 올리는 패턴)"""
    value = start + (now - start) * progress
    return max(step, round(value / step) * step)


def add(rows, day, name, sets, reps, weight, memo=""):
    rows.append({"날짜": day.isoformat(), "운동명": name, "세트": sets,
                 "횟수": max(1, reps), "무게(kg)": float(weight), "메모": memo})


def week_plan(monday: date) -> dict:
    """한 주(월~일) 계획: 쉬는 날을 랜덤으로 정하고, 남은 날에 분할 순서대로 부위를 배치한다.
    6일 운동하는 주는 5부위를 다 한 뒤 하루 더 (등·어깨·팔 중 1개 추가, 같은 부위 연속 방지)."""
    n = random.choice(DAYS_PER_WEEK)
    work_days = sorted(random.sample(range(7), n))
    parts = SPLIT + random.sample(["등", "어깨", "팔"], n - len(SPLIT))
    return {monday + timedelta(days=wd): part for wd, part in zip(work_days, parts)}


schedule = {}
monday = START - timedelta(days=START.weekday())
while monday <= END:
    schedule.update(week_plan(monday))
    monday += timedelta(days=7)

RM_SETS = [(0.60, 15), (0.70, 12), (0.80, 6), (0.90, 3)]  # (1RM 대비 무게, 횟수) — 어느 세트도 추정 1RM이 실제 1RM을 넘지 않게
MAX_SETS = [1.00, 0.85, 0.75, 0.70]                     # 1세트 최대 횟수 대비 세트별 횟수
TEST_EVERY = 4                                           # 4주마다 1RM 측정


def week_no(d: date) -> int:
    """START가 속한 주를 0주차로 하는 주차 번호"""
    return ((d - timedelta(days=d.weekday())) - (START - timedelta(days=START.weekday()))).days // 7


# 부위별 첫/마지막 운동 주차 → 그 사이를 주 단위로 균등 증량
work_days = sorted(d for d in schedule if START <= d <= END)
first_wk = {p: min(week_no(d) for d in work_days if schedule[d] == p) for p in SPLIT}
last_wk = {p: max(week_no(d) for d in work_days if schedule[d] == p) for p in SPLIT}


def week_progress(day: date, part: str) -> float:
    """증량 기준: (이번 주차 - 첫 주차) ÷ (마지막 주차 - 첫 주차)"""
    return (week_no(day) - first_wk[part]) / max(1, last_wk[part] - first_wk[part])


rows = []
span = max(1, (END - START).days - 6)  # 마지막 주에 '현재값' 도달
for day in sorted(d for d in schedule if START <= d <= END):
    plan = PLAN_BY_PART[schedule[day]]
    progress = min(1.0, (day - START).days / span)
    for name, part, kind, equip, sets, start_v, now_v, mode, inc in plan:
        jitter = random.choice([-1, 0, 0, 1])
        if mode == "1RM":
            wp = week_progress(day, part)
            one_rm = progressed(start_v, now_v, wp, STEP[equip])
            wk = week_no(day)
            test = wk == last_wk[part] or ((wk - first_wk[part]) % TEST_EVERY == 0 and last_wk[part] - wk >= 2)
            for ratio, base_reps in RM_SETS[-sets:]:
                w = max(20.0, round(one_rm * ratio / STEP[equip]) * STEP[equip])  # 빈 바벨 20kg 이상
                if ratio == RM_SETS[-1][0] and test:
                    add(rows, day, name, 1, 1, one_rm, "1RM 측정")
                elif ratio == RM_SETS[-1][0]:
                    add(rows, day, name, 1, base_reps, w, "탑세트")
                else:
                    add(rows, day, name, 1, base_reps - random.choice([0, 0, 1]), w, "빌드업")
        elif mode == "맨몸최대":
            top = int(round(start_v + (now_v - start_v) * week_progress(day, part)))
            for i, ratio in enumerate(MAX_SETS[:sets]):
                add(rows, day, name, 1, max(1, round(top * ratio)), 0, "1세트(최대)" if i == 0 else f"{i + 1}세트")
        elif mode == "맨몸":
            reps = int(round(start_v + (now_v - start_v) * progress)) + jitter
            add(rows, day, name, sets, reps, 0)
        elif mode == "피라미드":
            top = progressed(start_v, now_v, progress, STEP[equip])
            for ratio, base_reps in PYRAMID[-sets:]:
                w = max(STEP[equip], round(top * ratio / STEP[equip]) * STEP[equip])
                add(rows, day, name, 1, base_reps + jitter, w, "탑세트" if ratio == 1.0 else "빌드업")
        elif mode == "상승":
            first = progressed(start_v, now_v, progress, STEP[equip])
            for i in range(sets):  # 첫 세트 18회 안팎 → 무게가 오를수록 12회까지
                reps = round(18 - 6 * i / max(1, sets - 1)) + jitter
                add(rows, day, name, 1, reps, first + inc * i, f"{i + 1}세트")
        else:  # 고정
            weight = progressed(start_v, now_v, progress, STEP[equip])
            if random.random() < 0.15:  # 가끔 컨디션에 따라 한 단계 낮게
                weight = max(STEP[equip], weight - STEP[equip])
            add(rows, day, name, sets, random.randint(*REPS), weight)

log_df = pd.DataFrame(rows)
log_df.to_csv(DATA_DIR / "workout_log.csv", index=False, encoding="utf-8-sig")

# ---------------- 2-2) 러닝 기록 (실제 기록) ----------------
#   러닝 앱의 10~11월 기록을 옮겨 적은 값 (러닝은 2026-10-13부터 시작)
#   월간 요약과 일치: 10월 14회·39.4km·3:57:23(평균 6'01"), 11월 8회·28.0km·2:35:57(평균 5'34")
#   10/13(6'50", 가장 느림)·11/11(5'02", 가장 빠름)·11/29는 앱 상세 화면 그대로,
#   나머지는 월간 그래프의 날짜·거리를 보고 월 합계에 맞춰 시간을 나눈 값
REAL_RUNS = [  # (날짜, 거리km, 시간 분:초, 메모)
    ("2026-10-13", 3.08, "21:03", "화요일 야간 러닝 · 첫 기록 (가장 느린 페이스)"),
    ("2026-10-14", 3.1, "20:02", ""),
    ("2026-10-15", 3.1, "19:47", ""),
    ("2026-10-16", 2.0, "12:36", ""),
    ("2026-10-17", 3.3, "20:31", ""),
    ("2026-10-20", 3.0, "18:15", ""),
    ("2026-10-22", 3.0, "17:58", ""),
    ("2026-10-25", 3.0, "17:40", ""),
    ("2026-10-26", 3.0, "17:25", ""),
    ("2026-10-28", 3.0, "17:05", ""),
    ("2026-10-28", 1.9, "10:56", ""),
    ("2026-10-29", 3.0, "16:47", ""),
    ("2026-10-30", 3.0, "16:35", ""),
    ("2026-10-30", 1.92, "10:43", ""),
    ("2026-11-09", 3.0, "16:28", ""),
    ("2026-11-10", 3.0, "16:04", ""),
    ("2026-11-11", 3.0, "15:07", "수요일 오후 러닝 · 가장 빠른 페이스"),
    ("2026-11-18", 5.0, "29:47", ""),
    ("2026-11-19", 3.0, "15:46", ""),
    ("2026-11-24", 3.0, "15:28", ""),
    ("2026-11-27", 5.0, "29:19", ""),
    ("2026-11-29", 3.0, "17:58", "일요일 오후 러닝"),
]
run_df = pd.DataFrame(REAL_RUNS, columns=["날짜", "거리(km)", "시간", "메모"])
run_df.to_csv(DATA_DIR / "running_log.csv", index=False, encoding="utf-8-sig")

# ---------------- 3) 설정 ----------------
settings = {"weekly_goal": 5, "targets": {"벤치프레스": 120.0, "스쿼트": 150.0}, "run_weekly_km": 10.0}  # 2027 목표 1RM
(DATA_DIR / "settings.json").write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")

print(f"운동 {len(ex_df)}종, 기록 {len(log_df)}건, 운동일 {log_df['날짜'].nunique()}일, "
      f"러닝 {len(run_df)}회 ({START} ~ {END}) 생성 완료")
