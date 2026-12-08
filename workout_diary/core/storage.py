"""저장소 계층: 기록을 어디에 읽고 쓸지 결정한다.

- 구글 시트 모드: Streamlit 시크릿 [gsheets]에 시트 주소와 서비스 계정 키가 있으면 사용
    → Streamlit Cloud처럼 서버 파일이 재시작마다 초기화되는 환경에서도 기록이 남는다.
- 로컬 CSV 모드: 시크릿이 없으면 data/ 폴더의 CSV·JSON 파일을 그대로 사용 (내 PC 실행용)

표(테이블) 이름은 파일 이름과 같다: workout_log, exercises, running_log, inbody, settings
구글 시트에서는 같은 이름의 워크시트(탭)를 쓰고, 탭이 없으면 data/ 폴더의 파일 내용으로 처음 한 번 채운다.
"""
from __future__ import annotations

import hmac
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
SETTINGS_FILE = DATA_DIR / "settings.json"
SETTINGS_COLS = ["key", "value"]
DATE_COLS = ("날짜", "측정일")  # 시트에서 직접 입력하면 날짜가 숫자(일련번호)로 들어올 수 있어 변환
SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
CACHE_TTL = 600  # 초. 앱에서 저장하면 즉시 갱신되고, 시트를 직접 고친 내용은 최대 10분 뒤 반영
BACKUP_PREFIX = "backup_"  # 덮어쓰기 직전 내용을 보관하는 탭(로컬은 data/backup/ 폴더)
KST = timezone(timedelta(hours=9))


# =====================================================================
# 모드 판단
# =====================================================================
def _secrets() -> dict | None:
    """구글 시트 설정이 있으면 {'spreadsheet': ..., 'account': {...}}, 없으면 None"""
    try:
        # 시크릿 파일이 없을 때 st.secrets를 바로 열면 화면에 오류 상자가 뜨는 버전이 있어 먼저 확인
        if hasattr(st.secrets, "load_if_toml_exists") and not st.secrets.load_if_toml_exists():
            return None
        if "gsheets" not in st.secrets:
            return None
        sheet = st.secrets["gsheets"]
        if "service_account_json" in sheet:  # 키 파일(JSON) 내용을 그대로 붙여 넣은 경우
            raw = str(sheet["service_account_json"])
            try:  # 안내 문구 등이 앞뒤에 남아 있어도 { ... } 부분만 읽는다
                account = json.loads(raw[raw.find("{"): raw.rfind("}") + 1], strict=False)
            except json.JSONDecodeError as e:
                st.error("시크릿의 `service_account_json` 내용이 JSON 형식이 아니에요. "
                         "키 파일을 { 부터 } 까지 빠짐없이 붙여 넣었는지 확인해 주세요. "
                         f"(읽은 글자 수 {len(raw)}자, 오류 위치 {e.lineno}번째 줄 {e.colno}번째 칸: {e.msg})", icon="🚫")
                st.stop()
        elif "gcp_service_account" in st.secrets:  # 키 값을 TOML 항목으로 하나씩 옮겨 적은 경우
            account = dict(st.secrets["gcp_service_account"])
        else:
            return None
        return {"spreadsheet": str(sheet["spreadsheet"]).strip(), "account": account}
    except Exception:  # 시크릿 파일 자체가 없는 경우 (로컬 실행)
        return None
    return None


def use_gsheets() -> bool:
    return _secrets() is not None


def label() -> str:
    """사이드바에 보여 줄 저장 위치"""
    return "☁️ 구글 시트에 저장 중" if use_gsheets() else "💾 로컬 CSV 파일에 저장 중"


# =====================================================================
# 수정 권한 (비밀번호)
# =====================================================================
def edit_password() -> str | None:
    """시크릿 [auth] password. 없으면 None → 비밀번호 없이 누구나 저장 가능 (내 PC 실행용)"""
    try:
        if hasattr(st.secrets, "load_if_toml_exists") and not st.secrets.load_if_toml_exists():
            return None
        if "auth" in st.secrets and str(st.secrets["auth"].get("password", "")).strip():
            return str(st.secrets["auth"]["password"]).strip()
    except Exception:
        return None
    return None


def check_password(text: str) -> bool:
    pw = edit_password()
    return pw is not None and hmac.compare_digest(text.strip().encode(), pw.encode())


# =====================================================================
# 로컬 CSV
# =====================================================================
def _csv_path(name: str) -> Path:
    return DATA_DIR / f"{name}.csv"


def _mtime(path: Path) -> float:
    return path.stat().st_mtime if path.exists() else 0.0


@st.cache_data(show_spinner=False)
def _read_csv(path_str: str, mtime: float, columns: tuple) -> pd.DataFrame:
    """파일 수정 시각(mtime)을 캐시 키에 넣어 저장하면 자동으로 다시 읽는다"""
    path = Path(path_str)
    if not path.exists():
        return pd.DataFrame(columns=list(columns))
    return pd.read_csv(path, encoding="utf-8-sig")


def _local_table(name: str, columns: list[str]) -> pd.DataFrame:
    path = _csv_path(name)
    return _read_csv(str(path), _mtime(path), tuple(columns)).copy()


def _local_settings() -> dict:
    if not SETTINGS_FILE.exists():
        return {}
    return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))


# =====================================================================
# 구글 시트
# =====================================================================
@st.cache_resource(show_spinner=False)
def _spreadsheet(spreadsheet: str, account_json: str):
    import gspread  # 로컬 CSV 모드에서는 설치하지 않아도 되도록 여기서 불러온다

    client = gspread.service_account_from_dict(json.loads(account_json), scopes=SCOPES)
    if spreadsheet.startswith("http"):
        return client.open_by_url(spreadsheet)
    return client.open_by_key(spreadsheet)


def _book():
    cfg = _secrets()
    try:
        return _spreadsheet(cfg["spreadsheet"], json.dumps(cfg["account"], sort_keys=True))
    except Exception as e:  # 권한·주소 오류는 원인을 화면에 알려 주고 멈춘다
        st.error(
            "구글 시트에 연결하지 못했어요. 시크릿의 시트 주소가 맞는지, 시트를 서비스 계정 이메일"
            f"(`{cfg['account'].get('client_email', '?')}`)에 **편집자**로 공유했는지 확인해 주세요.\n\n"
            f"오류 내용: `{type(e).__name__}: {e}`", icon="🚫")
        st.stop()


def _cell(v):
    """DataFrame 값 → 시트에 쓸 값 (빈 값은 빈 칸, numpy 숫자는 파이썬 숫자로)"""
    if v is None or (isinstance(v, float) and np.isnan(v)) or v is pd.NaT:
        return ""
    if isinstance(v, np.generic):
        v = v.item()
        if isinstance(v, float) and np.isnan(v):
            return ""
    if isinstance(v, date):
        return v.isoformat()
    return v


def _rows(df: pd.DataFrame) -> list[list]:
    return [[_cell(v) for v in row] for row in df.itertuples(index=False, name=None)]


def _serial_to_date(v):
    """시트 날짜 일련번호(예: 46349) → '2026-11-23'. 글자로 된 날짜는 그대로 둔다"""
    if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0:
        return (date(1899, 12, 30) + timedelta(days=int(v))).isoformat()
    return v


def _worksheet(name: str, columns: list[str]):
    """워크시트를 가져오고, 없으면 만들어 data/ 폴더의 기존 기록으로 처음 한 번 채운다"""
    import gspread

    book = _book()
    try:
        return book.worksheet(name)
    except gspread.exceptions.WorksheetNotFound:
        pass
    if name == "settings":
        seed = pd.DataFrame([[k, json.dumps(v, ensure_ascii=False)] for k, v in _local_settings().items()],
                            columns=SETTINGS_COLS)
    else:
        seed = _local_table(name, columns)
        seed = seed[[c for c in columns if c in seed.columns]].reindex(columns=columns)
    values = [columns] + _rows(seed)
    ws = book.add_worksheet(title=name, rows=max(len(values), 100), cols=len(columns))
    ws.update(values=values, range_name="A1", value_input_option="RAW")
    return ws


@st.cache_data(ttl=CACHE_TTL, show_spinner="구글 시트에서 기록을 불러오는 중...")
def _read_sheet(name: str, columns: tuple) -> pd.DataFrame:
    ws = _worksheet(name, list(columns))
    values = ws.get_all_values(value_render_option="UNFORMATTED_VALUE")
    if not values:
        return pd.DataFrame(columns=list(columns))
    header, body = [str(h).strip() for h in values[0]], values[1:]
    df = pd.DataFrame(body, columns=header)
    df = df.loc[:, [h for h in header if h]]  # 이름 없는 열 제거
    df = df.replace("", np.nan).dropna(how="all")  # CSV처럼 빈 칸은 NaN, 완전히 빈 행은 제거
    for c in DATE_COLS:
        if c in df.columns:
            df[c] = df[c].map(_serial_to_date)
    return df.reindex(columns=list(columns)).reset_index(drop=True)


def _clear_cache() -> None:
    _read_sheet.clear()


# =====================================================================
# 외부에서 쓰는 함수
# =====================================================================
def read_table(name: str, columns: list[str]) -> pd.DataFrame:
    """표 전체 읽기 (인덱스 = 0부터 시작하는 행 번호, 수정·삭제 시 사용)"""
    if use_gsheets():
        return _read_sheet(name, tuple(columns)).copy()
    return _local_table(name, columns)


def _now() -> str:
    return datetime.now(KST).strftime("%Y-%m-%d %H:%M:%S")


def _backup_sheet(book, name: str, values: list[list]) -> None:
    """덮어쓰기 직전 내용을 backup_<표이름> 탭에 통째로 복사 (가장 최근 1회분 보관).
    맨 오른쪽에 백업 시각 열을 붙여 언제 내용인지 알 수 있게 한다."""
    import gspread

    if len(values) <= 1:  # 머리글뿐이면 보관할 내용이 없다
        return
    width = max(len(r) for r in values)
    rows = [list(r) + [""] * (width - len(r)) for r in values]
    rows[0] = rows[0] + ["백업 시각"]
    rows[1:] = [r + [_now()] for r in rows[1:]]
    title = BACKUP_PREFIX + name
    try:
        bws = book.worksheet(title)
        bws.clear()
        bws.resize(rows=len(rows), cols=width + 1)
    except gspread.exceptions.WorksheetNotFound:
        bws = book.add_worksheet(title=title, rows=len(rows), cols=width + 1)
    bws.update(values=rows, range_name="A1", value_input_option="RAW")


def _backup_local(name: str) -> None:
    src = SETTINGS_FILE if name == "settings" else _csv_path(name)
    if src.exists():
        dst = DATA_DIR / "backup"
        dst.mkdir(exist_ok=True)
        (dst / src.name).write_bytes(src.read_bytes())


def write_table(name: str, df: pd.DataFrame, columns: list[str]) -> None:
    """표 전체 덮어쓰기 (수정·삭제·정렬 후 저장). 덮어쓰기 전에 기존 내용을 백업한다."""
    df = df.reindex(columns=columns)
    if use_gsheets():
        ws = _worksheet(name, columns)
        _backup_sheet(_book(), name, ws.get_all_values(value_render_option="UNFORMATTED_VALUE"))
        values = [columns] + _rows(df)
        ws.clear()
        ws.resize(rows=max(len(values), 2), cols=len(columns))
        ws.update(values=values, range_name="A1", value_input_option="RAW")
        _clear_cache()
    else:
        DATA_DIR.mkdir(exist_ok=True)
        _backup_local(name)
        df.to_csv(_csv_path(name), index=False, encoding="utf-8-sig")


def append_rows(name: str, df: pd.DataFrame, columns: list[str]) -> None:
    """맨 아래에 행 추가 (기록 1건 저장처럼 자주 하는 작업은 전체를 다시 쓰지 않는다)"""
    df = df.reindex(columns=columns)
    if use_gsheets():
        _worksheet(name, columns).append_rows(_rows(df), value_input_option="RAW")
        _clear_cache()
    else:  # 행 추가는 기존 내용을 지우지 않으므로 백업 없이 바로 저장
        DATA_DIR.mkdir(exist_ok=True)
        pd.concat([read_table(name, columns), df], ignore_index=True).reindex(columns=columns).to_csv(
            _csv_path(name), index=False, encoding="utf-8-sig")


def read_settings() -> dict:
    if not use_gsheets():
        return _local_settings()
    df = _read_sheet("settings", tuple(SETTINGS_COLS))
    out = {}
    for k, v in zip(df["key"], df["value"]):
        if pd.isna(k):
            continue
        try:
            out[str(k)] = json.loads(v) if isinstance(v, str) else v
        except json.JSONDecodeError:
            out[str(k)] = v
    return out


def write_settings(settings: dict) -> None:
    if use_gsheets():
        df = pd.DataFrame([[k, json.dumps(v, ensure_ascii=False)] for k, v in settings.items()],
                          columns=SETTINGS_COLS)
        write_table("settings", df, SETTINGS_COLS)
    else:
        DATA_DIR.mkdir(exist_ok=True)
        _backup_local("settings")
        SETTINGS_FILE.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")
