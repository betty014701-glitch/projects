"""💪 FitLog - 나의 운동일지 (Streamlit 미니 프로젝트)

실행 방법
    pip install -r requirements.txt
    streamlit run app.py

구성
    app.py          화면(페이지) 구성
    core/storage.py 저장소 선택 (구글 시트 / 로컬 CSV)
    core/data.py    데이터 정리 · 지표 계산 · 분석
    core/charts.py  Altair 차트
    core/style.py   디자인(CSS) · UI 컴포넌트
    data/           운동 기록, 러닝 기록, 인바디 측정, 운동 마스터, 설정 파일
"""
from datetime import date, timedelta
from html import escape

import pandas as pd
import streamlit as st

from core import charts as C
from core import data as D
from core import style as S

st.set_page_config(page_title="FitLog · 나의 운동일지", page_icon="💪", layout="wide")
S.apply_style()

PERIODS = {"최근 1주": "7일", "최근 4주": 4, "최근 8주": 8, "최근 12주": 12, "전체 기간": None}


def by_period(df: pd.DataFrame, key) -> pd.DataFrame:
    """분석 기간 필터: '7일'이면 오늘 포함 최근 7일, 숫자면 최근 N주(월요일 기준)"""
    return D.filter_days(df, 7) if key == "7일" else D.filter_period(df, key)


def show_chart(chart) -> None:
    """차트를 화면 너비에 맞춰 출력 (Streamlit 버전 차이 대응)"""
    try:
        st.altair_chart(chart, width="stretch")
    except TypeError:
        st.altair_chart(chart, use_container_width=True)


LOCK_HELP = "🔒 보기 전용이에요. 왼쪽 사이드바에서 비밀번호를 입력하면 저장할 수 있어요."


def can_edit() -> bool:
    """시크릿에 비밀번호가 없으면 항상 저장 가능, 있으면 사이드바에서 잠금 해제한 경우만"""
    return D.storage.edit_password() is None or st.session_state.get("unlocked", False)


def lock_kw() -> dict:
    """저장 버튼에 붙이는 옵션: 잠겨 있으면 버튼을 끄고 이유를 툴팁으로"""
    return {} if can_edit() else {"disabled": True, "help": LOCK_HELP}


def body_visible() -> bool:
    """인바디(체중·체지방 등)는 개인 건강 정보라, 비밀번호가 설정돼 있으면 잠금을 푼 경우에만 보여 준다"""
    return can_edit()


def empty_state() -> None:
    st.info("아직 운동 기록이 없어요. 왼쪽 메뉴의 **기록 추가**에서 첫 운동을 기록해 보세요!", icon="📝")


# =====================================================================
# 1. 대시보드
# =====================================================================
def page_dashboard():
    df, settings = D.load_log(), D.load_settings()
    goal = int(settings["weekly_goal"])
    today = date.today()
    S.hero("대시보드", f"{today:%Y년 %m월 %d일} · 이번 주 운동 현황과 나의 성장을 한눈에 확인하세요.")
    if df.empty:
        return empty_state()

    weekly = D.weekly_summary(df)
    this_w = weekly.iloc[-1]
    # 진행 중인 이번 주는 '지난주 같은 요일까지'와 비교해야 공정하다
    last_same = D.volume_until(df, D.week_start(today) - timedelta(days=7), today - timedelta(days=7))
    days_same = df[(df["날짜"] >= D.week_start(today) - timedelta(days=7)) & (df["날짜"] <= today - timedelta(days=7))]
    vol_delta = f"{(this_w['볼륨'] - last_same) / last_same * 100:+.0f}% (지난주 같은 요일까지 대비)" if last_same else None
    streak = D.goal_streak(weekly, goal)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("이번 주 운동", f"{int(this_w['운동일수'])} / {goal}일",
              f"{int(this_w['운동일수']) - days_same['날짜'].nunique():+d}일 (지난주 같은 요일까지 대비)")
    c2.metric("이번 주 볼륨", f"{this_w['볼륨']:,.0f} kg", vol_delta)
    c3.metric("연속 목표 달성", f"{streak}주", help=f"주 {goal}일 이상 운동한 주가 연속된 횟수")
    S.note_metric(c4, "누적 운동일", f"{df['날짜'].nunique()}일", f"{df['날짜'].min():%Y.%m.%d}부터")

    rate = min(1.0, this_w["운동일수"] / goal)
    st.progress(rate, text=f"이번 주 목표 달성률 {rate * 100:.0f}%")
    st.write("")

    left, right = st.columns([1.75, 1], gap="large")
    with left:
        S.section("🗓️ 운동 캘린더", "최근 16주 · 색이 진할수록 볼륨이 높아요")
        show_chart(C.calendar_heatmap(D.heatmap_frame(df, 16)))
    with right:
        S.section("💡 오늘의 인사이트", "데이터 기반 자동 분석")
        S.insight_list(D.insights(df, weekly, goal) + run_insights(D.load_run(), settings, short=True))

    left, right = st.columns([1.2, 1], gap="large")
    with left:
        S.section("🏋️ 최근 운동")
        for d in sorted(df["날짜"].unique(), reverse=True)[:4]:
            day_df = df[df["날짜"] == d]
            parts = " · ".join(dict.fromkeys(day_df["부위"]))
            with st.expander(f"{d:%m/%d} ({D.WEEKDAYS[d.weekday()]})  |  {parts}  |  볼륨 {day_df['볼륨'].sum():,.0f} kg"):
                st.dataframe(day_df[["운동명", "세트", "횟수", "무게(kg)", "추정1RM", "메모"]], hide_index=True,
                             width="stretch",
                             column_config={"무게(kg)": st.column_config.NumberColumn(format="%.1f kg"),
                                            "추정1RM": st.column_config.NumberColumn("추정 1RM", format="%.1f kg")})
    with right:
        S.section("🏆 최근 PR 갱신")
        ev = D.pr_events(df).head(6)
        if ev.empty:
            st.caption("아직 갱신한 기록이 없어요.")
        else:
            st.dataframe(ev[["날짜", "운동명", "이전", "신기록", "향상"]], hide_index=True, width="stretch",
                         column_config={"날짜": st.column_config.DateColumn(format="MM/DD")})


# =====================================================================
# 2. 기록 추가
# =====================================================================
def page_record():
    S.hero("기록 추가", "오늘의 운동을 기록하면 지난 기록과 비교해 성장 여부를 바로 알려드려요.")
    if flash := st.session_state.pop("flash", None):
        st.success(flash["msg"], icon="✅")
        if flash.get("pr"):
            st.balloons()
            st.success(flash["pr"], icon="🏆")

    df, ex = D.load_log(), D.load_exercises()
    left, right = st.columns([1.15, 1], gap="large")

    with left:
        S.section("📝 운동 입력")
        with st.container(border=True):
            c1, c2 = st.columns(2)
            day = c1.date_input("날짜", value=date.today(), max_value=date.today())
            part = c2.selectbox("부위", D.PARTS)
            options = sorted(ex.loc[ex["부위"] == part, "운동명"]) + ["＋ 새 운동 추가"]
            name = st.selectbox("운동", options)
            is_new = name == "＋ 새 운동 추가"
            if is_new:
                n1, n2, n3 = st.columns([2, 1, 1])
                name = n1.text_input("새 운동 이름", placeholder="예: 힙 쓰러스트").strip()
                kind = n2.selectbox("구분", ["복합", "고립"])
                equip = n3.selectbox("장비", ["바벨", "덤벨", "머신", "케이블", "맨몸", "기타"])
            equip_now = equip if is_new else ex.set_index("운동명")["장비"].get(name, "-")
            bw_mode = equip_now == "맨몸"
            c3, c4, c5 = st.columns(3)
            sets = c3.number_input("세트", 1, 20, 1, help="피라미드·상승 세트는 세트마다 1세트씩 따로 기록하세요")
            reps = c4.number_input("횟수", 1, 100, 12)
            weight = c5.number_input("무게 (kg)", 0.0, 500.0, 0.0 if bw_mode else 40.0, step=2.5, format="%.1f",
                                     help="맨몸 운동은 0으로 두세요 (횟수로 성장을 추적해요)")
            memo = st.text_input("메모 (선택)", placeholder="컨디션, 자세, 느낀 점 등")
            est = float(D.estimate_1rm([weight], [reps])[0])
            if weight > 0:
                st.caption(f"이번 기록 → 볼륨 **{sets * reps * weight:,.0f} kg** · 추정 1RM **{est:.1f} kg**")
            else:
                st.caption(f"이번 기록 → 맨몸 **{reps}회 × {sets}세트** (총 {sets * reps}회)")
            hist = df[df["운동명"] == name] if name else df.iloc[0:0]
            warn = D.check_lift(hist, weight, reps)  # 오타로 보이는 값이면 한 번 더 확인
            confirmed = True
            if warn:
                st.warning(warn, icon="⚠️")
                confirmed = st.checkbox("입력한 값이 맞아요", key="confirm_lift")
            save = st.button("기록 저장", type="primary", width="stretch", **lock_kw())
            if not can_edit():
                st.caption(LOCK_HELP)
    with right:
        S.section("📊 이 운동의 지난 기록")
        if hist.empty:
            st.info("처음 기록하는 운동이에요. 오늘이 첫 기록이 됩니다!", icon="✨")
        else:
            bw_hist = D.is_bodyweight(hist)
            last_day = hist["날짜"].max()
            ld = hist[hist["날짜"] == last_day]
            top = ld.loc[ld["횟수"].idxmax()] if bw_hist else ld.loc[ld["무게(kg)"].idxmax()]
            sets_txt = f"{last_day:%m/%d} · 총 {ld['세트'].sum()}세트"
            if len(ld) > 1:
                sets_txt += f" · {ld['무게(kg)'].min():g}→{ld['무게(kg)'].max():g}kg"
            k1, k2 = st.columns(2)
            with k1:
                S.info_card("지난 기록 (최고 세트)",
                            f"{top['횟수']}회" if bw_hist else f"{top['무게(kg)']:g}kg × {top['횟수']}회", sets_txt)
            with k2:
                if bw_hist:
                    S.info_card("최고 횟수 (PR)", f"{hist['횟수'].max()}회", "맨몸 운동은 횟수로 기록해요")
                else:
                    S.info_card("최고 무게 (PR)", f"{hist['무게(kg)'].max():g} kg",
                                f"추정 1RM 최고 {hist['추정1RM'].max():.1f} kg")
            if bw_hist and reps > hist["횟수"].max() and not warn:
                st.success(f"지금 입력한 횟수는 PR보다 **{reps - hist['횟수'].max()}회** 많아요! 🔥")
            elif not bw_hist and weight > hist["무게(kg)"].max() and not warn:
                st.success(f"지금 입력한 무게는 PR보다 **{weight - hist['무게(kg)'].max():g}kg** 무거워요! 🔥")
            sessions = D.session_max(hist).sort_values("날짜").tail(12)
            if len(sessions) >= 2:
                show_chart(C.sparkline(sessions))

    if save:
        if not name:
            st.error("운동 이름을 입력해 주세요.")
        elif not confirmed:
            st.error("입력값을 확인한 뒤 **입력한 값이 맞아요**에 체크하고 저장해 주세요.")
        else:
            if is_new:
                D.add_exercise(name, part, kind, equip)
            D.append_record({"날짜": day.isoformat(), "운동명": name, "세트": int(sets), "횟수": int(reps),
                             "무게(kg)": float(weight), "메모": memo})
            what = f"{weight:g}kg × {reps}회" if weight > 0 else f"{reps}회"
            flash = {"msg": f"{name} {what} × {sets}세트 저장 완료!"}
            if not hist.empty and D.is_bodyweight(hist) and weight == 0 and reps > hist["횟수"].max():
                flash["pr"] = f"{name} 최고 횟수 갱신! {hist['횟수'].max()}회 → {reps}회"
            elif not hist.empty and not D.is_bodyweight(hist) and weight > hist["무게(kg)"].max():
                flash["pr"] = f"{name} 최고 기록 갱신! {hist['무게(kg)'].max():g}kg → {weight:g}kg"
            st.session_state["flash"] = flash
            st.session_state.pop("confirm_lift", None)  # 다음 입력 때 확인 체크가 남아 있지 않게
            st.rerun()

    today_df = df[df["날짜"] == date.today()]
    if not today_df.empty:
        S.section("✅ 오늘 기록한 운동", f"{len(today_df)}개 · 볼륨 {today_df['볼륨'].sum():,.0f} kg")
        st.dataframe(today_df[["부위", "운동명", "세트", "횟수", "무게(kg)", "메모"]], hide_index=True,
                     width="stretch")


# =====================================================================
# 3. 기록 관리 (조회 · 수정 · 삭제)
# =====================================================================
def page_manage():
    S.hero("기록 관리", "조건별로 기록을 검색하고, 잘못 입력한 기록은 바로 수정하거나 삭제할 수 있어요.")
    df, ex = D.load_log(), D.load_exercises()
    if df.empty:
        return empty_state()

    with st.container(border=True):
        c1, c2, c3 = st.columns([1.3, 1.2, 1])
        period = c1.date_input("기간", value=(df["날짜"].min(), df["날짜"].max()))
        parts = c2.multiselect("부위", [p for p in D.PARTS if p in set(df["부위"])], placeholder="전체")
        keyword = c3.text_input("운동명 검색", placeholder="예: 프레스")

    view = df
    if isinstance(period, (tuple, list)) and len(period) == 2:
        view = view[(view["날짜"] >= period[0]) & (view["날짜"] <= period[1])]
    if parts:
        view = view[view["부위"].isin(parts)]
    if keyword:
        view = view[view["운동명"].str.contains(keyword, case=False, regex=False)]
    view = view.sort_values("날짜", ascending=False)

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("검색된 기록", f"{len(view)}건")
    m2.metric("운동한 날", f"{view['날짜'].nunique()}일")
    m3.metric("총 세트", f"{view['세트'].sum():,}세트")
    m4.metric("총 볼륨", f"{view['볼륨'].sum():,.0f} kg")

    tab_view, tab_edit = st.tabs(["📋 조회", "✏️ 수정 · 삭제"])
    with tab_view:
        st.dataframe(
            view[["날짜", "부위", "운동명", "세트", "횟수", "무게(kg)", "볼륨", "추정1RM", "출처", "메모"]],
            hide_index=True, width="stretch", height=460,
            column_config={
                "날짜": st.column_config.DateColumn(format="YYYY-MM-DD"),
                "무게(kg)": st.column_config.NumberColumn(format="%.1f kg"),
                "볼륨": st.column_config.ProgressColumn(format="%.0f kg", min_value=0,
                                                       max_value=float(df["볼륨"].max())),
                "추정1RM": st.column_config.NumberColumn("추정 1RM", format="%.1f kg"),
                "출처": st.column_config.TextColumn(help=f"재구성 = {D.RECON_UNTIL:%Y.%m.%d}까지 실제 루틴을 바탕으로 "
                                                       "재구성한 기록(일부 무게 추정) · 실제 = 앱에 직접 입력한 기록"),
            })
        st.download_button("📥 검색 결과 CSV 다운로드",
                           view[D.LOG_COLS + ["부위", "볼륨", "추정1RM"]].to_csv(index=False).encode("utf-8-sig"),
                           file_name=f"운동기록_{date.today():%Y%m%d}.csv", mime="text/csv")
    with tab_edit:
        st.caption("셀을 더블클릭해 수정하고, 행 왼쪽을 선택한 뒤 🗑️로 삭제하세요. 맨 아래 행에서 새 기록도 추가할 수 있어요. "
                   "변경 후 반드시 **변경사항 저장**을 눌러 주세요. 저장 직전 내용은 자동으로 백업돼요.")
        edited = st.data_editor(
            view[D.LOG_COLS], num_rows="dynamic", hide_index=True, width="stretch", height=420,
            key=f"editor_{hash(tuple(view.index))}",
            column_config={
                "날짜": st.column_config.DateColumn(required=True, format="YYYY-MM-DD"),
                "운동명": st.column_config.SelectboxColumn(options=sorted(ex["운동명"]), required=True),
                "세트": st.column_config.NumberColumn(min_value=1, max_value=20, step=1, required=True),
                "횟수": st.column_config.NumberColumn(min_value=1, max_value=100, step=1, required=True),
                "무게(kg)": st.column_config.NumberColumn(min_value=0.0, max_value=500.0, step=0.5, required=True),
                "메모": st.column_config.TextColumn(),
            })
        if st.button("변경사항 저장", type="primary", **lock_kw()):
            raw = D.load_raw_log()
            kept = raw.drop(index=view.index, errors="ignore")
            new = edited.dropna(subset=["날짜", "운동명", "세트", "횟수", "무게(kg)"])
            D.save_log(pd.concat([kept, new], ignore_index=True))
            st.toast(f"저장 완료! (총 {len(kept) + len(new)}건)", icon="✅")
            st.rerun()


# =====================================================================
# 4. 통계 분석
# =====================================================================
def page_analysis():
    S.hero("통계 분석", "부위 밸런스, 1주 리포트·주간 추이, 운동별 성장, 운동 패턴을 데이터로 분석합니다.")
    df_all, settings = D.load_log(), D.load_settings()
    if df_all.empty:
        return empty_state()
    goal, targets = int(settings["weekly_goal"]), settings.get("targets", {})

    label = st.segmented_control("분석 기간", list(PERIODS), default="최근 12주") or "최근 12주"
    df = by_period(df_all, PERIODS[label])
    if df.empty:
        last = df_all["날짜"].max()
        st.info(f"**{label}** 동안 운동 기록이 없어요. 마지막 운동은 **{last:%Y.%m.%d}**({(date.today() - last).days}일 전)이에요. "
                "기간을 넓혀서 보거나, **기록 추가**에서 최근 운동을 입력해 보세요.", icon="🗓️")
        return

    one_week = PERIODS[label] == "7일"
    t1, t2, t3, t4, t5 = st.tabs(["⚖️ 부위 밸런스", "🗓️ 1주 리포트" if one_week else "📈 주간 추이",
                                  "🚀 운동별 성장", "📅 운동 패턴", "🏆 PR 기록"])

    with t1:
        c1, c2 = st.columns(2, gap="large")
        with c1:
            S.section("부위별 세트 비중")
            show_chart(C.part_donut(df))
        with c2:
            S.section("부위별 누적 볼륨")
            show_chart(C.part_volume_bar(df))
        share = df.groupby("부위")["세트"].sum()
        share = (share / share.sum()).reindex([p for p in D.PARTS if p in share.index])
        top, low = share.idxmax(), share.idxmin()
        S.insight_list([
            ("💪", f"가장 많이 훈련한 부위는 <b>{escape(top)}</b>({share[top] * 100:.0f}%)예요."),
            ("⚖️", f"가장 적게 훈련한 부위는 <b>{escape(low)}</b>({share[low] * 100:.0f}%)예요. "
                  f"5분할 기준 이상적인 비중은 부위당 약 20%예요."),
        ])

    with t2:
        if one_week:
            week_report(df_all, df, goal)
        else:
            weekly_trend(df_all, goal, PERIODS[label])

    with t3:
        counts = df_all.groupby("운동명")["날짜"].nunique().sort_values(ascending=False)
        names = list(counts.index)
        # 처음 화면은 목표가 있는 대표 운동(벤치프레스)부터 보여 준다
        first_pick = next((n for n in ["벤치프레스", *targets] if n in names), names[0])
        c1, c2 = st.columns([1, 2])
        name = c1.selectbox("운동 선택", names, index=names.index(first_pick),
                            format_func=lambda n: f"{n} ({counts[n]}회)")
        sessions = D.session_max(by_period(df_all[df_all["운동명"] == name], PERIODS[label])).sort_values("날짜")
        if sessions.empty:
            st.info("선택한 기간에 이 운동 기록이 없어요.")
        else:
            first, last = sessions.iloc[0], sessions.iloc[-1]
            target = targets.get(name)
            if bool(sessions["맨몸"].iloc[0]):
                k1, k2, k3 = st.columns(3)
                S.note_metric(k1, "처음 최고 횟수", f"{first['최고횟수']}회", f"{first['날짜']:%m/%d}")
                k2.metric("최근 최고 횟수", f"{last['최고횟수']}회", f"{last['최고횟수'] - first['최고횟수']:+d}회")
                k3.metric("최고 기록", f"{sessions['최고횟수'].max()}회")
                S.section("세트당 최고 횟수 추이", "맨몸 운동은 무게 대신 횟수로 성장을 봐요")
                show_chart(C.reps_line(sessions))
            else:
                k1, k2, k3, k4 = st.columns(4)
                S.note_metric(k1, "처음 무게", f"{first['최고무게']:g} kg", f"{first['날짜']:%m/%d}")
                k2.metric("최근 무게", f"{last['최고무게']:g} kg", f"{last['최고무게'] - first['최고무게']:+g} kg")
                k3.metric("최고 추정 1RM", f"{sessions['추정1RM'].max():.1f} kg",
                          f"{(last['추정1RM'] / first['추정1RM'] - 1) * 100:+.0f}%" if first["추정1RM"] else None)
                if target:
                    S.note_metric(k4, "목표 달성률", f"{min(1, sessions['최고무게'].max() / target) * 100:.0f}%",
                                  f"목표 {target:g} kg")
                else:
                    S.note_metric(k4, "목표", "미설정", "목표 · 설정 메뉴에서 지정")
                fc = D.forecast_lift(df_all, name, target) if target else None
                S.section("최고 무게 & 추정 1RM 추이", "추정 1RM = 무게 × (1 + 횟수 ÷ 30), Epley 공식"
                          + (" · 주황 점선 = 목표 도달 예측" if fc and fc["eta"] else ""))
                show_chart(C.growth_line(sessions, target, fc, recon_until=D.RECON_UNTIL))
                if fc:
                    st.caption(forecast_text(fc, unit="kg"))
                backtest_section(df_all, name)

    with t4:
        c1, c2 = st.columns(2, gap="large")
        with c1:
            S.section("요일별 운동 빈도")
            show_chart(C.weekday_bar(df))
        with c2:
            S.section("요일 × 부위 패턴", "칸의 숫자 = 운동 횟수")
            show_chart(C.part_weekday_heatmap(df))

    with t5:
        pr = D.personal_records(df_all, targets)
        pr["달성률"] = pr["달성률"] * 100
        st.dataframe(
            pr[["부위", "운동명", "장비", "최고기록", "최고추정1RM", "달성일", "운동횟수", "목표무게", "달성률"]],
            hide_index=True, width="stretch", height=520,
            column_config={
                "최고기록": st.column_config.TextColumn("최고 기록"),
                "최고추정1RM": st.column_config.NumberColumn("최고 추정 1RM", format="%.1f kg"),
                "달성일": st.column_config.DateColumn(format="YYYY-MM-DD"),
                "운동횟수": st.column_config.NumberColumn("수행 일수", format="%d일"),
                "목표무게": st.column_config.NumberColumn("목표", format="%.1f kg"),
                "달성률": st.column_config.ProgressColumn("목표 달성률", format="%.0f%%", min_value=0, max_value=100),
            })


def week_report(df_all: pd.DataFrame, df: pd.DataFrame, goal: int) -> None:
    """최근 1주(오늘 포함 7일) 리포트: 일별 운동·휴식·러닝, 직전 7일과 비교"""
    run_all = D.load_run()
    run = D.filter_days(run_all, 7)
    frame = D.daily_frame(df, run, 7)
    prev = D.filter_days(df_all, 7, date.today() - timedelta(days=7))
    prev_run = D.filter_days(run_all, 7, date.today() - timedelta(days=7))
    days, prev_days = df["날짜"].nunique(), prev["날짜"].nunique()
    vol, prev_vol = df["볼륨"].sum(), prev["볼륨"].sum()
    km, prev_km = run["거리(km)"].sum() if not run.empty else 0.0, prev_run["거리(km)"].sum() if not prev_run.empty else 0.0

    start = date.today() - timedelta(days=6)
    S.section("🗓️ 최근 1주 리포트", f"{start:%m/%d} ~ {date.today():%m/%d} · 직전 7일과 비교")
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("운동한 날", f"{days} / 7일", f"{days - prev_days:+d}일")
    m2.metric("총 볼륨", f"{vol:,.0f} kg", f"{(vol - prev_vol) / prev_vol * 100:+.0f}%" if prev_vol else None)
    m3.metric("총 세트", f"{int(df['세트'].sum())}세트", f"{int(df['세트'].sum() - prev['세트'].sum()):+d}세트")
    m4.metric("러닝", f"{len(run)}회 · {km:g} km", f"{km - prev_km:+.1f} km")

    c1, c2 = st.columns([1.5, 1], gap="large")
    with c1:
        S.section("일별 볼륨", "막대 색 = 부위 · 쉰 날은 '휴식'")
        show_chart(C.daily_part_bar(df, frame))
    with c2:
        S.section("일별 기록")
        st.dataframe(frame[["표시", "부위", "운동 수", "세트", "볼륨", "러닝(km)"]], hide_index=True, width="stretch",
                     column_config={"표시": st.column_config.TextColumn("날짜"),
                                    "볼륨": st.column_config.NumberColumn(format="%.0f kg"),
                                    "러닝(km)": st.column_config.NumberColumn("러닝", format="%.2f km")})

    done = [p for p in D.PARTS if p in set(df["부위"])]
    missing = [p for p in ["가슴", "등", "어깨", "팔", "하체"] if p not in done]
    rest = frame.loc[(frame["볼륨"] == 0) & (frame["날짜"] != date.today()), "표시"].tolist()
    items = [("💪", f"최근 7일 동안 <b>{days}일</b> 운동했고, 다룬 부위는 <b>{' · '.join(done) or '없음'}</b>이에요.")]
    if missing:
        items.append(("⚠️", f"아직 <b>{' · '.join(missing)}</b> 운동을 하지 않았어요. 5분할을 채우려면 남은 부위를 챙겨 보세요."))
    else:
        items.append(("✅", "5부위(가슴·등·어깨·팔·하체)를 <b>모두</b> 운동했어요."))
    if rest:
        items.append(("😴", f"근력 운동을 쉰 날: <b>{', '.join(rest)}</b>"))
    if vol > 0:
        top = frame.loc[frame["볼륨"].idxmax()]
        items.append(("🔥", f"볼륨이 가장 높았던 날은 <b>{top['표시']}</b> ({escape(top['부위'])}, <b>{top['볼륨']:,.0f}kg</b>)이에요."))
    if not run.empty:
        pace = run["초"].sum() / run["거리(km)"].sum()
        items.append(("🏃", f"러닝은 <b>{len(run)}회 · {km:g}km</b>, 평균 페이스 <b>{D.fmt_pace(pace)}</b>예요."))
    ev = D.pr_events(df_all)
    ev = ev[ev["날짜"] >= start]
    if not ev.empty:
        items.append(("🏆", f"이번 1주 동안 PR을 <b>{len(ev)}번</b> 갱신했어요: "
                            + ", ".join(f"{escape(r['운동명'])} {r['신기록']}" for _, r in ev.head(3).iterrows())))
    S.insight_list(items)


def weekly_trend(df_all: pd.DataFrame, goal: int, weeks) -> None:
    """주별 운동일수·볼륨 추이 (4주 이상 기간). 아직 끝나지 않은 이번 주는 값이 작게 나와
    그래프가 뚝 떨어져 보이므로 빼고, 다 끝난 주만 비교한다."""
    weekly = D.weekly_summary(df_all)
    weekly = weekly[weekly["주차"] < D.week_start(date.today())]
    if weeks:
        weekly = weekly.tail(weeks)
    if weekly.empty:
        st.info("아직 끝난 주가 없어요. 한 주가 지나면 주간 추이를 보여드릴게요.", icon="🗓️")
        return
    c1, c2 = st.columns(2, gap="large")
    with c1:
        S.section("주별 운동일수", f"목표 주 {goal}일 · 진행 중인 이번 주 제외")
        show_chart(C.weekly_days_bar(weekly, goal))
    with c2:
        S.section("주별 총 볼륨", "진행 중인 이번 주 제외")
        show_chart(C.weekly_volume_area(weekly))
    met = int((weekly["운동일수"] >= goal).sum())
    S.insight_list([
        ("📊", f"평균 주 <b>{weekly['운동일수'].mean():.1f}일</b> 운동했고, "
              f"{len(weekly)}주 중 <b>{met}주</b>({met / len(weekly) * 100:.0f}%) 목표를 달성했어요."),
        ("🔥", f"볼륨이 가장 높았던 주는 <b>{weekly.loc[weekly['볼륨'].idxmax(), '주차']:%m월 %d일}</b> 주 "
              f"(<b>{weekly['볼륨'].max():,.0f}kg</b>)예요."),
    ])


# =====================================================================
# 5. 러닝
# =====================================================================
def run_insights(run: pd.DataFrame, settings: dict, short: bool = False) -> list[tuple[str, str]]:
    """러닝 기록 자동 분석 코멘트"""
    out: list[tuple[str, str]] = []
    if run.empty:
        return out
    weekly = D.run_weekly(run)
    goal_km = float(settings.get("run_weekly_km") or 0)
    if not weekly.empty:
        w = weekly.iloc[-1]
        msg = f"이번 주 러닝 <b>{int(w['횟수'])}회 · {w['거리']:g}km</b>"
        if goal_km:
            left = goal_km - w["거리"]
            msg += f" (목표 {goal_km:g}km까지 <b>{left:g}km</b>)" if left > 0 else f" — 목표 {goal_km:g}km 달성!"
        out.append(("🏃", msg))
    d = run.dropna(subset=["페이스초"]).sort_values("날짜")
    for grp, g in d.groupby("구간"):
        if grp != "기타" and len(g) >= 6:
            first, last = g["페이스초"].head(3).mean(), g["페이스초"].tail(3).mean()
            diff = first - last
            if abs(diff) >= 3:
                word = "빨라졌어요" if diff > 0 else "느려졌어요"
                out.append(("⏱️", f"{grp} 평균 페이스가 처음 3회 <b>{D.fmt_pace(first)}</b> → 최근 3회 "
                                  f"<b>{D.fmt_pace(last)}</b>로 <b>{abs(diff):.0f}초</b> {word}."))
            if short:
                break
    if not short and len(d) >= 2:
        fast, slow = d.loc[d["페이스초"].idxmin()], d.loc[d["페이스초"].idxmax()]
        out.append(("⚡", f"가장 빠른 러닝은 <b>{fast['날짜']:%m/%d} {D.fmt_pace(fast['페이스초'])}</b>, "
                          f"가장 느린 러닝은 <b>{slow['날짜']:%m/%d} {D.fmt_pace(slow['페이스초'])}</b>로 "
                          f"<b>{slow['페이스초'] - fast['페이스초']:.0f}초</b> 차이예요."))
    if not short and len(d) >= 2:
        gaps = pd.Series(sorted(d["날짜"].unique())).diff().dropna().map(lambda x: x.days)
        out.append(("📅", f"러닝 간격은 평균 <b>{gaps.mean():.1f}일</b>이에요. 근력 운동과 번갈아 꾸준히 하고 있어요."))
    return out


def page_running():
    S.hero("러닝", "거리와 시간을 기록하면 페이스를 자동으로 계산하고, 주간 거리와 페이스 변화를 보여드려요.",
           eyebrow="MY RUNNING LOG")
    if flash := st.session_state.pop("run_flash", None):
        st.success(flash["msg"], icon="✅")
        if flash.get("pr"):
            st.balloons()
            st.success(flash["pr"], icon="🏆")

    run, settings = D.load_run(), D.load_settings()
    goal_km = float(settings.get("run_weekly_km") or 0)
    weekly = D.run_weekly(run)
    bests = D.run_bests(run)

    c1, c2, c3, c4 = st.columns(4)
    if not weekly.empty:
        w = weekly.iloc[-1]
        S.note_metric(c1, "이번 주 러닝", f"{int(w['횟수'])}회", f"누적 {len(run)}회")
        S.note_metric(c2, "이번 주 거리", f"{w['거리']:g} km", f"목표 {goal_km:g} km" if goal_km else None)
    else:
        c1.metric("이번 주 러닝", "0회")
        c2.metric("이번 주 거리", "0 km")
    for col, grp in ((c3, "3km"), (c4, "5km")):
        b = bests[bests["구간"] == grp]
        if b.empty:
            col.metric(f"{grp} 최고 기록", "-")
        else:
            S.note_metric(col, f"{grp} 최고 기록", b.iloc[0]["최고 기록"],
                          f"페이스 {b.iloc[0]['페이스']} · {b.iloc[0]['달성일']:%m/%d}")
    if goal_km and not weekly.empty:
        rate = min(1.0, float(weekly.iloc[-1]["거리"]) / goal_km)
        st.progress(rate, text=f"이번 주 러닝 목표 달성률 {rate * 100:.0f}%")
    st.write("")

    left, right = st.columns([1.1, 1], gap="large")
    with left:
        S.section("📝 러닝 기록 입력")
        with st.container(border=True):
            a1, a2 = st.columns(2)
            day = a1.date_input("날짜", value=date.today(), max_value=date.today(), key="run_day")
            choice = a2.selectbox("거리", ["3km", "5km", "직접 입력"], key="run_dist")
            if choice == "직접 입력":
                km = st.number_input("거리 (km)", 0.1, 100.0, 4.0, step=0.1, key="run_km")
            else:
                km = float(choice.replace("km", ""))
            t1, t2 = st.columns(2)
            minutes = t1.number_input("시간 (분)", 0, 600, 15 if km <= 3 else 27, key="run_min")
            seconds = t2.number_input("시간 (초)", 0, 59, 30, key="run_sec")
            memo = st.text_input("메모 (선택)", placeholder="컨디션, 코스, 날씨 등", key="run_memo")
            total = minutes * 60 + seconds
            pace = total / km if km and total else float("nan")
            if total:
                st.caption(f"이번 기록 → 페이스 **{D.fmt_pace(pace)}/km** · 평균 속도 **{km / (total / 3600):.1f} km/h**")
            b = bests[bests["구간"] == D.dist_group(km)]
            best_pace = D.parse_time(b.iloc[0]["최고 기록"]) / float(b.iloc[0]["거리(km)"]) if not b.empty else None
            warn = D.check_run(run, km, total)  # 오타로 보이는 시간이면 한 번 더 확인
            confirmed = True
            if warn:
                st.warning(warn, icon="⚠️")
                confirmed = st.checkbox("입력한 값이 맞아요", key="confirm_run")
            elif total and best_pace and pace < best_pace:
                st.success(f"지금 입력한 페이스는 {D.dist_group(km)} 최고 페이스({b.iloc[0]['페이스']})보다 빨라요! 🔥")
            save = st.button("러닝 저장", type="primary", width="stretch", key="run_save", **lock_kw())
            if not can_edit():
                st.caption(LOCK_HELP)
        if save:
            if not total:
                st.error("시간을 입력해 주세요.")
            elif not confirmed:
                st.error("입력값을 확인한 뒤 **입력한 값이 맞아요**에 체크하고 저장해 주세요.")
            else:
                D.append_run({"날짜": day.isoformat(), "거리(km)": float(km),
                              "시간": D.fmt_duration(total), "메모": memo})
                flash = {"msg": f"{km:g}km {D.fmt_duration(total)} (페이스 {D.fmt_pace(pace)}) 저장 완료!"}
                if best_pace and pace < best_pace and not warn:
                    flash["pr"] = f"{D.dist_group(km)} 최고 페이스 갱신! {b.iloc[0]['페이스']} → {D.fmt_pace(pace)}"
                st.session_state["run_flash"] = flash
                st.session_state.pop("confirm_run", None)
                st.rerun()
    with right:
        S.section("💡 러닝 인사이트")
        S.insight_list(run_insights(run, settings))
        S.section("🏃 최근 러닝")
        if run.empty:
            st.info("아직 러닝 기록이 없어요. 왼쪽에서 첫 기록을 남겨 보세요!", icon="🏃")
        else:
            recent = run.sort_values("날짜", ascending=False).head(6)
            st.dataframe(recent[["날짜", "거리(km)", "시간", "페이스", "속도", "메모"]], hide_index=True, width="stretch",
                         column_config={"날짜": st.column_config.DateColumn(format="MM/DD"),
                                        "거리(km)": st.column_config.NumberColumn("거리", format="%.2f km"),
                                        "페이스": st.column_config.TextColumn("페이스(/km)"),
                                        "속도": st.column_config.NumberColumn("속도", format="%.1f km/h")})

    if run.empty:
        return
    st.write("")
    tab1, tab2, tab3 = st.tabs(["📈 페이스 추이", "📊 주간 거리", "✏️ 기록 관리"])
    with tab1:
        S.section("거리별 페이스 변화", "위로 갈수록 빠른 기록 · 점 = 각 러닝, 선 = 최근 5회 평균")
        show_chart(C.run_pace_line(run))
        st.dataframe(bests, hide_index=True, width="stretch",
                     column_config={"거리(km)": st.column_config.NumberColumn("최고 기록 거리", format="%.2f km"),
                                    "페이스": st.column_config.TextColumn("최고 페이스(/km)"),
                                    "달성일": st.column_config.DateColumn(format="YYYY-MM-DD"),
                                    "횟수": st.column_config.NumberColumn("달린 횟수", format="%d회")})
    with tab2:
        S.section("주별 러닝 거리", f"목표 주 {goal_km:g}km" if goal_km else "")
        show_chart(C.run_weekly_bar(weekly.tail(16), goal_km))
        m1, m2, m3 = st.columns(3)
        m1.metric("총 거리", f"{run['거리(km)'].sum():,.0f} km")
        m2.metric("주 평균", f"{weekly['횟수'].mean():.1f}회 · {weekly['거리'].mean():.1f} km")
        m3.metric("평균 페이스", D.fmt_pace(run["초"].sum() / run["거리(km)"].sum()))
    with tab3:
        st.caption("셀을 더블클릭해 수정하고, 행을 선택해 🗑️로 삭제하세요. 시간은 '분:초'(예: 27:45)로 입력해요. "
                   "변경 후 **변경사항 저장**을 눌러 주세요.")
        view = run.sort_values("날짜", ascending=False)
        edited = st.data_editor(
            view[D.RUN_COLS], num_rows="dynamic", hide_index=True, width="stretch", height=420,
            key=f"run_editor_{len(view)}",
            column_config={
                "날짜": st.column_config.DateColumn(required=True, format="YYYY-MM-DD"),
                "거리(km)": st.column_config.NumberColumn(min_value=0.1, max_value=100.0, step=0.1, required=True),
                "시간": st.column_config.TextColumn(required=True, help="분:초 (예: 27:45)"),
                "메모": st.column_config.TextColumn(),
            })
        if st.button("변경사항 저장", type="primary", key="run_edit_save", **lock_kw()):
            new = edited.dropna(subset=["날짜", "거리(km)", "시간"])
            bad = new[new["시간"].map(D.parse_time).isna()]
            if not bad.empty:
                st.error("시간 형식이 잘못된 행이 있어요. '분:초'(예: 27:45)로 입력해 주세요.")
            else:
                D.save_run(new)
                st.toast(f"저장 완료! (총 {len(new)}건)", icon="✅")
                st.rerun()


# =====================================================================
# 6. 인바디
# =====================================================================
def page_inbody():
    S.hero("인바디", "체성분 측정 결과로 운동의 효과를 숫자로 확인해요. 근육은 늘고, 지방은 줄었는지 한눈에 볼 수 있어요.",
           eyebrow="MY BODY COMPOSITION")
    if not body_visible():
        st.info("🔒 인바디(체중·체지방 등)는 개인 건강 정보라 **잠금을 해제했을 때만** 보여요. "
                "왼쪽 사이드바에서 비밀번호를 입력해 주세요.", icon="🔒")
        return
    ib = D.load_inbody()
    if ib.empty:
        st.info("아직 인바디 기록이 없어요. 아래 **측정 기록 관리**에서 첫 측정 결과를 입력해 보세요.", icon="📏")
    else:
        first, last = ib.iloc[0], ib.iloc[-1]
        prev = ib.iloc[-2] if len(ib) >= 2 else first
        S.section("📏 최근 측정", f"{last['측정일']:%Y.%m.%d} · 첫 측정({first['측정일']:%Y.%m.%d}) 대비 변화")

        def card(col, name, unit):
            dec = 2 if name in ("복부지방률", "무기질(kg)") else 0 if name in ("기초대사량(kcal)", "인바디점수", "내장지방레벨") else 1
            v, d = last[name], last[name] - first[name]
            good = D.INBODY_GOOD.get(name, 0)
            ref = D.inbody_ref_value(name, last)
            tip = None if ref is None else f"{D.INBODY_REF[name]['label']} → 내 수치와 차이 {v - ref:+,.{dec}f}{unit}"
            col.metric(name.split("(")[0], f"{v:,.{dec}f}{unit}", f"{d:+,.{dec}f}{unit}", help=tip,
                       delta_color="normal" if good > 0 else "inverse" if good < 0 else "off")

        c = st.columns(4)
        card(c[0], "골격근량(kg)", "kg")
        card(c[1], "체지방량(kg)", "kg")
        card(c[2], "체지방률(%)", "%")
        card(c[3], "인바디점수", "점")
        c = st.columns(4)
        card(c[0], "체중(kg)", "kg")
        card(c[1], "기초대사량(kcal)", "kcal")
        card(c[2], "내장지방레벨", "")
        card(c[3], "BMI", "")

        st.write("")
        left, right = st.columns([1.4, 1], gap="large")
        with left:
            S.section("💪 골격근량 vs 체지방량", "실선 = 내 수치, 점선 = 같은 체중의 20~30대 남성 평균")
            show_chart(C.inbody_compare(ib))
        with right:
            S.section("💡 인바디 인사이트")
            dm, df_ = last["골격근량(kg)"] - first["골격근량(kg)"], last["체지방량(kg)"] - first["체지방량(kg)"]
            dw = last["체중(kg)"] - first["체중(kg)"]
            days = (last["측정일"] - first["측정일"]).days
            items = [
                ("📅", f"{first['측정일']:%Y.%m.%d}부터 <b>{len(ib)}번</b> 측정했어요 (약 <b>{days // 30}개월</b>)."),
                ("💪", f"골격근량 <b>{first['골격근량(kg)']:g} → {last['골격근량(kg)']:g}kg</b> (<b>{dm:+.1f}kg</b>), "
                       f"체지방량 <b>{first['체지방량(kg)']:g} → {last['체지방량(kg)']:g}kg</b> (<b>{df_:+.1f}kg</b>)"),
                ("🔥", f"체지방률은 <b>{first['체지방률(%)']:g}% → {last['체지방률(%)']:g}%</b>로 "
                       f"<b>{first['체지방률(%)'] - last['체지방률(%)']:.1f}%p</b> 낮아졌어요."),
            ]
            if abs(dw) <= 2 and dm > 0 and df_ < 0:
                items.append(("⚖️", f"체중은 거의 그대로(<b>{dw:+.1f}kg</b>)인데 근육은 늘고 지방은 줄었어요. "
                                    f"<b>지방을 근육으로 바꾼 체성분 개선(바디 리컴포지션)</b>이에요."))
            items.append(("⚡", f"기초대사량이 <b>{last['기초대사량(kcal)'] - first['기초대사량(kcal)']:+.0f}kcal</b> 늘어 "
                                f"가만히 있어도 하루에 더 많은 에너지를 써요."))
            if len(ib) >= 2:
                items.append(("🆕", f"직전 측정({prev['측정일']:%m/%d}) 대비 골격근량 "
                                    f"<b>{last['골격근량(kg)'] - prev['골격근량(kg)']:+.1f}kg</b>, 체지방량 "
                                    f"<b>{last['체지방량(kg)'] - prev['체지방량(kg)']:+.1f}kg</b>"))
            S.insight_list(items)

        S.section("📊 20~30대 남성 평균과 비교", f"{last['측정일']:%Y.%m.%d} 측정 기준")
        cmp = D.inbody_vs_ref(ib)
        st.dataframe(cmp, hide_index=True, width="stretch",
                     column_config={"차이": st.column_config.NumberColumn(format="%+.2f"),
                                    "비교선": st.column_config.NumberColumn(format="%.2f"),
                                    "내 수치": st.column_config.NumberColumn(format="%.2f")})

        S.section("📈 항목별 변화", "점선 = 20~30대 남성 평균(또는 권장 기준), 연한 초록 = 좋은 쪽 / 정상 범위")
        metrics = [("인바디점수", "#4C6EF5"), ("체지방률(%)", "#F03E3E"), ("BMI", "#868E96"),
                   ("기초대사량(kcal)", "#F59F00"), ("내장지방레벨", "#E64980"), ("체수분(L)", "#228BE6"),
                   ("단백질(kg)", "#12B886"), ("무기질(kg)", "#7950F2"), ("복부지방률", "#FD7E14")]
        for i in range(0, len(metrics), 3):
            cols = st.columns(3, gap="medium")
            for col, (name, color) in zip(cols, metrics[i:i + 3]):
                with col:
                    st.markdown(f"**{name}**")
                    show_chart(C.inbody_metric(ib, name, color))
        links = " · ".join(f"[{k}]({u})" for k, u in D.INBODY_REF_SRC.items())
        st.caption("※ 평균선 출처: " + links + "  \n"
                   "골격근량·체지방량 평균은 한국 18~39세 남성 평균 비율(체중의 43.5%, 22.9%)에 내 체중을 곱한 값이에요. "
                   "기초대사량·체수분·단백질·무기질은 키에 따라 표준이 달라 믿을 만한 연령 평균이 없어 선을 넣지 않았어요.  \n"
                   "BMI는 키와 몸무게만으로 계산해 근육과 지방을 구분하지 못해요. 근육량이 많으면 체지방이 적어도 "
                   "'비만 전단계'로 나올 수 있어, 체지방률과 함께 봐야 해요.")

        if len(ib) >= 2:
            S.section("🏋️ 측정 구간별 운동량과 몸 변화", "이전 측정 다음날 ~ 이번 측정일 사이의 운동 기록")
            per = D.inbody_periods(ib, D.load_log(), D.load_run())
            st.dataframe(per, hide_index=True, width="stretch",
                         column_config={
                             "총 볼륨(kg)": st.column_config.NumberColumn(format="%.0f kg"),
                             "러닝(km)": st.column_config.NumberColumn(format="%.1f km"),
                             "벤치 1RM": st.column_config.NumberColumn("벤치 1RM(구간 끝)", format="%.1f kg"),
                             "스쿼트 1RM": st.column_config.NumberColumn("스쿼트 1RM(구간 끝)", format="%.1f kg"),
                             "골격근량 변화": st.column_config.NumberColumn(format="%+.1f kg"),
                             "체지방량 변화": st.column_config.NumberColumn(format="%+.1f kg"),
                         })
            notes = [f"※ 측정이 {len(ib)}회뿐이라 운동량과 몸 변화의 관계는 경향을 보는 참고용이에요. "
                     "함께 변했다고 해서 운동이 원인이라고 단정할 수는 없어요(상관관계 ≠ 인과관계)."]
            if (per["비고"] != "").any():
                notes.append("※ 앱의 운동 기록이 시작되기 전 기간은 운동량에 포함되지 않아요.")
            st.caption("  \n".join(notes))

    with st.expander("✏️ 측정 기록 관리 (추가 · 수정 · 삭제)", expanded=ib.empty):
        st.caption("인바디 앱이나 결과지의 숫자를 그대로 입력하세요. 맨 아래 행에서 새 측정을 추가하고 **저장**을 누르세요.")
        edited = st.data_editor(
            ib if not ib.empty else pd.DataFrame(columns=D.INBODY_COLS), num_rows="dynamic", hide_index=True,
            width="stretch", key=f"inbody_editor_{len(ib)}",
            column_config={"측정일": st.column_config.DateColumn(required=True, format="YYYY-MM-DD")})
        if st.button("인바디 기록 저장", type="primary", **lock_kw()):
            D.save_inbody(edited)
            st.toast("인바디 기록을 저장했어요!", icon="📏")
            st.rerun()


# =====================================================================
# 7. 연간 목표
# =====================================================================
def backtest_section(df_all: pd.DataFrame, name: str) -> None:
    """예측 방법이 실제로 맞는지 검증: 최근 4주를 가리고 그 전 8주로 예측해 실제와 비교"""
    bt = D.backtest_lift(df_all, name)
    if not bt:
        return
    S.section("📏 예측 검증 (백테스트)",
              f"최근 {bt['holdout']}주를 가리고, 그 전 {bt['weeks']}주({bt['train_from']:%m/%d}~{bt['train_to']:%m/%d}) "
              "기록만으로 같은 방법으로 예측해 실제 기록과 비교")
    m1, m2, m3 = st.columns(3)
    m1.metric("평균 오차 (MAE)", f"±{bt['mae']:.1f} kg", help="예측이 실제 기록과 평균 몇 kg 차이 났는지")
    m2.metric("평균 오차율 (MAPE)", f"{bt['mape']:.1f}%", help="실제 기록 대비 몇 % 빗나갔는지")
    over = int((bt["table"]["오차"] > 0).sum())
    S.note_metric(m3, "예측이 실제보다 높았던 주", f"{over} / {len(bt['table'])}주",
                  "높을수록 예측이 낙관적" if over > len(bt["table"]) / 2 else None)
    c1, c2 = st.columns([1.4, 1], gap="large")
    with c1:
        show_chart(C.backtest_chart(bt["table"]))
    with c2:
        st.dataframe(bt["table"], hide_index=True, width="stretch",
                     column_config={"주차": st.column_config.DateColumn("주 시작일", format="MM/DD"),
                                    "실제": st.column_config.NumberColumn("실제 1RM", format="%.1f kg"),
                                    "예측": st.column_config.NumberColumn("예측 1RM", format="%.1f kg"),
                                    "오차": st.column_config.NumberColumn("오차(예측-실제)", format="%+.1f kg")})
    if (bt["table"]["출처"] == "재구성").any():
        st.caption("※ 검증 구간에 재구성 데이터가 포함돼 있어요. 실제 기록이 쌓일수록 검증 결과의 신뢰도가 높아져요.")


def forecast_text(fc: dict, unit: str = "kg", deadline: date | None = None, mae: float | None = None) -> str:
    """예측 결과를 한 문장으로"""
    if fc["reached"]:
        return f"🎉 이미 목표({fc['target']:g}{unit})에 도달했어요."
    trend = f"최근 {fc['weeks']}주 추세 주 **{fc['slope']:+.1f}{unit}** (R² {fc['r2']:.2f})"
    if not fc["eta"]:
        return f"📉 {trend} — 거의 오르지 않아 도달 시점을 예측하기 어려워요."
    when = f"**{fc['eta']:%Y년 %m월}** 도달 예상"
    if deadline:
        when += " ✅ 기한 안" if fc["eta"] <= deadline else f" ⚠️ 기한({deadline:%Y.%m}) 이후"
    text = f"📈 {trend}면 {when}"
    if mae is not None:
        text += f" (백테스트 평균 오차 ±{mae:.1f}{unit})"
    text += ". 무게가 무거울수록 오르는 속도는 느려지므로 실제로는 더 걸릴 수 있어요."
    if fc.get("recon"):
        text += " 예측에 쓴 기간에 재구성 데이터가 포함돼 있어 R²가 실제보다 높게 나올 수 있어요."
    return text


def page_goals():
    goals = D.load_goals()
    year = goals.get("year", date.today().year + 1)
    S.hero(f"{year} 목표", "내년 목표까지 얼마나 왔는지, 분기마다 어디까지 가야 하는지, 어떻게 운동할지를 한 화면에 정리했어요.",
           eyebrow=f"MY {year} GOALS")
    if not goals:
        st.info("아직 목표가 없어요. data/goals.json에 목표를 적어 주세요.", icon="🎯")
        return
    log = D.load_log()
    status = D.goal_status(goals, log, D.load_inbody(), D.load_run())
    keys = {g["name"]: g["key"] for g in goals.get("goals", [])}
    ms = pd.DataFrame(goals.get("milestones", []))
    kinds = dict(zip(status["목표"], status["종류"]))

    def val(r, v):  # 러닝 페이스는 5'02"/km, 나머지는 숫자+단위
        return f"{D.fmt_pace(v)}{r['단위']}" if r["종류"] == "run" else f"{v:g}{r['단위']}"

    def step(r):  # 남은 기간 한 달에 필요한 변화량
        return (f"{r['월 필요량']:.1f}초씩 단축" if r["종류"] == "run"
                else f"{r['월 필요량']:.1f}{r['단위']}씩 증가")

    S.section("🎯 목표 달성 현황", f"{goals.get('set_on', '')} 기준 출발 · {year}년 말까지 약 {int(status['남은 개월'].iloc[0])}개월")
    for i in range(0, len(status), 3):
        cols = st.columns(3)
        for col, (_, r) in zip(cols, status.iloc[i:i + 3].iterrows()):
            with col:
                with st.container(border=True):
                    if r["종류"] == "inbody" and not body_visible():
                        S.note_metric(st, r["목표"], "🔒 비공개", f"목표 {val(r, r['목표값'])}")
                        st.caption("체성분은 개인 건강 정보라 잠금을 해제하면 보여요.")
                        continue
                    S.note_metric(st, r["목표"], val(r, r["현재"]), f"목표 {val(r, r['목표값'])}")
                    st.progress(float(r["목표대비"]), text=f"목표 대비 현재 수준 {r['목표대비'] * 100:.0f}%")
                    left = f"{r['남은 양']:.0f}초" if r["종류"] == "run" else f"{r['남은 양']:g}{r['단위']}"
                    st.caption(f"출발점 대비 진행 **{r['달성률'] * 100:.0f}%** · 남은 양 **{left}** · "
                               f"한 달에 약 **{step(r)}**")
                    if r["종류"] == "exercise" and (fc := D.forecast_lift(log, keys[r["목표"]], r["목표값"])):
                        bt = D.backtest_lift(log, keys[r["목표"]])
                        st.caption(forecast_text(fc, deadline=date(int(year), 12, 31), mae=bt["mae"] if bt else None))

    items = []
    for _, r in status.iterrows():
        if r["종류"] == "inbody" and not body_visible():
            continue
        pct = (r["목표값"] - r["시작"]) / r["시작"] * 100 if r["시작"] else 0
        items.append(("📌", f"<b>{r['목표']}</b> {val(r, r['시작'])} → {val(r, r['목표값'])} "
                            f"(<b>{pct:+.0f}%</b>) — 한 달에 약 <b>{step(r)}</b>하면 돼요."))
    # 기록에서 직접 계산한 '지금까지 오른 양' (숫자를 코드에 적어 두지 않음)
    gains = []
    for g in goals.get("goals", []):
        if g["kind"] == "exercise" and (gain := D.lift_gain(log, g["key"])):
            start, best = gain
            gains.append(f"{escape(g['key'])} <b>{best - start:+g}kg</b>({start:g}→{best:g}kg)")
    if gains:
        since = log["날짜"].min()
        items.append(("🏋️", f"{since:%Y.%m}부터 추정 1RM을 " + ", ".join(gains) + " 올렸지만, "
                            "무게가 무거울수록 오르는 속도는 느려져요. 그래서 목표는 분기마다 증가 폭을 조금씩 줄여서 잡았어요."))
    if (status["종류"] == "run").any():
        items.append(("🏃", "러닝은 같은 속도로만 달리면 페이스가 잘 줄지 않아요. "
                            "주 3회를 <b>인터벌 · 템포런 · 편한 러닝</b>으로 나눠 달리는 계획을 아래에 넣었어요."))
    S.insight_list(items)

    if not ms.empty:
        st.write("")
        S.section("🗓️ 분기별 중간 목표", "점선 = 분기별로 도달할 값 · 빨간 점 = 현재 · 러닝은 위로 갈수록 빠름")
        cur = dict(zip(status["목표"], status["현재"]))
        units = dict(zip(status["목표"], status["단위"]))
        names = [c for c in ms.columns if c != "시점"]
        for i in range(0, len(names), 2):
            cs = st.columns(2, gap="large")
            for c, name in zip(cs, names[i:i + 2]):
                with c:
                    st.markdown(f"**{name}**")
                    now = None if kinds.get(name) == "inbody" and not body_visible() else cur.get(name)
                    show_chart(C.goal_path(ms, name, now, units.get(name, ""), pace=kinds.get(name) == "run"))
        shown = ms.copy()
        for name in names:
            if kinds.get(name) == "run":
                shown[name] = shown[name].map(lambda v: f"{D.fmt_pace(v)}/km")
        st.dataframe(shown, hide_index=True, width="stretch")

    plan = D.load_plan()
    if plan:
        st.write("")
        S.section("📋 목표를 위한 운동 계획")
        with st.container(border=True):
            st.markdown(plan)


# =====================================================================
# 8. 목표 · 설정
# =====================================================================
def page_settings():
    S.hero("목표 · 설정", "주간 목표와 운동별 목표 무게를 정하고, 운동 목록을 관리하세요.")
    settings, ex = D.load_settings(), D.load_exercises()

    c1, c2 = st.columns([1, 1.3], gap="large")
    with c1:
        S.section("🎯 주간 목표")
        with st.container(border=True):
            goal = st.slider("일주일에 운동할 날 수", 1, 7, int(settings["weekly_goal"]))
            run_goal = st.number_input("주간 러닝 목표 거리 (km)", 0.0, 200.0,
                                       float(settings.get("run_weekly_km") or 0), step=1.0, format="%.1f")
            S.section("🏋️ 운동별 목표 무게")
            tdf = pd.DataFrame(list(settings.get("targets", {}).items()), columns=["운동명", "목표 무게(kg)"])
            tdf = st.data_editor(tdf, num_rows="dynamic", hide_index=True, width="stretch", key="targets",
                                 column_config={
                                     "운동명": st.column_config.SelectboxColumn(options=sorted(ex["운동명"]), required=True),
                                     "목표 무게(kg)": st.column_config.NumberColumn(min_value=1.0, step=2.5, required=True),
                                 })
            if st.button("목표 저장", type="primary", width="stretch", **lock_kw()):
                tdf = tdf.dropna()
                D.save_settings({**settings, "weekly_goal": goal, "run_weekly_km": float(run_goal),
                                 "targets": {r["운동명"]: float(r["목표 무게(kg)"]) for _, r in tdf.iterrows()}})
                st.toast("목표를 저장했어요!", icon="🎯")
    with c2:
        S.section("📚 운동 목록 (마스터 데이터)", f"{len(ex)}개")
        with st.container(border=True):
            ex_edit = st.data_editor(ex, num_rows="dynamic", hide_index=True, width="stretch", height=420,
                                     key="exercises",
                                     column_config={
                                         "운동명": st.column_config.TextColumn(required=True),
                                         "부위": st.column_config.SelectboxColumn(options=D.PARTS, required=True),
                                         "구분": st.column_config.SelectboxColumn(options=["복합", "고립"], required=True),
                                         "장비": st.column_config.SelectboxColumn(
                                             options=["바벨", "덤벨", "머신", "케이블", "맨몸", "기타", "-"]),
                                     })
            if st.button("운동 목록 저장", width="stretch", **lock_kw()):
                D.save_exercises(ex_edit)
                st.toast("운동 목록을 저장했어요!", icon="📚")


# =====================================================================
# 사이드바 & 페이지 이동
# =====================================================================
def sidebar() -> None:
    df = D.load_log()
    with st.sidebar:
        st.markdown('<div class="side-brand">💪 FitLog</div><div class="side-sub">데이터로 관리하는 나의 운동일지</div>',
                    unsafe_allow_html=True)
        if not df.empty:
            st.markdown(
                f'<div class="side-stat">📁 기록 <b>{len(df):,}</b>건 · 운동 <b>{df["운동명"].nunique()}</b>종</div>'
                f'<div class="side-stat">📆 {df["날짜"].min():%Y.%m.%d} ~ {df["날짜"].max():%Y.%m.%d}</div>',
                unsafe_allow_html=True)
        ib = D.load_inbody() if body_visible() else pd.DataFrame()
        if not ib.empty:
            st.markdown(f'<div class="side-stat">📏 인바디 <b>{len(ib)}</b>회 · 골격근량 <b>{ib.iloc[-1]["골격근량(kg)"]:g}</b>kg</div>',
                        unsafe_allow_html=True)
        run = D.load_run()
        if not run.empty:
            st.markdown(f'<div class="side-stat">🏃 러닝 <b>{len(run)}</b>회 · <b>{run["거리(km)"].sum():,.0f}</b>km</div>',
                        unsafe_allow_html=True)
        st.caption(D.storage.label())
        with st.expander("📌 데이터 출처"):
            st.markdown(
                f"- **근력 기록**: {D.RECON_UNTIL:%Y.%m.%d}까지는 실제 5분할 루틴(종목·세트·횟수, 벤치·스쿼트 1RM 변화)을 "
                "바탕으로 **재구성**한 데이터예요. 그 외 종목의 무게와 쉬는 요일은 추정값이에요. "
                f"{D.RECON_UNTIL + timedelta(days=1):%m.%d}부터는 앱에 직접 입력한 **실제** 기록이에요.\n"
                "- **러닝**: 러닝 앱 기록을 옮긴 실제 기록 (일부 회차 시간은 월 합계에 맞춰 나눈 값)\n"
                "- **인바디**: 인바디 앱 측정값 그대로\n\n"
                "기록 관리 표의 **출처** 열과 운동별 성장 차트의 회색 구간으로 구분해 볼 수 있어요.")
        edit_lock()


def edit_lock() -> None:
    """사이드바 잠금 장치: 보기는 누구나, 저장·수정·삭제는 비밀번호를 아는 사람만"""
    if D.storage.edit_password() is None:
        return
    if st.session_state.get("unlocked"):
        st.caption("🔓 수정 모드 (저장 가능)")
        if st.button("잠그기", key="lock_btn"):
            st.session_state["unlocked"] = False
            st.rerun()
        return
    with st.form("unlock_form", border=False):
        pw = st.text_input("🔒 보기 전용 · 수정하려면 비밀번호", type="password", key="unlock_pw")
        if st.form_submit_button("잠금 해제"):
            if D.storage.check_password(pw):
                st.session_state["unlocked"] = True
                st.rerun()
            st.error("비밀번호가 맞지 않아요.")


pages = {
    "운동일지": [
        st.Page(page_dashboard, title="대시보드", icon=":material/space_dashboard:", default=True),
        st.Page(page_record, title="기록 추가", icon=":material/edit_note:", url_path="record"),
        st.Page(page_manage, title="기록 관리", icon=":material/table_view:", url_path="manage"),
        st.Page(page_analysis, title="통계 분석", icon=":material/insights:", url_path="analysis"),
        st.Page(page_running, title="러닝", icon=":material/directions_run:", url_path="running"),
        st.Page(page_inbody, title="인바디", icon=":material/monitor_weight:", url_path="inbody"),
        st.Page(page_goals, title=f"{D.load_goals().get('year', date.today().year + 1)} 목표", icon=":material/flag:",
                url_path="goals"),
    ],
    "설정": [st.Page(page_settings, title="목표 · 설정", icon=":material/tune:", url_path="settings")],
}
nav = st.navigation(pages)
sidebar()
nav.run()
