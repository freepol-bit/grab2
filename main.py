
from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import requests
import re
import os

app = FastAPI()

# 저장용 폴더 설정
TMP_DIR = "tmp"
os.makedirs(TMP_DIR, exist_ok=True)

# 생성된 파일 접근
app.mount("/tmp", StaticFiles(directory=TMP_DIR), name="tmp")


# POST 요청 데이터 모델
class PatentRequest(BaseModel):
    skey: str


# 텍스트 정제 함수
def clean_text(raw_html):
    if not raw_html:
        return ""

    clean = re.sub(r'<[^>]*>', ' ', raw_html)
    clean = re.sub(r'\?.*?\?', '', clean)
    clean = re.sub(r'\s+', ' ', clean).strip()

    return clean


@app.get("/", response_class=PlainTextResponse)
def root():
    return "POST 방식으로 SKEY를 전달하세요."


@app.post("/patent", response_class=PlainTextResponse)
def get_patent_data(request: PatentRequest):

    skey = request.skey.strip()

    if not skey:
        raise HTTPException(status_code=400, detail="SKEY가 필요합니다.")

    # 저장 파일 경로
    file_path = os.path.join(TMP_DIR, f"{skey}.html")

    # 1. 이미 저장된 파일이 있는지 확인
    if os.path.exists(file_path):
        with open(file_path, "r", encoding="utf-8") as f:
            return f.read()

    # 2. 파일이 없으면 데이터 수집
    base_url = "https://sd.wips.co.kr/wipslink/doc/docContJson.wips"
    tabs = ["DS", "AB", "CL"]
    headers = {"User-Agent": "Mozilla/5.0"}

    raw = {}

    try:
        for tab in tabs:
            params = {
                "skey": skey,
                "tabGb": tab
            }

            resp = requests.get(
                base_url,
                params=params,
                headers=headers,
                timeout=15
            )

            resp.raise_for_status()
            raw[tab] = resp.json()

        ab = raw.get("AB", {})
        ds = raw.get("DS", {})
        cl = raw.get("CL", {})

        # 제목
        title = "제목 없음"

        try:
            inv_ti_list = (
                ab.get("docPageSummaryRsltVO", {})
                .get("invTiList", [])
            )

            if inv_ti_list:
                title = clean_text(inv_ti_list[0].get("invTi"))

        except Exception:
            pass

        # 공개번호 / 출원번호
        pub_num = (
            ab.get("docPageSummaryRsltVO", {})
            .get("mngNum") or "정보 없음"
        )

        app_num = (
            ab.get("docPageSummaryRsltVO", {})
            .get("applNum") or "정보 없음"
        )

        # 요약
        abstract = "요약 정보가 없습니다."

        try:
            ab_list = (
                ab.get("docPageSummaryRsltVO", {})
                .get("abList", [])
            )

            if len(ab_list) > 1:
                abstract = clean_text(ab_list[1].get("ab"))

        except Exception:
            pass

        # 보고서 생성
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

        # 3. 결과 저장
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(result_text)

        return result_text

    except requests.RequestException as e:
        raise HTTPException(
            status_code=502,
            detail=f"WIPS 데이터 요청 오류: {str(e)}"
        )

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"데이터 처리 중 오류 발생: {str(e)}"
        )
