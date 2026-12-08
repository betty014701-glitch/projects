"""시각화 계층: Altair 차트 (Streamlit 설치 시 함께 설치됨)"""
from __future__ import annotations

import altair as alt
import pandas as pd

from . import data as D
from .data import PART_COLORS, PARTS, RUN_COLOR, WEEKDAYS

FONT = "Pretendard, 'Malgun Gothic', 'Apple SD Gothic Neo', sans-serif"
PRIMARY = "#4C6EF5"
PART_SCALE = alt.Scale(domain=list(PART_COLORS), range=list(PART_COLORS.values()))


def _part_scale(parts) -> alt.Scale:
    """실제로 데이터에 있는 부위만 범례에 보이도록 (기록 없는 '기타'가 범례에 뜨지 않게)"""
    present = [p for p in PARTS if p in set(parts)]
    return alt.Scale(domain=present, range=[PART_COLORS[p] for p in present])


def _finish(chart, height: int = 280):
    """모든 차트에 공통 스타일 적용"""
    return (chart.properties(height=height)
            .configure(font=FONT)
            .configure_view(strokeWidth=0)
            .configure_axis(labelColor="#6B7280", titleColor="#6B7280", gridColor="#EEF0F4",
                            domainColor="#E5E7EB", tickColor="#E5E7EB", labelFontSize=11, titleFontSize=11)
            .configure_legend(labelColor="#374151", titleColor="#6B7280", orient="bottom", labelFontSize=12))


def calendar_heatmap(frame: pd.DataFrame):
    week_order = list(dict.fromkeys(frame["week"]))
    chart = alt.Chart(frame).mark_rect(cornerRadius=4, stroke="white", strokeWidth=3).encode(
        x=alt.X("week:O", sort=week_order, title=None, axis=alt.Axis(labelAngle=0, ticks=False, domain=False)),
        y=alt.Y("weekday:O", sort=WEEKDAYS, title=None, axis=alt.Axis(ticks=False, domain=False)),
        color=alt.condition("datum.volume > 0",
                            alt.Color("volume:Q", scale=alt.Scale(scheme="blues", domainMin=0), legend=None),
                            alt.value("#EEF1F6")),
        tooltip=[alt.Tooltip("date:N", title="날짜"), alt.Tooltip("parts:N", title="부위"),
                 alt.Tooltip("volume:Q", title="볼륨(kg)", format=",.0f")],
    )
    return _finish(chart, 230)


def part_donut(df: pd.DataFrame):
    """부위별 세트 비중 도넛 차트"""
    d = df.groupby("부위")["세트"].sum().reindex(PARTS).dropna().reset_index()
    d.columns = ["part", "sets"]
    d["share"] = d["sets"] / d["sets"].sum()
    arcs = alt.Chart(d).mark_arc(innerRadius=72, outerRadius=118, cornerRadius=4, padAngle=0.015).encode(
        theta=alt.Theta("sets:Q", stack=True),
        color=alt.Color("part:N", scale=_part_scale(d["part"]), sort=PARTS, title=None),
        order=alt.Order("part:N", sort="ascending"),
        tooltip=[alt.Tooltip("part:N", title="부위"), alt.Tooltip("sets:Q", title="세트 수"),
                 alt.Tooltip("share:Q", title="비중", format=".0%")],
    )
    center = alt.Chart(pd.DataFrame({"t": [f"{int(d['sets'].sum()):,}세트"]})).mark_text(
        fontSize=20, fontWeight="bold", color="#1F2937").encode(text="t:N")
    return _finish(alt.layer(arcs, center), 300)


def part_volume_bar(df: pd.DataFrame):
    d = df.groupby("부위")["볼륨"].sum().reindex(PARTS).dropna().reset_index()
    d.columns = ["part", "volume"]
    chart = alt.Chart(d).mark_bar(cornerRadiusTopLeft=6, cornerRadiusTopRight=6, size=38).encode(
        x=alt.X("part:N", sort=PARTS, title=None, axis=alt.Axis(labelAngle=0)),
        y=alt.Y("volume:Q", title="누적 볼륨 (kg)", axis=alt.Axis(format="~s")),
        color=alt.Color("part:N", scale=PART_SCALE, legend=None),
        tooltip=[alt.Tooltip("part:N", title="부위"), alt.Tooltip("volume:Q", title="볼륨(kg)", format=",.0f")],
    )
    return _finish(chart, 300)


def weekly_days_bar(weekly: pd.DataFrame, goal: int):
    d = weekly.rename(columns={"주차": "week", "운동일수": "days"}).copy()
    d["label"] = pd.to_datetime(d["week"]).dt.strftime("%m/%d")
    d["met"] = d["days"].ge(goal).map({True: "목표 달성", False: "미달성"})
    order = list(d["label"])
    bars = alt.Chart(d).mark_bar(cornerRadiusTopLeft=5, cornerRadiusTopRight=5).encode(
        x=alt.X("label:O", sort=order, title="주 시작일", axis=alt.Axis(labelAngle=0)),
        y=alt.Y("days:Q", title="운동일수", scale=alt.Scale(domain=[0, 7]), axis=alt.Axis(tickMinStep=1)),
        color=alt.Color("met:N", title=None,
                        scale=alt.Scale(domain=["목표 달성", "미달성"], range=[PRIMARY, "#C5CEE0"])),
        tooltip=[alt.Tooltip("label:N", title="주 시작일"), alt.Tooltip("days:Q", title="운동일수")],
    )
    rule = alt.Chart(pd.DataFrame({"y": [goal]})).mark_rule(color="#F03E3E", strokeDash=[6, 4], size=2).encode(y="y:Q")
    text = alt.Chart(pd.DataFrame({"y": [goal], "t": [f"목표 {goal}일"]})).mark_text(
        align="left", dx=4, dy=-8, color="#F03E3E", fontWeight="bold").encode(y="y:Q", text="t:N", x=alt.value(0))
    return _finish(alt.layer(bars, rule, text), 290)


def weekly_volume_area(weekly: pd.DataFrame):
    d = weekly.rename(columns={"주차": "week", "볼륨": "volume"}).copy()
    d["week"] = pd.to_datetime(d["week"])
    base = alt.Chart(d).encode(x=alt.X("week:T", title="주 시작일", axis=alt.Axis(format="%m/%d")))
    area = base.mark_area(
        line={"color": PRIMARY, "strokeWidth": 2.5}, interpolate="monotone",
        color=alt.Gradient(gradient="linear", x1=1, x2=1, y1=1, y2=0,
                           stops=[alt.GradientStop(color="rgba(76,110,245,0.03)", offset=0),
                                  alt.GradientStop(color="rgba(76,110,245,0.35)", offset=1)]),
    ).encode(y=alt.Y("volume:Q", title="주간 볼륨 (kg)", axis=alt.Axis(format="~s")))
    points = base.mark_circle(size=55, color=PRIMARY).encode(
        y="volume:Q",
        tooltip=[alt.Tooltip("week:T", title="주 시작일", format="%Y-%m-%d"),
                 alt.Tooltip("volume:Q", title="볼륨(kg)", format=",.0f")])
    return _finish(alt.layer(area, points), 290)


def growth_line(sessions: pd.DataFrame, target: float | None = None, forecast: dict | None = None,
                recon_until=None):
    """운동별 최고 무게 & 추정 1RM 추이 (+ 목표선, 목표 도달 예측 점선, 재구성 데이터 구간 회색 배경)"""
    d = sessions[["날짜", "최고무게", "추정1RM"]].rename(columns={"날짜": "date", "최고무게": "최고 무게", "추정1RM": "추정 1RM"})
    d["date"] = pd.to_datetime(d["date"])
    long = d.melt("date", var_name="metric", value_name="kg")
    lines = alt.Chart(long).mark_line(point=alt.OverlayMarkDef(size=45, filled=True), strokeWidth=2.5,
                                      interpolate="monotone").encode(
        x=alt.X("date:T", title=None, axis=alt.Axis(format="%m/%d")),
        y=alt.Y("kg:Q", title="kg", scale=alt.Scale(zero=False)),
        color=alt.Color("metric:N", title=None,
                        scale=alt.Scale(domain=["최고 무게", "추정 1RM"], range=[PRIMARY, "#20C997"])),
        strokeDash=alt.StrokeDash("metric:N", legend=None,
                                  scale=alt.Scale(domain=["최고 무게", "추정 1RM"], range=[[1, 0], [5, 3]])),
        tooltip=[alt.Tooltip("date:T", title="날짜", format="%Y-%m-%d"),
                 alt.Tooltip("metric:N", title="지표"), alt.Tooltip("kg:Q", title="kg", format=".1f")],
    )
    layers = []
    if recon_until is not None and d["date"].min() <= pd.Timestamp(recon_until):
        band = pd.DataFrame({"x": [d["date"].min()], "x2": [min(pd.Timestamp(recon_until), d["date"].max())],
                             "t": ["재구성 데이터 구간"]})
        layers.append(alt.Chart(band).mark_rect(color="#94A3B8", opacity=0.10).encode(
            x="x:T", x2="x2:T", tooltip=alt.Tooltip("t:N", title="구분")))
        layers.append(alt.Chart(band).mark_text(align="left", baseline="top", dx=4, dy=4, fontSize=10,
                                                color="#64748B").encode(x="x:T", y=alt.value(0), text="t:N"))
    layers.append(lines)
    if target:
        layers.append(alt.Chart(pd.DataFrame({"y": [target]})).mark_rule(
            color="#F03E3E", strokeDash=[6, 4], size=2).encode(y="y:Q"))
        layers.append(alt.Chart(pd.DataFrame({"y": [target], "t": [f"목표 {target:g}kg"]})).mark_text(
            align="left", dx=4, dy=-8, color="#F03E3E", fontWeight="bold").encode(y="y:Q", text="t:N", x=alt.value(0)))
    if forecast and forecast.get("eta"):
        f = pd.DataFrame({"date": pd.to_datetime([forecast["from"], forecast["eta"]]),
                          "kg": [forecast["current"], forecast["target"]],
                          "t": ["", f"예상 {forecast['eta']:%Y.%m}"]})
        layers.append(alt.Chart(f).mark_line(color="#F76707", strokeDash=[4, 4], strokeWidth=2.2,
                                             point=alt.OverlayMarkDef(size=40, color="#F76707")).encode(
            x="date:T", y="kg:Q",
            tooltip=[alt.Tooltip("date:T", title="날짜", format="%Y-%m-%d"), alt.Tooltip("kg:Q", title="예측(kg)")]))
        layers.append(alt.Chart(f.tail(1)).mark_text(align="right", dx=-6, dy=14, color="#F76707",
                                                    fontWeight="bold").encode(x="date:T", y="kg:Q", text="t:N"))
    return _finish(alt.layer(*layers), 320)


def sparkline(sessions: pd.DataFrame):
    """최근 기록 미니 차트 (무게, 맨몸 운동이면 횟수)"""
    bw = bool(sessions["맨몸"].iloc[0])
    d = sessions[["날짜", "기록값"]].rename(columns={"날짜": "date", "기록값": "v"}).copy()
    d["date"] = pd.to_datetime(d["date"])
    chart = alt.Chart(d).mark_line(point=True, color=PRIMARY, strokeWidth=2, interpolate="monotone").encode(
        x=alt.X("date:T", title=None, axis=alt.Axis(format="%m/%d", labelFontSize=10, grid=False)),
        y=alt.Y("v:Q", title=None, scale=alt.Scale(zero=False), axis=alt.Axis(labelFontSize=10)),
        tooltip=[alt.Tooltip("date:T", title="날짜", format="%Y-%m-%d"),
                 alt.Tooltip("v:Q", title="최고 횟수" if bw else "최고 무게(kg)")],
    )
    return _finish(chart, 150)


def reps_line(sessions: pd.DataFrame):
    """맨몸 운동의 최고 횟수 추이"""
    d = sessions[["날짜", "최고횟수"]].rename(columns={"날짜": "date", "최고횟수": "reps"}).copy()
    d["date"] = pd.to_datetime(d["date"])
    chart = alt.Chart(d).mark_line(point=alt.OverlayMarkDef(size=45, filled=True), strokeWidth=2.5,
                                   color="#20C997", interpolate="monotone").encode(
        x=alt.X("date:T", title=None, axis=alt.Axis(format="%m/%d")),
        y=alt.Y("reps:Q", title="세트당 최고 횟수", scale=alt.Scale(zero=False), axis=alt.Axis(tickMinStep=1)),
        tooltip=[alt.Tooltip("date:T", title="날짜", format="%Y-%m-%d"), alt.Tooltip("reps:Q", title="최고 횟수")],
    )
    return _finish(chart, 320)


def weekday_bar(df: pd.DataFrame):
    days = pd.Series(pd.to_datetime(pd.Series(df["날짜"].unique())).dt.weekday)
    d = days.map(lambda i: WEEKDAYS[i]).value_counts().reindex(WEEKDAYS, fill_value=0).reset_index()
    d.columns = ["weekday", "count"]
    chart = alt.Chart(d).mark_bar(cornerRadiusTopLeft=6, cornerRadiusTopRight=6, size=30, color=PRIMARY).encode(
        x=alt.X("weekday:O", sort=WEEKDAYS, title=None, axis=alt.Axis(labelAngle=0)),
        y=alt.Y("count:Q", title="운동한 날 수", axis=alt.Axis(tickMinStep=1)),
        tooltip=[alt.Tooltip("weekday:N", title="요일"), alt.Tooltip("count:Q", title="운동한 날")],
    )
    return _finish(chart, 280)


def part_weekday_heatmap(df: pd.DataFrame):
    d = df.drop_duplicates(["날짜", "부위"]).copy()
    d["weekday"] = pd.to_datetime(d["날짜"]).dt.weekday.map(lambda i: WEEKDAYS[i])
    d = d.groupby(["부위", "weekday"]).size().reset_index(name="n").rename(columns={"부위": "part"})
    base = alt.Chart(d).encode(
        x=alt.X("weekday:O", sort=WEEKDAYS, title=None, axis=alt.Axis(labelAngle=0)),
        y=alt.Y("part:O", sort=PARTS, title=None),
    )
    rect = base.mark_rect(cornerRadius=4, stroke="white", strokeWidth=2).encode(
        color=alt.Color("n:Q", scale=alt.Scale(scheme="purples"), legend=None),
        tooltip=[alt.Tooltip("part:N", title="부위"), alt.Tooltip("weekday:N", title="요일"),
                 alt.Tooltip("n:Q", title="횟수")])
    text = base.mark_text(fontSize=12, fontWeight="bold").encode(
        text="n:Q", color=alt.condition("datum.n >= 4", alt.value("white"), alt.value("#374151")))
    return _finish(alt.layer(rect, text), 280)


def daily_part_bar(df: pd.DataFrame, frame: pd.DataFrame):
    """최근 N일 일별 볼륨 (부위별 색), 쉰 날은 '휴식' 표시"""
    order = list(frame["표시"])
    label = dict(zip(frame["날짜"], frame["표시"]))
    d = (df.groupby(["날짜", "부위"], as_index=False)["볼륨"].sum() if not df.empty
         else pd.DataFrame(columns=["날짜", "부위", "볼륨"]))
    d["day"] = d["날짜"].map(label)
    d = d.rename(columns={"부위": "part", "볼륨": "volume"})[["day", "part", "volume"]]
    bars = alt.Chart(d).mark_bar(cornerRadiusTopLeft=5, cornerRadiusTopRight=5, size=34).encode(
        x=alt.X("day:O", sort=order, title=None, scale=alt.Scale(domain=order), axis=alt.Axis(labelAngle=0)),
        y=alt.Y("volume:Q", title="볼륨 (kg)", axis=alt.Axis(format="~s")),
        color=alt.Color("part:N", scale=_part_scale(d["part"]), title=None),
        tooltip=[alt.Tooltip("day:N", title="날짜"), alt.Tooltip("part:N", title="부위"),
                 alt.Tooltip("volume:Q", title="볼륨(kg)", format=",.0f")],
    )
    rest = frame[frame["볼륨"] == 0].rename(columns={"표시": "day", "부위": "t"})[["day", "t"]]
    text = alt.Chart(rest).mark_text(dy=-10, color="#9CA3AF", fontWeight="bold").encode(
        x=alt.X("day:O", sort=order, scale=alt.Scale(domain=order)), y=alt.value(250), text="t:N")
    return _finish(alt.layer(bars, text), 290)


# =====================================================================
# 인바디 차트
# =====================================================================
def _ref_layers(d: pd.DataFrame, ref: dict, good: int, lo: float, hi: float, ycol: str = "v"):
    """평균/기준 점선 + 좋은 쪽 연한 배경 + '평균 이상/이하' 라벨"""
    x0, x1 = d["date"].min(), d["date"].max()
    pad = pd.Timedelta(days=6)
    avg = ref["avg"]
    layers = []
    if "band" in ref:                       # 정상 범위 띠
        b = pd.DataFrame({"x": [x0 - pad], "x2": [x1 + pad], "y": [ref["band"][0]], "y2": [ref["band"][1]]})
        layers.append(alt.Chart(b).mark_rect(color="#12B886", opacity=0.10).encode(
            x="x:T", x2="x2:T", y="y:Q", y2="y2:Q", tooltip=alt.value(ref.get("band_label"))))
    elif good != 0:                         # 좋은 쪽 배경
        b = pd.DataFrame({"x": [x0 - pad], "x2": [x1 + pad], "y": [avg], "y2": [hi if good > 0 else lo]})
        layers.append(alt.Chart(b).mark_rect(color="#12B886", opacity=0.08).encode(
            x="x:T", x2="x2:T", y="y:Q", y2="y2:Q"))
    r = pd.DataFrame({"y": [avg], "t": [ref["label"]], "x": [x1 + pad]})
    layers.append(alt.Chart(r).mark_rule(color="#495057", strokeDash=[5, 4], strokeWidth=1.6).encode(
        y="y:Q", tooltip=alt.Tooltip("t:N", title="비교선")))
    layers.append(alt.Chart(r).mark_text(align="right", dy=-7, fontSize=10, color="#495057", fontWeight="bold").encode(
        x="x:T", y="y:Q", text="t:N"))
    up, down = ("평균 이상 ▲", "평균 이하 ▼") if ref["kind"] == "평균" else ("기준 초과 ▲", "기준 미만 ▼")
    for t, y, dy, is_up in ((up, hi, 10, True), (down, lo, -6, False)):
        c = "#0CA678" if good != 0 and is_up == (good > 0) else "#ADB5BD"
        one = pd.DataFrame({"x": [x0 - pad], "y": [y], "t": [t]})
        layers.append(alt.Chart(one).mark_text(align="left", dy=dy, fontSize=10, fontWeight="bold", color=c).encode(
            x="x:T", y="y:Q", text="t:N"))
    return layers


def _domain(values, ref: dict | None):
    vals = [float(v) for v in values]
    if ref:
        vals.append(ref["avg"])
        if "band" in ref:
            vals += list(ref["band"])
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or abs(hi) * 0.1 or 1
    return lo - span * 0.18, hi + span * 0.22


def inbody_compare(df: pd.DataFrame):
    """골격근량 vs 체지방량 (kg) — 근육은 늘고 지방은 줄었는지 한눈에. 점선 = 같은 체중 20~30대 남성 평균"""
    d = df[["측정일", "골격근량(kg)", "체지방량(kg)", "체중(kg)"]].rename(columns={"측정일": "date"})
    d["date"] = pd.to_datetime(d["date"])
    long = d.drop(columns="체중(kg)").melt("date", var_name="metric", value_name="kg")
    long["metric"] = long["metric"].str.replace("(kg)", "", regex=False)
    avg = pd.DataFrame({"date": d["date"], "골격근량 평균": (d["체중(kg)"] * D.INBODY_REF["골격근량(kg)"]["avg"]).round(1),
                        "체지방량 평균": (d["체중(kg)"] * D.INBODY_REF["체지방량(kg)"]["avg"]).round(1)})
    avg = avg.melt("date", var_name="metric", value_name="kg")
    avg["src"] = avg["metric"].str.replace(" 평균", "")
    scale = alt.Scale(domain=["골격근량", "체지방량"], range=["#12B886", "#F03E3E"])
    xax = alt.X("date:T", title=None, axis=alt.Axis(format="%y.%m.%d", values=list(d["date"])))
    base = alt.Chart(long).encode(x=xax, y=alt.Y("kg:Q", title="kg"), color=alt.Color("metric:N", title=None, scale=scale))
    line = base.mark_line(strokeWidth=3, point=alt.OverlayMarkDef(size=70, filled=True)).encode(
        tooltip=[alt.Tooltip("date:T", title="측정일", format="%Y-%m-%d"), alt.Tooltip("metric:N", title="항목"),
                 alt.Tooltip("kg:Q", title="kg", format=".1f")])
    text = base.mark_text(dy=-14, fontWeight="bold", fontSize=12).encode(text=alt.Text("kg:Q", format=".1f"))
    ref = alt.Chart(avg).mark_line(strokeDash=[5, 4], strokeWidth=1.8, opacity=0.75).encode(
        x=xax, y="kg:Q", color=alt.Color("src:N", scale=scale, legend=None), detail="metric:N",
        tooltip=[alt.Tooltip("date:T", title="측정일", format="%Y-%m-%d"), alt.Tooltip("metric:N", title="비교선"),
                 alt.Tooltip("kg:Q", title="kg", format=".1f")])
    last = avg[avg["date"] == avg["date"].max()].assign(t=lambda x: x["metric"].str.replace(" 평균", "") + " 20~30대 평균")
    ref_t = alt.Chart(last).mark_text(align="right", dy=-8, dx=-4, fontSize=10, fontWeight="bold").encode(
        x="date:T", y="kg:Q", text="t:N", color=alt.Color("src:N", scale=scale, legend=None))
    return _finish(alt.layer(ref, ref_t, line, text), 300)


def inbody_metric(df: pd.DataFrame, col: str, color: str = PRIMARY):
    """인바디 지표 1개의 측정일별 추이 (값 라벨 포함). 기준이 있으면 20~30대 남성 평균/기준 점선도 표시"""
    d = df[["측정일", col]].rename(columns={"측정일": "date", col: "v"}).dropna()
    d["date"] = pd.to_datetime(d["date"])
    ref = D.INBODY_REF.get(col)
    lo, hi = _domain(d["v"], ref)
    base = alt.Chart(d).encode(
        x=alt.X("date:T", title=None, axis=alt.Axis(format="%m/%d", values=list(d["date"]))),
        y=alt.Y("v:Q", title=None, scale=alt.Scale(domain=[lo, hi], nice=False, zero=False)))
    line = base.mark_line(strokeWidth=2.5, color=color, point=alt.OverlayMarkDef(size=55, filled=True, color=color))
    text = base.mark_text(dy=-12, fontWeight="bold", fontSize=11, color="#374151").encode(text=alt.Text("v:Q", format="~g"))
    tip = base.mark_circle(size=200, opacity=0).encode(
        tooltip=[alt.Tooltip("date:T", title="측정일", format="%Y-%m-%d"), alt.Tooltip("v:Q", title=col)])
    layers = _ref_layers(d, ref, D.INBODY_GOOD.get(col, 0), lo, hi) if ref and not ref.get("ratio") else []
    return _finish(alt.layer(*layers, line, text, tip), 210 if layers else 190)


def goal_path(milestones: pd.DataFrame, col: str, current: float | None, unit: str, pace: bool = False):
    """분기별 중간 목표(점선)와 현재 위치(점). pace=True면 초/km를 5'02" 형식으로, 빠를수록 위로"""
    d = milestones[["시점", col]].rename(columns={"시점": "when", col: "v"})
    d["t"] = [f"{int(v) // 60}'{int(v) % 60:02d}\"" if pace else f"{v:g}" for v in d["v"]]
    order = list(d["when"])
    yaxis = alt.Axis(labelExpr=PACE_LABEL) if pace else alt.Axis()
    line = alt.Chart(d).mark_line(strokeDash=[6, 4], strokeWidth=2.5, color="#94A3B8",
                                  point=alt.OverlayMarkDef(size=50, filled=True, color="#94A3B8")).encode(
        x=alt.X("when:O", sort=order, title=None, axis=alt.Axis(labelAngle=0, labelFontSize=10)),
        y=alt.Y("v:Q", title="페이스 (/km)" if pace else unit, axis=yaxis,
                scale=alt.Scale(zero=False, padding=10, reverse=pace)),
        tooltip=[alt.Tooltip("when:N", title="시점"), alt.Tooltip("t:N", title="중간 목표")])
    text = alt.Chart(d).mark_text(dy=-12, fontSize=11, color="#64748B").encode(
        x=alt.X("when:O", sort=order), y="v:Q", text="t:N")
    layers = [line, text]
    if current is not None and not pd.isna(current):
        now_txt = f"{int(current) // 60}'{int(current) % 60:02d}\"" if pace else f"{current:g}{unit}"
        now = alt.Chart(pd.DataFrame({"when": [order[0]], "v": [current], "t": [now_txt]}))
        layers.append(now.mark_point(size=180, filled=True, color="#F03E3E").encode(
            x=alt.X("when:O", sort=order), y="v:Q", tooltip=[alt.Tooltip("t:N", title="현재")]))
    return _finish(alt.layer(*layers), 200)


# =====================================================================
# 러닝 차트
# =====================================================================
PACE_LABEL = "floor(datum.value / 60) + \"'\" + (datum.value % 60 < 10 ? '0' : '') + floor(datum.value % 60) + '\"'"
DIST_SCALE = alt.Scale(domain=["3km", "5km", "기타"], range=[RUN_COLOR, "#7950F2", "#868E96"])


def run_pace_line(run: pd.DataFrame):
    """거리별 페이스 추이 (위로 갈수록 빠름)"""
    d = run.dropna(subset=["페이스초"]).copy()
    d["date"] = pd.to_datetime(d["날짜"])
    d["dist"] = d["구간"]
    d = d.rename(columns={"페이스초": "pace", "페이스": "pace_txt", "시간": "time", "거리(km)": "km"})
    d = d.sort_values("date")
    d["trend"] = d.groupby("dist")["pace"].transform(lambda x: x.rolling(5, min_periods=1, center=True).mean())
    base = alt.Chart(d).encode(
        x=alt.X("date:T", title=None, axis=alt.Axis(format="%m/%d")),
        y=alt.Y("pace:Q", title="페이스 (분/km)", scale=alt.Scale(zero=False, reverse=True),
                axis=alt.Axis(labelExpr=PACE_LABEL, tickCount=6)),
        color=alt.Color("dist:N", title=None, scale=DIST_SCALE),
    )
    points = base.mark_circle(size=42, opacity=0.55).encode(
        tooltip=[alt.Tooltip("date:T", title="날짜", format="%Y-%m-%d"), alt.Tooltip("km:Q", title="거리(km)"),
                 alt.Tooltip("time:N", title="시간"), alt.Tooltip("pace_txt:N", title="페이스")])
    trend = base.mark_line(strokeWidth=3, interpolate="monotone").encode(y="trend:Q")  # 최근 5회 이동평균
    return _finish(alt.layer(points, trend), 320)


def run_weekly_bar(weekly: pd.DataFrame, goal_km: float | None = None):
    """주별 러닝 거리 (+ 주간 목표선)"""
    d = weekly.rename(columns={"주차": "week", "거리": "km", "횟수": "runs"}).copy()
    d["label"] = pd.to_datetime(d["week"]).dt.strftime("%m/%d")
    order = list(d["label"])
    bars = alt.Chart(d).mark_bar(cornerRadiusTopLeft=5, cornerRadiusTopRight=5, color=RUN_COLOR).encode(
        x=alt.X("label:O", sort=order, title="주 시작일", axis=alt.Axis(labelAngle=0)),
        y=alt.Y("km:Q", title="주간 거리 (km)"),
        tooltip=[alt.Tooltip("label:N", title="주 시작일"), alt.Tooltip("km:Q", title="거리(km)", format=".1f"),
                 alt.Tooltip("runs:Q", title="러닝 횟수")],
    )
    layers = [bars]
    if goal_km:
        layers.append(alt.Chart(pd.DataFrame({"y": [goal_km]})).mark_rule(
            color="#F03E3E", strokeDash=[6, 4], size=2).encode(y="y:Q"))
        layers.append(alt.Chart(pd.DataFrame({"y": [goal_km], "t": [f"목표 {goal_km:g}km"]})).mark_text(
            align="left", dx=4, dy=-8, color="#F03E3E", fontWeight="bold").encode(y="y:Q", text="t:N", x=alt.value(0)))
    return _finish(alt.layer(*layers), 290)


def backtest_chart(table: pd.DataFrame):
    """백테스트: 가린 주의 실제 1RM(파랑) vs 예측(주황 점선)"""
    d = table.rename(columns={"주차": "week"}).copy()
    d["week"] = pd.to_datetime(d["week"])
    long = d.melt(id_vars=["week"], value_vars=["실제", "예측"], var_name="kind", value_name="kg")
    chart = alt.Chart(long).mark_line(point=alt.OverlayMarkDef(size=55, filled=True), strokeWidth=2.5).encode(
        x=alt.X("week:T", title="주 시작일", axis=alt.Axis(format="%m/%d", values=list(d["week"]))),
        y=alt.Y("kg:Q", title="추정 1RM (kg)", scale=alt.Scale(zero=False)),
        color=alt.Color("kind:N", title=None, scale=alt.Scale(domain=["실제", "예측"], range=[PRIMARY, "#F76707"])),
        strokeDash=alt.StrokeDash("kind:N", legend=None,
                                  scale=alt.Scale(domain=["실제", "예측"], range=[[1, 0], [5, 3]])),
        tooltip=[alt.Tooltip("week:T", title="주 시작일", format="%Y-%m-%d"), alt.Tooltip("kind:N", title="구분"),
                 alt.Tooltip("kg:Q", title="1RM(kg)", format=".1f")],
    )
    return _finish(chart, 230)
