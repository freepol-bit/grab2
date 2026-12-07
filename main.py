
from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import requests
import re
import os

app = FastAPI()

# 저장 폴더
TMP_DIR = "tmp"
os.makedirs(TMP_DIR, exist_ok=True)

app.mount("/tmp", StaticFiles(directory=TMP_DIR), name="tmp")


# WIPS URL
SESSION_URL = "https://sd.wips.co.kr/wipslink/api/dusdshtm.wips"
DATA_URL = "https://sd.wips.co.kr/wipslink/doc/docContJson.wips"


# 요청 모델
class PatentRequest(BaseModel):
    skey: str


# 텍스트 정제
def clean_text(raw_html):
    if not raw_html:
        return ""

    clean = re.sub(r'<[^>]*>', ' ', raw_html)
    clean = re.sub(r'\?.*?\?', '', clean)
    clean = re.sub(r'\s+', ' ', clean).strip()

    return clean


# 특허 데이터 수집
@app.post("/patent", response_class=PlainTextResponse)
def get_patent_data(request: PatentRequest):

    skey = request.skey.strip()

    if not re.fullmatch(r'[A-Za-z0-9_-]+', skey):
        raise HTTPException(
            status_code=400,
            detail="잘못된 SKEY입니다."
        )

    # 저장 파일 경로
    file_path = os.path.join(TMP_DIR, f"{skey}.html")

    # 1. 기존 파일 확인
    if os.path.exists(file_path):
        with open(file_path, "r", encoding="utf-8") as f:
            return f.read()

    # 2. 세션 생성
    session = requests.Session()

    headers = {
        "User-Agent": "Mozilla/5.0",
        "Accept": "application/json, text/javascript, */*",
        "Referer": "https://sd.wips.co.kr/",
    }

    session.headers.update(headers)

    try:
        # --------------------------------
        # STEP 1. GET 요청으로 세션 쿠키 획득
        # --------------------------------

        session_response = session.get(
            SESSION_URL,
            params={"skey": skey},
            timeout=20
        )

        session_response.raise_for_status()

        # JSESSIONID 확인
        cookies = session.cookies.get_dict()

        jsessionid = cookies.get("JSESSIONID")

        if not jsessionid:
            raise HTTPException(
                status_code=502,
                detail="WIPS 세션 쿠키(JSESSIONID)를 받지 못했습니다."
            )

        print("세션 생성 완료")
        print("JSESSIONID:", jsessionid)

        # --------------------------------
        # STEP 2. POST 요청으로 데이터 수집
        # --------------------------------

        tabs = ["DS", "AB", "CL"]
        raw = {}

        for tab in tabs:

            post_data = {
                "skey": skey,
                "tabGb": tab
            }

            resp = session.post(
                DATA_URL,
                data=post_data,
                timeout=20
            )

            resp.raise_for_status()

            raw[tab] = resp.json()

        # --------------------------------
        # STEP 3. 데이터 추출
        # --------------------------------

        ab = raw.get("AB", {})
        ds = raw.get("DS", {})
        cl = raw.get("CL", {})

        summary = ab.get("docPageSummaryRsltVO", {})

        # 제목
        title = "제목 없음"

        inv_ti_list = summary.get("invTiList", [])

        if inv_ti_list:
            title = clean_text(
                inv_ti_list[0].get("invTi")
            )

        # 공개번호
        pub_num = summary.get("mngNum") or "정보 없음"

        # 출원번호
        app_num = summary.get("applNum") or "정보 없음"

        # 요약
        abstract = "요약 정보가 없습니다."

        ab_list = summary.get("abList", [])

        if len(ab_list) > 1:
            abstract = clean_text(
                ab_list[1].get("ab")
            )

        # --------------------------------
        # STEP 4. 보고서 생성
        # --------------------------------

        lines = [
            "========================================",
            f" 특허 정보 보고서 (SKEY: {skey})",
            "========================================",
            f"제목    : {title}",
            f"공개번호: {pub_num}",
            f"출원번호: {app_num}",
            "\n[요약]",
            abstract,
            "\n[청구항]"
        ]

        # 청구항
        claims = [
            c.get("cl")
            for c in cl.get("clList", [])
            if c.get("cl")
        ]

        if claims:
            for i, claim in enumerate(claims, 1):
                lines.append(
                    f"제 {i}항: {clean_text(claim)}"
                )
        else:
            lines.append("청구항 정보가 없습니다.")

        # 상세설명
        lines.append("\n[상세설명]")

        description = [
            d.get("dtlDesc")
            for d in ds.get("descList", [])
            if d.get("dtlDesc")
        ]

        if description:
            for d in description:
                lines.append(clean_text(d))
        else:
            lines.append("상세설명 정보가 없습니다.")

        lines.append("\n--- 리포트 끝 ---")

        result_text = "\n".join(lines)

        # --------------------------------
        # STEP 5. 파일 저장
        # --------------------------------

        with open(file_path, "w", encoding="utf-8") as f:
            f.write(result_text)

        return result_text

    except HTTPException:
        raise

    except requests.RequestException as e:
        raise HTTPException(
            status_code=502,
            detail=f"WIPS 통신 오류: {str(e)}"
        )

    except ValueError as e:
        raise HTTPException(
            status_code=502,
            detail=f"WIPS JSON 파싱 오류: {str(e)}"
        )

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"데이터 처리 오류: {str(e)}"
        )

    finally:
        session.close()


@app.get("/", response_class=PlainTextResponse)
def root():
    return "POST /patent 로 SKEY를 전달하세요."
