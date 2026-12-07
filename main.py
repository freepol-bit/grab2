
from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import requests
import re
import os

app = FastAPI()

# ========================================
# 1. 저장 폴더 설정
# ========================================

TMP_DIR = "tmp"
os.makedirs(TMP_DIR, exist_ok=True)

app.mount("/tmp", StaticFiles(directory=TMP_DIR), name="tmp")


# ========================================
# 2. WIPS URL 설정
# ========================================

# 세션 생성용 GET URL
SESSION_URL = "https://sd.wips.co.kr/wipslink/api/dusdshtm.wips"

# 특허 데이터 조회용 POST URL
DATA_URL = "https://sd.wips.co.kr/wipslink/doc/docContJson.wips"


# ========================================
# 3. POST 요청 데이터 모델
# ========================================

class PatentRequest(BaseModel):
    skey: str


# ========================================
# 4. 텍스트 정제 함수
# ========================================

def clean_text(raw_html):

    if not raw_html:
        return ""

    clean = re.sub(r'<[^>]*>', ' ', raw_html)
    clean = re.sub(r'\?.*?\?', '', clean)
    clean = re.sub(r'\s+', ' ', clean).strip()

    return clean


# ========================================
# 5. 특허 데이터 조회 API
# ========================================

@app.post("/patent", response_class=PlainTextResponse)
def get_patent_data(request: PatentRequest):

    skey = request.skey.strip()

    # SKEY 검증
    if not re.fullmatch(r'[A-Za-z0-9_-]+', skey):
        raise HTTPException(
            status_code=400,
            detail="잘못된 SKEY입니다."
        )

    # 저장 파일 경로
    file_path = os.path.join(TMP_DIR, f"{skey}.html")

    # ------------------------------------
    # STEP 1. 기존 파일 확인
    # ------------------------------------

    if os.path.exists(file_path):

        with open(file_path, "r", encoding="utf-8") as f:
            return f.read()

    # ------------------------------------
    # STEP 2. WIPS 세션 생성
    # ------------------------------------

    session = requests.Session()

    headers = {
        "User-Agent": "Mozilla/5.0",
        "Accept": "application/json, text/javascript, */*",
        "Referer": "https://sd.wips.co.kr/"
    }

    session.headers.update(headers)

    try:

        # GET 요청으로 JSESSIONID 획득
        session_response = session.get(
            SESSION_URL,
            params={
                "skey": skey
            },
            timeout=20
        )

        session_response.raise_for_status()

        # JSESSIONID 확인
        jsessionid = session.cookies.get("JSESSIONID")

        if not jsessionid:

            raise HTTPException(
                status_code=502,
                detail="WIPS JSESSIONID 쿠키를 받지 못했습니다."
            )

        print("================================")
        print("WIPS 세션 생성 완료")
        print("JSESSIONID 획득 완료")
        print("================================")

        # ------------------------------------
        # STEP 3. POST 방식으로 데이터 조회
        # skey, tabGb는 Query String으로 전달
        # ------------------------------------

        tabs = ["DS", "AB", "CL"]

        raw = {}

        for tab in tabs:

            post_params = {
                "skey": skey,
                "tabGb": tab
            }

            resp = session.post(
                DATA_URL,
                params=post_params,
                timeout=20
            )

            resp.raise_for_status()

            # JSON 데이터 저장
            raw[tab] = resp.json()

            print(f"WIPS 데이터 수집 완료: {tab}")

        # ------------------------------------
        # STEP 4. 데이터 분리
        # ------------------------------------

        ab = raw.get("AB", {})
        ds = raw.get("DS", {})
        cl = raw.get("CL", {})

        summary = ab.get("docPageSummaryRsltVO", {})

        # ------------------------------------
        # STEP 5. 제목 추출
        # ------------------------------------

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

        # ------------------------------------
        # STEP 6. 요약 추출
        # ------------------------------------

        abstract = "요약 정보가 없습니다."

        ab_list = summary.get("abList", [])

        if len(ab_list) > 1:

            abstract = clean_text(
                ab_list[1].get("ab")
            )

        # ------------------------------------
        # STEP 7. 보고서 생성
        # ------------------------------------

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

        # ------------------------------------
        # STEP 8. 청구항 추출
        # ------------------------------------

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

        # ------------------------------------
        # STEP 9. 상세설명 추출
        # ------------------------------------

        lines.append("\n[상세설명]")

        description = [
            d.get("dtlDesc")
            for d in ds.get("descList", [])
            if d.get("dtlDesc")
        ]

        if description:

            for d in description:

                lines.append(
                    clean_text(d)
                )

        else:

            lines.append("상세설명 정보가 없습니다.")

        lines.append("\n--- 리포트 끝 ---")

        # 최종 보고서
        result_text = "\n".join(lines)

        # ------------------------------------
        # STEP 10. 파일 저장
        # ------------------------------------

        with open(file_path, "w", encoding="utf-8") as f:

            f.write(result_text)

        print("================================")
        print("특허 보고서 생성 완료")
        print(f"파일: {file_path}")
        print("================================")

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


# ========================================
# 6. 기본 페이지
# ========================================

@app.get("/{skey}", response_class=PlainTextResponse)
def get_patent_by_url(skey: str):

    return get_patent_data(PatentRequest(skey=skey))
