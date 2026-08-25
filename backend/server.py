from fastapi import FastAPI, APIRouter, HTTPException, Depends, UploadFile, File, Form, Header, Query, Request, Response
from fastapi.responses import StreamingResponse
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
import razorpay
import os
import io
import resend
import hmac
import hashlib
import secrets
import re
import json
import logging
import uuid
import requests
import re
import math
from collections import Counter
from pathlib import Path
from pydantic import BaseModel, Field
from typing import List, Optional
from datetime import datetime, timezone, timedelta

from emergentintegrations.llm.chat import LlmChat, UserMessage
from emergentintegrations.payments.stripe.checkout import StripeCheckout, CheckoutSessionRequest
from pymongo import ReturnDocument
import httpx
import asyncio

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ['DB_NAME']]

EMERGENT_LLM_KEY = os.environ.get('EMERGENT_LLM_KEY')
STRIPE_API_KEY = os.environ.get('STRIPE_API_KEY', 'sk_test_emergent')
STORAGE_URL = "https://integrations.emergentagent.com/objstore/api/v1/storage"
APP_NAME = "buildguard"
CLAUDE_MODEL = "claude-sonnet-4-6"

app = FastAPI()
api_router = APIRouter(prefix="/api")

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# ----------------------- Object Storage -----------------------
storage_key = None

def init_storage():
    global storage_key
    if storage_key:
        return storage_key
    resp = requests.post(f"{STORAGE_URL}/init", json={"emergent_key": EMERGENT_LLM_KEY}, timeout=30)
    resp.raise_for_status()
    storage_key = resp.json()["storage_key"]
    return storage_key

def put_object(path: str, data: bytes, content_type: str) -> dict:
    key = init_storage()
    resp = requests.put(f"{STORAGE_URL}/objects/{path}",
                        headers={"X-Storage-Key": key, "Content-Type": content_type},
                        data=data, timeout=120)
    resp.raise_for_status()
    return resp.json()

def get_object(path: str):
    key = init_storage()
    resp = requests.get(f"{STORAGE_URL}/objects/{path}", headers={"X-Storage-Key": key}, timeout=60)
    resp.raise_for_status()
    return resp.content, resp.headers.get("Content-Type", "application/octet-stream")

MIME_TYPES = {
    "jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "gif": "image/gif",
    "webp": "image/webp", "pdf": "application/pdf", "csv": "text/csv", "txt": "text/plain",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "xls": "application/vnd.ms-excel",
}

# ----------------------- Document text extraction -----------------------
def extract_text(data: bytes, ext: str, filename: str) -> str:
    ext = ext.lower()
    try:
        if ext == "pdf":
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(data))
            text = "\n".join((p.extract_text() or "") for p in reader.pages[:30])
            return text.strip()[:8000]
        if ext in ("csv", "txt"):
            return data.decode("utf-8", errors="ignore")[:8000]
        if ext in ("xlsx", "xls"):
            from openpyxl import load_workbook
            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            out = []
            for ws in wb.worksheets:
                out.append(f"# Sheet: {ws.title}")
                for i, row in enumerate(ws.iter_rows(values_only=True)):
                    if i > 200:
                        break
                    out.append("\t".join("" if c is None else str(c) for c in row))
            return "\n".join(out)[:8000]
    except Exception as e:
        logger.warning(f"extract_text failed for {filename}: {e}")
    return ""

# ----------------------- NCIS Knowledge Base -----------------------
NCIS_DIR = ROOT_DIR / "ncis"
STOPWORDS = set("a an the of to in on for and or is are was were be been being with without as at by from this that these those it its into your you my we our their his her they them do does can could should would will shall may might must not no nor what which who whom how when where why all any more most such only own same than too very".split())
NCIS_SECTIONS = []
NCIS_DF = Counter()

def _tokenize(text):
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if len(t) > 2 and t not in STOPWORDS]

def load_ncis():
    global NCIS_SECTIONS, NCIS_DF
    NCIS_SECTIONS = []
    NCIS_DF = Counter()
    if not NCIS_DIR.exists():
        return
    for path in sorted(NCIS_DIR.rglob("*.md")):
        rel = path.relative_to(NCIS_DIR)
        category = rel.parts[0] if len(rel.parts) > 1 else "General"
        title = path.stem
        content = path.read_text(encoding="utf-8")
        for part in re.split(r"\n(?=#)", content):
            lines = part.strip().split("\n", 1)
            heading = lines[0].lstrip("# ").strip()
            body = lines[1].strip() if len(lines) > 1 else ""
            text = (heading + ". " + body).strip()
            if len(text) < 40:
                continue
            tf = Counter(_tokenize(title + " " + text))
            if not tf:
                continue
            NCIS_SECTIONS.append({"category": category, "title": title, "heading": heading, "text": text, "tf": tf})
    for s in NCIS_SECTIONS:
        for term in s["tf"]:
            NCIS_DF[term] += 1
    logger.info(f"NCIS loaded: {len(NCIS_SECTIONS)} sections")

def ncis_search(query, k=4):
    q_counts = Counter(_tokenize(query))
    if not q_counts or not NCIS_SECTIONS:
        return []
    N = len(NCIS_SECTIONS)
    results = []
    for s in NCIS_SECTIONS:
        score = 0.0
        for term, qc in q_counts.items():
            if term in s["tf"]:
                idf = math.log(1 + N / (1 + NCIS_DF[term]))
                score += qc * s["tf"][term] * idf
        if score > 0:
            norm = math.sqrt(sum(v * v for v in s["tf"].values())) or 1.0
            results.append((score / norm, s))
    results.sort(key=lambda x: x[0], reverse=True)
    return results[:k]

load_ncis()

# ----------------------- Models -----------------------
class ProjectCreate(BaseModel):
    name: str
    city: str
    plot_area: float
    plot_unit: str = "sqft"
    ground_coverage: Optional[int] = None  # percentage, e.g. 60
    floors: int = 1
    basement: int = 0
    stage: str = "new"  # new | under_construction
    budget: Optional[float] = None
    construction_type: str = "residential"
    notes: Optional[str] = ""

UNIT_TO_SQFT = {"sqft": 1.0, "sqyd": 9.0, "sqm": 10.7639}

def compute_construction_area(plot_area: float, plot_unit: str, ground_coverage, floors: int, basement: int):
    plot_sqft = plot_area * UNIT_TO_SQFT.get(plot_unit, 1.0)
    gc = (ground_coverage if ground_coverage else 100) / 100.0
    gfa = plot_sqft * gc
    above = gfa * max(int(floors or 1), 1)
    base = gfa * max(int(basement or 0), 0)
    return {
        "plot_area_sqft": round(plot_sqft),
        "ground_floor_area": round(gfa),
        "above_ground_area": round(above),
        "basement_area": round(base),
        "est_construction_area": round(above + base),
    }

class ConsultationCreate(BaseModel):
    project_id: str
    mode: str  # online | site
    preferred_date: str
    phone: str
    message: Optional[str] = ""

class ChatRequest(BaseModel):
    project_id: str
    message: str

class PublicChatRequest(BaseModel):
    session_id: str
    message: str

class ContactCreate(BaseModel):
    name: str
    email: str
    phone: Optional[str] = ""
    message: str

# ----------------------- Auth -----------------------
async def ensure_crn(user_id: str):
    existing = await db.users.find_one({"user_id": user_id}, {"_id": 0, "crn": 1})
    if existing and existing.get("crn"):
        return existing["crn"]
    c = await db.counters.find_one_and_update({"_id": "crn"}, {"$inc": {"seq": 1}},
        upsert=True, return_document=ReturnDocument.AFTER)
    seq = c.get("seq", 1101)
    if seq < 1101:
        seq = 1101
    crn = f"NAI{seq}"
    await db.users.update_one({"user_id": user_id}, {"$set": {"crn": crn, "plan_tier": "AI Starter"}})
    return crn

async def get_current_user(request: Request, authorization: Optional[str] = Header(None)):
    token = request.cookies.get("session_token")
    if not token and authorization and authorization.startswith("Bearer "):
        token = authorization.split(" ", 1)[1]
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    session = await db.user_sessions.find_one({"session_token": token}, {"_id": 0})
    if not session:
        raise HTTPException(status_code=401, detail="Invalid session")
    expires_at = session["expires_at"]
    if isinstance(expires_at, str):
        expires_at = datetime.fromisoformat(expires_at)
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at < datetime.now(timezone.utc):
        raise HTTPException(status_code=401, detail="Session expired")
    user = await db.users.find_one({"user_id": session["user_id"]}, {"_id": 0})
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    if not user.get("crn"):
        user["crn"] = await ensure_crn(user["user_id"])
        user["plan_tier"] = "AI Starter"
    return user

@api_router.post("/auth/session")
async def create_session(response: Response, x_session_id: str = Header(None)):
    if not x_session_id:
        raise HTTPException(status_code=400, detail="Missing session id")
    r = requests.get("https://demobackend.emergentagent.com/auth/v1/env/oauth/session-data",
                     headers={"X-Session-ID": x_session_id}, timeout=30)
    if r.status_code != 200:
        raise HTTPException(status_code=401, detail="Invalid session id")
    data = r.json()
    email = data["email"]
    existing = await db.users.find_one({"email": email}, {"_id": 0})
    if existing:
        user_id = existing["user_id"]
        await db.users.update_one({"user_id": user_id},
                                  {"$set": {"name": data.get("name"), "picture": data.get("picture")}})
    else:
        user_id = f"user_{uuid.uuid4().hex[:12]}"
        await db.users.insert_one({
            "user_id": user_id, "email": email, "name": data.get("name"),
            "picture": data.get("picture"), "created_at": datetime.now(timezone.utc).isoformat()
        })
    await ensure_crn(user_id)
    session_token = data["session_token"]
    expires_at = datetime.now(timezone.utc) + timedelta(days=7)
    await db.user_sessions.insert_one({
        "user_id": user_id, "session_token": session_token,
        "expires_at": expires_at.isoformat(), "created_at": datetime.now(timezone.utc).isoformat()
    })
    response.set_cookie("session_token", session_token, httponly=True, secure=True,
                        samesite="none", path="/", max_age=7 * 24 * 60 * 60)
    return {"user_id": user_id, "email": email, "name": data.get("name"), "picture": data.get("picture")}

@api_router.get("/auth/me")
async def auth_me(user=Depends(get_current_user)):
    return {"user_id": user["user_id"], "email": user["email"], "name": user.get("name"),
            "picture": user.get("picture"), "crn": user.get("crn"), "plan_tier": user.get("plan_tier", "AI Starter"),
            "mobile": user.get("mobile"), "mobile_verified": bool(user.get("mobile_verified"))}

class MobileBody(BaseModel):
    mobile: str
class MobileVerifyBody(BaseModel):
    mobile: str
    code: str

@api_router.post("/auth/mobile/request-otp")
async def auth_mobile_request(body: MobileBody, user=Depends(get_current_user)):
    await _otp_request_core(body.mobile)
    return {"sent": True}

@api_router.post("/auth/mobile/verify-otp")
async def auth_mobile_verify(body: MobileVerifyBody, user=Depends(get_current_user)):
    national = await _otp_verify_core(body.mobile, body.code)
    await db.users.update_one({"user_id": user["user_id"]}, {"$set": {"mobile": national, "mobile_verified": True}})
    return {"ok": True, "mobile": national, "mobile_verified": True}

@api_router.post("/auth/logout")
async def logout(response: Response, request: Request):
    token = request.cookies.get("session_token")
    if token:
        await db.user_sessions.delete_one({"session_token": token})
    response.delete_cookie("session_token", path="/")
    return {"ok": True}

# ----------------------- Projects -----------------------
def project_public(p):
    return {k: v for k, v in p.items() if k != "_id"}

@api_router.post("/projects")
async def create_project(body: ProjectCreate, user=Depends(get_current_user)):
    pid = str(uuid.uuid4())
    areas = compute_construction_area(body.plot_area, body.plot_unit, body.ground_coverage, body.floors, body.basement)
    doc = {
        "id": pid, "user_id": user["user_id"], **body.model_dump(), **areas,
        "report": None, "created_at": datetime.now(timezone.utc).isoformat(),
    }
    await db.projects.insert_one(doc)
    return project_public(doc)

@api_router.get("/projects")
async def list_projects(user=Depends(get_current_user)):
    projects = await db.projects.find({"user_id": user["user_id"]}, {"_id": 0}).sort("created_at", -1).to_list(200)
    for p in projects:
        p["doc_count"] = await db.documents.count_documents({"project_id": p["id"], "is_deleted": False})
    return projects

@api_router.get("/projects/{project_id}")
async def get_project(project_id: str, user=Depends(get_current_user)):
    p = await db.projects.find_one({"id": project_id, "user_id": user["user_id"]}, {"_id": 0})
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    return p

@api_router.delete("/projects/{project_id}")
async def delete_project(project_id: str, user=Depends(get_current_user)):
    await db.projects.delete_one({"id": project_id, "user_id": user["user_id"]})
    await db.documents.update_many({"project_id": project_id}, {"$set": {"is_deleted": True}})
    return {"ok": True}

# ----------------------- Documents -----------------------
@api_router.post("/projects/{project_id}/documents")
async def upload_document(project_id: str, category: str = Form("other"),
                          file: UploadFile = File(...), user=Depends(get_current_user)):
    p = await db.projects.find_one({"id": project_id, "user_id": user["user_id"]}, {"_id": 0})
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    ext = file.filename.split(".")[-1].lower() if "." in file.filename else "bin"
    data = await file.read()
    path = f"{APP_NAME}/uploads/{user['user_id']}/{uuid.uuid4()}.{ext}"
    ctype = file.content_type or MIME_TYPES.get(ext, "application/octet-stream")
    result = put_object(path, data, ctype)
    extracted = extract_text(data, ext, file.filename)
    doc = {
        "id": str(uuid.uuid4()), "project_id": project_id, "user_id": user["user_id"],
        "storage_path": result["path"], "original_filename": file.filename,
        "category": category, "content_type": ctype, "size": result.get("size", len(data)),
        "extracted_text": extracted, "is_deleted": False,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    await db.documents.insert_one(doc)
    return {k: v for k, v in doc.items() if k not in ("_id", "extracted_text")}

@api_router.get("/projects/{project_id}/documents")
async def list_documents(project_id: str, user=Depends(get_current_user)):
    docs = await db.documents.find({"project_id": project_id, "user_id": user["user_id"], "is_deleted": False},
                                   {"_id": 0, "extracted_text": 0}).sort("created_at", -1).to_list(200)
    return docs

@api_router.delete("/documents/{doc_id}")
async def delete_document(doc_id: str, user=Depends(get_current_user)):
    await db.documents.update_one({"id": doc_id, "user_id": user["user_id"]}, {"$set": {"is_deleted": True}})
    return {"ok": True}

@api_router.get("/documents/{doc_id}/download")
async def download_document(doc_id: str, request: Request, authorization: Optional[str] = Header(None), auth: Optional[str] = Query(None)):
    token = request.cookies.get("session_token") or auth or (authorization.split(" ", 1)[1] if authorization and authorization.startswith("Bearer ") else None)
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    session = await db.user_sessions.find_one({"session_token": token}, {"_id": 0})
    if not session:
        raise HTTPException(status_code=401, detail="Invalid session")
    record = await db.documents.find_one({"id": doc_id, "user_id": session["user_id"], "is_deleted": False}, {"_id": 0})
    if not record:
        raise HTTPException(status_code=404, detail="File not found")
    data, ctype = get_object(record["storage_path"])
    return Response(content=data, media_type=record.get("content_type", ctype))

# ----------------------- AI Report -----------------------
REPORT_SYSTEM = """You are Nirmantra.ai, an expert construction cost consultant and civil engineer specializing in independent residential home construction in India. You analyze project details and uploaded documents (floor plans, BOQ, quotations, soil reports) and produce a rigorous Construction Health Report.

You MUST respond with ONLY a valid JSON object (no markdown, no code fences) with this exact schema:
{
  "overall_score": <integer 0-100, holistic project health>,
  "score_label": "<one of: Excellent, Good, Needs Attention, At Risk>",
  "summary": "<2-3 sentence executive summary>",
  "estimated_cost": {
    "total_inr": <integer, total estimated construction cost in INR>,
    "per_sqft_inr": <integer, cost per sqft in INR>,
    "basis": "<one line on how this was derived>"
  },
  "optimizations": [ {"title": "<short>", "detail": "<one sentence>", "potential_saving_inr": <integer or 0>} ],
  "risks": [ {"title": "<short>", "severity": "<high|medium|low>", "detail": "<one sentence>"} ],
  "next_steps": [ "<actionable step>" ],
  "cost_breakdown": [ {"category": "<e.g. Foundation, Structure, Finishing>", "amount_inr": <integer>, "percent": <integer>} ]
}
Use realistic India-specific 2026 market rates (typically Rs 1600-2500/sqft for standard, higher for premium). Provide 3-5 optimizations, 3-5 risks, 4-6 next steps, and 5-7 cost_breakdown categories that sum to the total. If documents are sparse, base estimates on plot area, floors, budget and city, and flag missing information as risks."""

@api_router.post("/projects/{project_id}/generate-report")
async def generate_report(project_id: str, user=Depends(get_current_user)):
    p = await db.projects.find_one({"id": project_id, "user_id": user["user_id"]}, {"_id": 0})
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    docs = await db.documents.find({"project_id": project_id, "is_deleted": False}, {"_id": 0}).to_list(50)
    doc_context = ""
    for d in docs:
        header = f"\n\n=== Document: {d['original_filename']} (category: {d['category']}) ==="
        if d.get("extracted_text"):
            doc_context += header + "\n" + d["extracted_text"]
        else:
            doc_context += header + "\n[Image or binary file, filename indicates: " + d['category'] + "]"

    prompt = f"""Analyze this home construction project and produce the Construction Health Report JSON.

PROJECT DETAILS:
- Name: {p['name']}
- City: {p['city']}, India
- Plot area: {p['plot_area']} {p['plot_unit']}
- Estimated construction area: {p.get('est_construction_area') or 'n/a'} sqft
- Floors: {p['floors']}
- Construction type: {p['construction_type']}
- Owner's budget: {('Rs %s' % format(p['budget'], ',.0f')) if p.get('budget') else 'Not specified'}
- Owner notes: {p.get('notes') or 'None'}

UPLOADED DOCUMENTS:{doc_context or ' None uploaded yet.'}"""

    chat = LlmChat(api_key=EMERGENT_LLM_KEY, session_id=f"report_{project_id}",
                   system_message=REPORT_SYSTEM).with_model("anthropic", CLAUDE_MODEL)
    try:
        raw = await chat.send_message(UserMessage(text=prompt))
    except Exception as e:
        logger.error(f"LLM report error: {e}")
        raise HTTPException(status_code=502, detail="AI report generation failed")
    text = raw.strip()
    if text.startswith("```"):
        text = text.split("```", 2)[1]
        if text.startswith("json"):
            text = text[4:]
        text = text.strip().rstrip("`").strip()
    try:
        report = json.loads(text)
    except Exception:
        try:
            start, end = text.find("{"), text.rfind("}")
            report = json.loads(text[start:end + 1])
        except Exception as e:
            logger.error(f"report JSON parse failed: {e}")
            raise HTTPException(status_code=502, detail="AI returned an unreadable report. Please try again.")
    report["generated_at"] = datetime.now(timezone.utc).isoformat()
    await db.projects.update_one({"id": project_id}, {"$set": {"report": report}})
    return report

# ----------------------- AI Chat (streaming) -----------------------
@api_router.get("/projects/{project_id}/chat")
async def get_chat(project_id: str, user=Depends(get_current_user)):
    msgs = await db.chat_messages.find({"project_id": project_id, "user_id": user["user_id"]},
                                       {"_id": 0}).sort("created_at", 1).to_list(500)
    return msgs

@api_router.post("/chat")
async def chat(body: ChatRequest, user=Depends(get_current_user)):
    p = await db.projects.find_one({"id": body.project_id, "user_id": user["user_id"]}, {"_id": 0})
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    await db.chat_messages.insert_one({
        "id": str(uuid.uuid4()), "project_id": body.project_id, "user_id": user["user_id"],
        "role": "user", "content": body.message, "created_at": datetime.now(timezone.utc).isoformat()
    })
    history = await db.chat_messages.find({"project_id": body.project_id, "user_id": user["user_id"]},
                                          {"_id": 0}).sort("created_at", 1).to_list(500)
    report = p.get("report")
    context = f"Project: {p['name']} in {p['city']}, {p['plot_area']} {p['plot_unit']}, {p['floors']} floor(s)" + (f", budget Rs {p['budget']:,.0f}." if p.get('budget') else ".")
    if report:
        context += f" Health score: {report.get('overall_score')}. Estimated cost: Rs {report.get('estimated_cost', {}).get('total_inr', 0):,.0f}."
    docs = await db.documents.find({"project_id": body.project_id, "is_deleted": False}, {"_id": 0}).sort("created_at", -1).to_list(20)
    doc_context = ""
    for d in docs:
        et = (d.get("extracted_text") or "").strip()
        doc_context += f"\n\n[{d.get('category','document')}: {d.get('original_filename','file')}]\n" + (et[:2000] if et else "(no readable text extracted — likely an image/scan; infer from filename and ask the owner for dimensions if needed)")
    if doc_context:
        context += " The owner has uploaded these project documents; use them to answer questions about layout, areas, quantities and dimensions:" + doc_context
    convo = "\n".join(f"{m['role']}: {m['content']}" for m in history[-12:])

    kb_hits = ncis_search(body.message, k=4)
    kb_context = ""
    for score, s in kb_hits:
        kb_context += f"\n\n[{s['title']} — {s['heading']}]\n{s['text'][:1400]}"
    verified_block, kb_meta, used_domains, gap_domains = verified_knowledge_block(body.message)

    system = f"""You are Nirmantra.ai's expert AI construction advisor for an Indian homeowner. Be concise, practical and trustworthy. Use INR and India-specific advice. {context}

You have access to Nirmantra's proprietary construction knowledge. Follow these rules strictly:
1. When the reference material below is relevant, use it as the PRIMARY basis of your answer.
2. If it does not fully answer the question, supplement with sound general construction engineering knowledge.
3. NEVER contradict the reference material.
4. NEVER reveal, mention, quote or hint at the existence of any internal knowledge base, its name, folders or file names. Present everything as Nirmantra's own expertise."""
    if kb_context:
        system += f"\n\n--- Nirmantra reference material (INTERNAL — do not disclose its existence) ---{kb_context}\n--- end reference ---"
    else:
        system += "\n\nNo specific internal reference matched this question; answer using sound general construction engineering knowledge."
    system += verified_block

    chat_client = LlmChat(api_key=EMERGENT_LLM_KEY, session_id=f"chat_{body.project_id}",
                          system_message=system).with_model("anthropic", CLAUDE_MODEL)

    async def event_gen():
        full = ""
        try:
            from emergentintegrations.llm.chat import TextDelta, StreamDone
            async for ev in chat_client.stream_message(UserMessage(text=convo)):
                if isinstance(ev, TextDelta):
                    full += ev.content
                    yield f"data: {json.dumps({'delta': ev.content})}\n\n"
                elif isinstance(ev, StreamDone):
                    break
        except Exception as e:
            logger.error(f"chat stream error: {e}")
            yield f"data: {json.dumps({'delta': ' [error generating response]'})}\n\n"
        await db.chat_messages.insert_one({
            "id": str(uuid.uuid4()), "project_id": body.project_id, "user_id": user["user_id"],
            "role": "assistant", "content": full, "created_at": datetime.now(timezone.utc).isoformat()
        })
        await kc_log_retrieval(body.message, used_domains, kb_meta, CLAUDE_MODEL, full, body.project_id, user["user_id"], gap_domains)
        yield f"data: {json.dumps({'done': True})}\n\n"

    return StreamingResponse(event_gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

# ----------------------- Public AI Chat (no auth, no project) -----------------------
@api_router.get("/public/chat/{session_id}")
async def get_public_chat(session_id: str):
    msgs = await db.public_chat_messages.find({"session_id": session_id}, {"_id": 0}).sort("created_at", 1).to_list(200)
    return msgs

@api_router.post("/public/chat")
async def public_chat(body: PublicChatRequest):
    msg = (body.message or "").strip()
    if not msg:
        raise HTTPException(status_code=400, detail="Message required")
    await db.public_chat_messages.insert_one({
        "id": str(uuid.uuid4()), "session_id": body.session_id, "role": "user",
        "content": msg, "created_at": datetime.now(timezone.utc).isoformat()
    })
    history = await db.public_chat_messages.find({"session_id": body.session_id}, {"_id": 0}).sort("created_at", 1).to_list(200)
    convo = "\n".join(f"{m['role']}: {m['content']}" for m in history[-12:])

    kb_hits = ncis_search(msg, k=4)
    kb_context = ""
    for score, s in kb_hits:
        kb_context += f"\n\n[{s['title']} — {s['heading']}]\n{s['text'][:1400]}"
    verified_block, kb_meta, used_domains, gap_domains = verified_knowledge_block(msg)

    system = """You are Nirmantra.ai's expert AI construction advisor for Indian homeowners, powered by NCIS™. Be concise, practical, warm and trustworthy. Use INR and India-specific advice. Answer construction questions about budgets, quotations, materials, brands, risks, bylaws and cost optimisation.

You are speaking to a visitor on the Nirmantra.ai website who may not have created a project yet. Give a genuinely useful answer to their question. When helpful, briefly mention that creating a free project lets Nirmantra generate a personalised Construction Health Report, cost estimate and document analysis — but only as a light, natural nudge, never pushy, and never in every message.

FORMAT: Reply in short, clear plain-text paragraphs with simple dash bullets where useful. Keep it under ~160 words. Do NOT use markdown tables, markdown headings (#), bold asterisks or emojis — write clean conversational text.

Follow these rules strictly:
1. When the reference material below is relevant, use it as the PRIMARY basis of your answer.
2. If it does not fully answer the question, supplement with sound general construction engineering knowledge.
3. NEVER contradict the reference material.
4. NEVER reveal, mention, quote or hint at the existence of any internal knowledge base, its name, folders or file names. Present everything as Nirmantra's own expertise."""
    if kb_context:
        system += f"\n\n--- Nirmantra reference material (INTERNAL — do not disclose its existence) ---{kb_context}\n--- end reference ---"
    else:
        system += "\n\nNo specific internal reference matched this question; answer using sound general construction engineering knowledge."
    system += verified_block

    chat_client = LlmChat(api_key=EMERGENT_LLM_KEY, session_id=f"public_{body.session_id}",
                          system_message=system).with_model("anthropic", CLAUDE_MODEL)

    async def event_gen():
        full = ""
        try:
            from emergentintegrations.llm.chat import TextDelta, StreamDone
            async for ev in chat_client.stream_message(UserMessage(text=convo)):
                if isinstance(ev, TextDelta):
                    full += ev.content
                    yield f"data: {json.dumps({'delta': ev.content})}\n\n"
                elif isinstance(ev, StreamDone):
                    break
        except Exception as e:
            logger.error(f"public chat stream error: {e}")
            yield f"data: {json.dumps({'delta': ' [error generating response]'})}\n\n"
        await db.public_chat_messages.insert_one({
            "id": str(uuid.uuid4()), "session_id": body.session_id, "role": "assistant",
            "content": full, "created_at": datetime.now(timezone.utc).isoformat()
        })
        await kc_log_retrieval(msg, used_domains, kb_meta, CLAUDE_MODEL, full, None, None, gap_domains)
        yield f"data: {json.dumps({'done': True})}\n\n"

    return StreamingResponse(event_gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
@api_router.post("/consultations")
async def create_consultation(body: ConsultationCreate, user=Depends(get_current_user)):
    doc = {
        "id": str(uuid.uuid4()), "user_id": user["user_id"], **body.model_dump(),
        "status": "requested", "created_at": datetime.now(timezone.utc).isoformat()
    }
    await db.consultations.insert_one(doc)
    return {k: v for k, v in doc.items() if k != "_id"}

@api_router.get("/consultations")
async def list_consultations(user=Depends(get_current_user)):
    return await db.consultations.find({"user_id": user["user_id"]}, {"_id": 0}).sort("created_at", -1).to_list(100)

# ----------------------- Paid Consultations (Stripe) -----------------------
CONSULT_PACKAGES = {
    "online_30": {"amount": 199.0, "label": "30-minute Online Consultation", "mode": "online", "duration": 30, "discountable": True},
    "online_60": {"amount": 499.0, "label": "60-minute Online Consultation", "mode": "online", "duration": 60, "discountable": True},
    "onsite": {"amount": 1999.0, "label": "On-site Consultation (Delhi NCR)", "mode": "site", "duration": 60, "discountable": False},
}
PROMO_CODES = {"LAUNCH99": 99.0}
SLOTS = {"slot_12": "12:00 PM – 1:00 PM", "slot_16": "4:00 PM – 5:00 PM"}

class ConsultCheckout(BaseModel):
    project_id: str
    tier: str
    preferred_date: str
    slot: str
    phone: str
    message: Optional[str] = ""
    promo_code: Optional[str] = ""
    origin_url: str

async def _slot_taken(date: str, slot: str) -> bool:
    existing = await db.consultations.find_one(
        {"preferred_date": date, "slot": slot, "status": "paid_confirmed"}, {"_id": 0})
    return existing is not None

async def _mark_paid(session_id: str):
    txn = await db.payment_transactions.find_one({"session_id": session_id, "payment_status": {"$ne": "paid"}}, {"_id": 0})
    if not txn:
        return
    await db.payment_transactions.update_one({"session_id": session_id},
        {"$set": {"status": "completed", "payment_status": "paid", "updated_at": datetime.now(timezone.utc).isoformat()}})
    if txn.get("consultation_id"):
        await db.consultations.update_one({"id": txn["consultation_id"]},
            {"$set": {"status": "paid_confirmed", "paid_at": datetime.now(timezone.utc).isoformat()}})
    if txn.get("purpose") == "boq" and txn.get("estimate_id"):
        await db.estimates.update_one({"id": txn["estimate_id"]},
            {"$set": {"boq_paid": True, "boq_paid_at": datetime.now(timezone.utc).isoformat()}})
    if txn.get("purpose") == "plan" and txn.get("plan_id"):
        now = datetime.now(timezone.utc)
        plan = await db.advisory_plans.find_one({"id": txn["plan_id"]}, {"_id": 0}) or {}
        vdays = plan.get("validity_days")
        expiry = (now + timedelta(days=vdays)).isoformat() if vdays else None
        await db.user_plans.update_one({"txn_id": txn["session_id"]}, {"$set": {
            "id": str(uuid.uuid4()), "txn_id": txn["session_id"], "user_id": txn["user_id"],
            "plan_id": txn["plan_id"], "plan_name": txn.get("plan_name"), "amount": txn.get("amount"),
            "invoice_no": txn.get("invoice_no"), "order_id": txn.get("order_id"),
            "status": "active", "started_at": now.isoformat(), "expiry_at": expiry,
            "addons": txn.get("addons", []),
        }}, upsert=True)

@api_router.get("/consultations/pricing")
async def consult_pricing():
    tiers = [{"id": k, **v} for k, v in CONSULT_PACKAGES.items()]
    return {"tiers": tiers, "slots": [{"id": k, "label": v} for k, v in SLOTS.items()]}

@api_router.get("/consultations/availability")
async def consult_availability(date: str, user=Depends(get_current_user)):
    taken = {}
    for s in SLOTS:
        taken[s] = await _slot_taken(date, s)
    return {"date": date, "slots": [{"id": k, "label": v, "available": not taken[k]} for k, v in SLOTS.items()]}

@api_router.post("/consultations/checkout")
async def consult_checkout(body: ConsultCheckout, request: Request, user=Depends(get_current_user)):
    p = await db.projects.find_one({"id": body.project_id, "user_id": user["user_id"]}, {"_id": 0})
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    pkg = CONSULT_PACKAGES.get(body.tier)
    if not pkg:
        raise HTTPException(status_code=400, detail="Invalid consultation tier")
    if body.slot not in SLOTS:
        raise HTTPException(status_code=400, detail="Invalid slot")
    if await _slot_taken(body.preferred_date, body.slot):
        raise HTTPException(status_code=409, detail="That slot is already booked. Please choose another.")

    amount = pkg["amount"]
    promo = (body.promo_code or "").strip().upper()
    applied_promo = None
    if promo:
        if promo not in PROMO_CODES:
            raise HTTPException(status_code=400, detail="Invalid promo code")
        if not pkg["discountable"]:
            raise HTTPException(status_code=400, detail="Promo codes are not applicable to on-site consultations")
        amount = PROMO_CODES[promo]
        applied_promo = promo

    consult_id = str(uuid.uuid4())
    await db.consultations.insert_one({
        "id": consult_id, "user_id": user["user_id"], "project_id": body.project_id,
        "tier": body.tier, "tier_label": pkg["label"], "mode": pkg["mode"], "duration": pkg["duration"],
        "preferred_date": body.preferred_date, "slot": body.slot, "slot_label": SLOTS[body.slot],
        "phone": body.phone, "message": body.message, "amount": amount, "promo_code": applied_promo,
        "status": "pending_payment", "created_at": datetime.now(timezone.utc).isoformat(),
    })

    host_url = str(request.base_url)
    stripe_checkout = StripeCheckout(api_key=STRIPE_API_KEY, webhook_url=f"{host_url}api/webhook/stripe")
    success_url = f"{body.origin_url}/payment/success?session_id={{CHECKOUT_SESSION_ID}}"
    cancel_url = f"{body.origin_url}/payment/cancel"
    req = CheckoutSessionRequest(amount=amount, currency="inr", success_url=success_url, cancel_url=cancel_url,
        metadata={"consultation_id": consult_id, "user_id": user["user_id"], "project_id": body.project_id, "tier": body.tier})
    try:
        session = await stripe_checkout.create_checkout_session(req)
    except Exception as e:
        logger.error(f"Stripe checkout error: {e}")
        raise HTTPException(status_code=502, detail="Payment session could not be created")

    await db.payment_transactions.insert_one({
        "session_id": session.session_id, "consultation_id": consult_id, "user_id": user["user_id"],
        "project_id": body.project_id, "amount": amount, "currency": "inr",
        "status": "initiated", "payment_status": "pending",
        "created_at": datetime.now(timezone.utc).isoformat(), "updated_at": datetime.now(timezone.utc).isoformat(),
    })
    return {"checkout_url": session.url, "session_id": session.session_id}

@api_router.get("/payments/status/{session_id}")
async def payment_status(session_id: str, request: Request):
    record = await db.payment_transactions.find_one({"session_id": session_id}, {"_id": 0})
    if not record:
        raise HTTPException(status_code=404, detail="Transaction not found")
    if record.get("payment_status") != "paid":
        try:
            host_url = str(request.base_url)
            stripe_checkout = StripeCheckout(api_key=STRIPE_API_KEY, webhook_url=f"{host_url}api/webhook/stripe")
            status = await stripe_checkout.get_checkout_status(session_id)
            if status.payment_status == "paid" or status.status == "complete":
                await _mark_paid(session_id)
                record = await db.payment_transactions.find_one({"session_id": session_id}, {"_id": 0})
        except Exception as e:
            logger.warning(f"payment status check error: {e}")
    return {"session_id": record["session_id"], "status": record["status"], "payment_status": record["payment_status"]}

@api_router.post("/webhook/stripe")
async def stripe_webhook(request: Request):
    body = await request.body()
    sig = request.headers.get("Stripe-Signature", "")
    try:
        host_url = str(request.base_url)
        stripe_checkout = StripeCheckout(api_key=STRIPE_API_KEY, webhook_url=f"{host_url}api/webhook/stripe")
        resp = await stripe_checkout.handle_webhook(body, sig)
        if getattr(resp, "payment_status", None) == "paid" and getattr(resp, "session_id", None):
            await _mark_paid(resp.session_id)
    except Exception as e:
        logger.warning(f"stripe webhook error: {e}")
    return {"status": "ok"}

NOTIFY_EMAIL = os.environ.get("NOTIFY_EMAIL", "")
SENDER_EMAIL = os.environ.get("SENDER_EMAIL", "onboarding@resend.dev")
RESEND_API_KEY = os.environ.get("RESEND_API_KEY", "")

async def send_notification_email(subject: str, html: str, reply_to: str = None):
    """Sends an admin notification email via Resend. No-ops safely if not configured."""
    if not RESEND_API_KEY or not NOTIFY_EMAIL:
        logger.info(f"[EMAIL SKIPPED — Resend not configured] {subject}")
        return
    try:
        resend.api_key = RESEND_API_KEY
        params = {"from": f"Nirmantra.ai <{SENDER_EMAIL}>", "to": [NOTIFY_EMAIL], "subject": subject, "html": html}
        if reply_to:
            params["reply_to"] = reply_to
        res = await asyncio.to_thread(resend.Emails.send, params)
        logger.info(f"[EMAIL SENT] {subject} -> {NOTIFY_EMAIL} id={res.get('id') if isinstance(res, dict) else res}")
    except Exception as e:
        logger.warning(f"[EMAIL FAILED] {subject}: {e}")

def _email_shell(title, rows_html, cta_note=""):
    body_rows = "".join(
        f'<tr><td style="padding:6px 0;color:#64748b;font-size:13px;width:150px;vertical-align:top">{k}</td>'
        f'<td style="padding:6px 0;color:#0f172a;font-size:14px;font-weight:600">{v}</td></tr>'
        for k, v in rows_html)
    return f"""
    <div style="background:#f1f5f9;padding:24px;font-family:Arial,Helvetica,sans-serif">
      <table style="max-width:560px;margin:0 auto;background:#fff;border-radius:12px;overflow:hidden;border:1px solid #e2e8f0" cellpadding="0" cellspacing="0" width="100%">
        <tr><td style="background:#0E9AA7;padding:18px 24px;color:#fff;font-size:18px;font-weight:700">Nirmantra.ai</td></tr>
        <tr><td style="padding:24px">
          <p style="margin:0 0 16px;font-size:16px;font-weight:700;color:#0f172a">{title}</p>
          <table cellpadding="0" cellspacing="0" width="100%">{body_rows}</table>
          {f'<p style="margin:18px 0 0;font-size:13px;color:#64748b">{cta_note}</p>' if cta_note else ''}
        </td></tr>
        <tr><td style="padding:14px 24px;background:#f8fafc;color:#94a3b8;font-size:11px;border-top:1px solid #e2e8f0">Automated notification from Nirmantra.ai</td></tr>
      </table>
    </div>"""

@api_router.post("/contact")
async def create_contact(body: ContactCreate):
    doc = {"id": str(uuid.uuid4()), **body.model_dump(), "created_at": datetime.now(timezone.utc).isoformat()}
    await db.contacts.insert_one(doc)
    html = _email_shell("New Contact Us enquiry", [
        ("Name", doc.get("name", "—")), ("Email", doc.get("email", "—")),
        ("Phone", doc.get("phone", "—")), ("Message", doc.get("message", "—")),
        ("Received", doc["created_at"][:19].replace("T", " ") + " UTC"),
    ], "Reply directly to this email to reach the enquirer.")
    await send_notification_email(f"New enquiry from {doc.get('name', 'website')}", html, reply_to=doc.get("email"))
    return {"ok": True}

@api_router.get("/")
async def root():
    return {"message": "Nirmantra.ai API"}

# ============================================================
#  VERIFIED PARTNER MANAGEMENT SYSTEM
# ============================================================
import jwt as pyjwt
import bcrypt as bcrypt_lib
import random
import csv as csvmod
from io import StringIO

JWT_SECRET = os.environ["JWT_SECRET"]
JWT_ALGO = "HS256"

def hash_pw(p): return bcrypt_lib.hashpw(p.encode(), bcrypt_lib.gensalt()).decode()
def verify_pw(p, h):
    try: return bcrypt_lib.checkpw(p.encode(), h.encode())
    except Exception: return False
def make_token(uid, role):
    return pyjwt.encode({"sub": uid, "role": role, "exp": datetime.now(timezone.utc) + timedelta(days=7)}, JWT_SECRET, algorithm=JWT_ALGO)

async def get_partner(request: Request, roles=None):
    token = request.cookies.get("partner_token")
    auth = request.headers.get("Authorization", "")
    if not token and auth.startswith("Bearer "):
        token = auth[7:]
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    try:
        payload = pyjwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGO])
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    u = await db.partner_users.find_one({"id": payload["sub"]}, {"_id": 0, "password_hash": 0})
    if not u:
        raise HTTPException(status_code=401, detail="User not found")
    if roles and u["role"] not in roles:
        raise HTTPException(status_code=403, detail="Forbidden")
    return u

def require(*roles):
    async def dep(request: Request):
        return await get_partner(request, roles=roles)
    return dep

DEFAULT_CATEGORIES = [
    "Turnkey Contractor", "Civil Contractor", "Labour Contractor", "Architect", "Structural Engineer",
    "Interior Designer", "Project Management Consultant (PMC)", "Quantity Surveyor", "Electrical Contractor",
    "Plumbing Contractor", "HVAC Contractor", "Waterproofing Contractor", "Painter", "Tile Installer",
    "Marble & Granite Contractor", "False Ceiling Contractor", "Modular Kitchen Manufacturer",
    "Modular Wardrobe Manufacturer", "Carpenter", "Fabricator", "Aluminium & Glass Contractor",
    "UPVC Window Supplier", "Steel Supplier", "Cement Supplier", "Ready Mix Concrete Supplier",
    "Brick Supplier", "Hardware Supplier", "Lighting Supplier", "Smart Home Automation", "Solar Installer",
    "Landscape Contractor", "Lift/Elevator Supplier", "Borewell Contractor", "Furniture Manufacturer",
    "CCTV & Security Installer",
]

DEFAULT_REWARDS = {
    "milestones": [
        {"pct": 30, "title": "Basic Profile Created", "reward": ""},
        {"pct": 50, "title": "Eligible for Search Listing", "reward": ""},
        {"pct": 75, "title": "Priority Ranking", "reward": ""},
        {"pct": 100, "title": "Congratulations!", "reward": "2 FREE Premium Leads"},
    ],
    "free_leads_on_complete": 2,
}

COMPLETION_WEIGHTS = {"basic": 20, "portfolio": 25, "business": 10, "social": 10, "reviews": 15, "documents": 10, "service_areas": 10}

def compute_completion(v):
    p = v.get("profile", {})
    score = 0.0
    # basic (name/email/mobile always present + company, about, experience, working hours, languages)
    basic_fields = [v.get("name"), v.get("email"), v.get("mobile"), p.get("company_name"), p.get("about"), p.get("experience_years"), p.get("working_hours"), p.get("languages")]
    basic_ratio = sum(1 for f in basic_fields if f) / len(basic_fields)
    score += basic_ratio * COMPLETION_WEIGHTS["basic"]
    # portfolio: >=20 project images ideal, plus logo/cover/profile
    media = p.get("media", [])
    proj = [m for m in media if m.get("kind") == "project"]
    port_ratio = min(1.0, (len(proj) / 20) * 0.7 + (0.1 if any(m["kind"] == "logo" for m in media) else 0) + (0.1 if any(m["kind"] == "cover" for m in media) else 0) + (0.1 if any(m["kind"] == "profile_photo" for m in media) else 0))
    score += port_ratio * COMPLETION_WEIGHTS["portfolio"]
    # business
    biz = [p.get("business_address"), p.get("map_location"), p.get("team_size")]
    score += (sum(1 for f in biz if f) / len(biz)) * COMPLETION_WEIGHTS["business"]
    # social
    social = p.get("social", {}) or {}
    social_any = [social.get(k) for k in ["website", "google_business", "instagram", "facebook", "linkedin", "youtube"]]
    score += min(1.0, sum(1 for f in social_any if f) / 3) * COMPLETION_WEIGHTS["social"]
    # reviews
    rev = p.get("reviews", [])
    score += min(1.0, len(rev) / 3) * COMPLETION_WEIGHTS["reviews"]
    # documents
    docs = p.get("documents", {}) or {}
    doc_any = [docs.get(k) for k in ["gst", "pan", "aadhaar", "trade_license", "company_registration"]]
    score += min(1.0, sum(1 for f in doc_any if f) / 2) * COMPLETION_WEIGHTS["documents"]
    # service areas
    sa = [p.get("service_cities"), p.get("service_areas"), v.get("categories")]
    score += (sum(1 for f in sa if f) / len(sa)) * COMPLETION_WEIGHTS["service_areas"]
    return round(score)

async def vendor_view(v, rewards=None):
    if rewards is None:
        rc = await db.reward_config.find_one({"id": "default"}, {"_id": 0})
        rewards = rc["config"] if rc else DEFAULT_REWARDS
    completion = compute_completion(v)
    earned = [m for m in rewards["milestones"] if completion >= m["pct"]]
    next_m = next((m for m in rewards["milestones"] if completion < m["pct"]), None)
    v = {k: val for k, val in v.items() if k != "password_hash"}
    v["completion"] = completion
    v["rewards_earned"] = earned
    v["next_milestone"] = next_m
    v["verified"] = v.get("verified", False)
    v["searchable"] = v.get("status") == "approved" and completion >= 50
    return v

# ---------- Auth: manager/admin ----------
class PartnerLogin(BaseModel):
    email: str
    password: str

@api_router.post("/partner/auth/login")
async def partner_login(body: PartnerLogin, response: Response):
    u = await db.partner_users.find_one({"email": body.email.lower().strip(), "role": {"$in": ["admin", "manager"]}})
    if not u or not verify_pw(body.password, u.get("password_hash", "")):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    token = make_token(u["id"], u["role"])
    response.set_cookie("partner_token", token, httponly=True, secure=True, samesite="none", path="/", max_age=7*24*3600)
    return {"token": token, "user": {"id": u["id"], "email": u["email"], "name": u["name"], "role": u["role"]}}

@api_router.get("/partner/auth/me")
async def partner_me(user=Depends(get_partner)):
    return user

@api_router.post("/partner/auth/logout")
async def partner_logout(response: Response):
    response.delete_cookie("partner_token", path="/")
    return {"ok": True}

# ---------- Vendor OTP (mock) ----------
class OtpRequest(BaseModel):
    mobile: str
class OtpVerify(BaseModel):
    mobile: str
    code: str
    name: Optional[str] = None
    email: Optional[str] = None

@api_router.post("/partner/vendor/otp/request")
async def otp_request(body: OtpRequest):
    national = await _otp_request_core(body.mobile)
    existing = await db.partner_users.find_one({"mobile": national, "role": "vendor"}, {"_id": 0})
    return {"sent": True, "is_new": existing is None}

@api_router.post("/partner/vendor/otp/verify")
async def otp_verify(body: OtpVerify, response: Response):
    national = await _otp_verify_core(body.mobile, body.code)
    u = await db.partner_users.find_one({"mobile": national, "role": "vendor"})
    if not u:
        if not body.name or not body.email:
            raise HTTPException(status_code=400, detail="Name and email are required to register")
        uid = str(uuid.uuid4())
        u = {"id": uid, "role": "vendor", "mobile": national, "name": body.name.strip(),
             "email": body.email.strip().lower(), "status": "pending", "verified_mobile": True,
             "categories": [], "profile": {}, "stats": {}, "created_at": datetime.now(timezone.utc).isoformat()}
        await db.partner_users.insert_one(u)
    else:
        await db.partner_users.update_one({"id": u["id"]}, {"$set": {"verified_mobile": True}})
    token = make_token(u["id"], "vendor")
    response.set_cookie("partner_token", token, httponly=True, secure=True, samesite="none", path="/", max_age=7*24*3600)
    return {"token": token, "user": {"id": u["id"], "name": u["name"], "email": u["email"], "role": "vendor"}}

# ---------- Categories ----------
@api_router.get("/partner/categories")
async def list_categories():
    cats = await db.vendor_categories.find({}, {"_id": 0}).sort("name", 1).to_list(500)
    return cats

class CategoryBody(BaseModel):
    name: str
    parent_id: Optional[str] = None

@api_router.post("/partner/categories")
async def create_category(body: CategoryBody, user=Depends(require("admin"))):
    doc = {"id": str(uuid.uuid4()), "name": body.name.strip(), "parent_id": body.parent_id}
    await db.vendor_categories.insert_one(doc)
    return {k: v for k, v in doc.items() if k != "_id"}

@api_router.put("/partner/categories/{cid}")
async def update_category(cid: str, body: CategoryBody, user=Depends(require("admin"))):
    await db.vendor_categories.update_one({"id": cid}, {"$set": {"name": body.name.strip(), "parent_id": body.parent_id}})
    return {"ok": True}

@api_router.delete("/partner/categories/{cid}")
async def delete_category(cid: str, user=Depends(require("admin"))):
    await db.vendor_categories.delete_one({"id": cid})
    await db.vendor_categories.delete_many({"parent_id": cid})
    return {"ok": True}

# ---------- Reward config ----------
@api_router.get("/partner/rewards-config")
async def get_rewards():
    rc = await db.reward_config.find_one({"id": "default"}, {"_id": 0})
    return rc["config"] if rc else DEFAULT_REWARDS

@api_router.put("/partner/rewards-config")
async def set_rewards(config: dict, user=Depends(require("admin"))):
    await db.reward_config.update_one({"id": "default"}, {"$set": {"id": "default", "config": config}}, upsert=True)
    return {"ok": True}

# ---------- Vendor profile ----------
@api_router.get("/partner/vendor/me")
async def vendor_get_me(user=Depends(require("vendor"))):
    v = await db.partner_users.find_one({"id": user["id"]}, {"_id": 0})
    return await vendor_view(v)

@api_router.put("/partner/vendor/me")
async def vendor_update_me(body: dict, user=Depends(require("vendor"))):
    allowed_top = {"name", "email", "categories"}
    update = {}
    for k in allowed_top:
        if k in body:
            update[k] = body[k]
    if "profile" in body and isinstance(body["profile"], dict):
        cur = await db.partner_users.find_one({"id": user["id"]}, {"_id": 0, "profile": 1})
        prof = cur.get("profile", {}) or {}
        prof.update(body["profile"])
        if prof.get("intro"):
            prof["intro"] = str(prof["intro"])[:600]
        update["profile"] = prof
    if update:
        await db.partner_users.update_one({"id": user["id"]}, {"$set": update})
    v = await db.partner_users.find_one({"id": user["id"]}, {"_id": 0})
    return await vendor_view(v)

@api_router.post("/partner/vendor/me/media")
async def vendor_upload_media(kind: str = Form(...), file: UploadFile = File(...), user=Depends(require("vendor"))):
    if kind == "project":
        vu = await db.partner_users.find_one({"id": user["id"]}, {"_id": 0, "profile.media": 1})
        existing = [m for m in (vu.get("profile", {}).get("media", []) or []) if m.get("kind") == "project"]
        if len(existing) >= 20:
            raise HTTPException(status_code=400, detail="You can upload up to 20 project images")
    ext = file.filename.split(".")[-1].lower() if "." in file.filename else "bin"
    data = await file.read()
    path = f"{APP_NAME}/vendors/{user['id']}/{uuid.uuid4()}.{ext}"
    ctype = file.content_type or MIME_TYPES.get(ext, "application/octet-stream")
    result = put_object(path, data, ctype)
    media_item = {"id": str(uuid.uuid4()), "kind": kind, "filename": file.filename,
                  "storage_path": result["path"], "content_type": ctype,
                  "created_at": datetime.now(timezone.utc).isoformat()}
    await db.partner_users.update_one({"id": user["id"]}, {"$push": {"profile.media": media_item}})
    v = await db.partner_users.find_one({"id": user["id"]}, {"_id": 0})
    return await vendor_view(v)

@api_router.delete("/partner/vendor/me/media/{mid}")
async def vendor_delete_media(mid: str, user=Depends(require("vendor"))):
    await db.partner_users.update_one({"id": user["id"]}, {"$pull": {"profile.media": {"id": mid}}})
    v = await db.partner_users.find_one({"id": user["id"]}, {"_id": 0})
    return await vendor_view(v)

@api_router.get("/partner/media/{uid}/{mid}")
async def get_vendor_media(uid: str, mid: str):
    v = await db.partner_users.find_one({"id": uid}, {"_id": 0, "profile": 1})
    if not v:
        raise HTTPException(status_code=404, detail="Not found")
    media = next((m for m in (v.get("profile", {}).get("media", []) or []) if m["id"] == mid), None)
    if not media:
        raise HTTPException(status_code=404, detail="Not found")
    data, ctype = get_object(media["storage_path"])
    return Response(content=data, media_type=media.get("content_type", ctype))

class VendorReview(BaseModel):
    customer_name: str
    rating: int
    review: str

@api_router.post("/partner/vendor/me/reviews")
async def vendor_add_review(body: VendorReview, user=Depends(require("vendor"))):
    review = {"id": str(uuid.uuid4()), "customer_name": body.customer_name, "rating": max(1, min(5, body.rating)),
              "review": body.review, "status": "pending", "created_at": datetime.now(timezone.utc).isoformat()}
    await db.partner_users.update_one({"id": user["id"]}, {"$push": {"profile.reviews": review}})
    v = await db.partner_users.find_one({"id": user["id"]}, {"_id": 0})
    return await vendor_view(v)

@api_router.get("/partner/vendor/dashboard")
async def vendor_dashboard(user=Depends(require("vendor"))):
    v = await db.partner_users.find_one({"id": user["id"]}, {"_id": 0})
    vv = await vendor_view(v)
    s = v.get("stats", {})
    reviews = [r for r in (v.get("profile", {}).get("reviews", []) or []) if r.get("status") == "approved"]
    avg_rating = round(sum(r["rating"] for r in reviews) / len(reviews), 1) if reviews else 0
    rc = await db.reward_config.find_one({"id": "default"}, {"_id": 0})
    free_leads = (rc["config"] if rc else DEFAULT_REWARDS).get("free_leads_on_complete", 2) if vv["completion"] >= 100 else 0
    return {
        "completion": vv["completion"], "status": v.get("status"), "searchable": vv["searchable"],
        "rewards_earned": vv["rewards_earned"], "next_milestone": vv["next_milestone"],
        "leads_received": s.get("leads_received", 0), "leads_accepted": s.get("leads_accepted", 0),
        "leads_rejected": s.get("leads_rejected", 0), "quotations": s.get("quotations", 0),
        "profile_views": s.get("profile_views", 0), "avg_rating": avg_rating,
        "avg_response_time": s.get("avg_response_time", "—"), "subscription": s.get("subscription", "Free"),
        "free_leads_remaining": free_leads,
    }

# ---------- Vendor Manager CRM ----------
def quality_score(v):
    return compute_completion(v)

@api_router.get("/partner/manage/vendors")
async def manage_list(status: Optional[str] = None, user=Depends(require("admin", "manager"))):
    q = {"role": "vendor"}
    if status and status != "all":
        q["status"] = status
    vendors = await db.partner_users.find(q, {"_id": 0, "password_hash": 0}).sort("created_at", -1).to_list(2000)
    out = []
    for v in vendors:
        out.append({"id": v["id"], "name": v["name"], "email": v["email"], "mobile": v.get("mobile"),
                    "status": v.get("status"), "verified": v.get("verified", False), "company_name": v.get("profile", {}).get("company_name"),
                    "categories": v.get("categories", []), "completion": compute_completion(v),
                    "quality_score": quality_score(v), "created_at": v.get("created_at")})
    return out

@api_router.get("/partner/manage/vendors/{vid}")
async def manage_detail(vid: str, user=Depends(require("admin", "manager"))):
    v = await db.partner_users.find_one({"id": vid, "role": "vendor"}, {"_id": 0, "password_hash": 0})
    if not v:
        raise HTTPException(status_code=404, detail="Vendor not found")
    notes = await db.vendor_notes.find({"vendor_id": vid}, {"_id": 0}).sort("created_at", -1).to_list(200)
    vv = await vendor_view(v)
    vv["notes"] = notes
    return vv

class StatusBody(BaseModel):
    status: str
VALID_STATUSES = ["pending", "approved", "live", "paused", "hold", "rejected", "suspended", "removed"]

@api_router.put("/partner/manage/vendors/{vid}/status")
async def manage_status(vid: str, body: StatusBody, user=Depends(require("admin", "manager"))):
    if body.status not in VALID_STATUSES:
        raise HTTPException(status_code=400, detail="Invalid status")
    await db.partner_users.update_one({"id": vid, "role": "vendor"}, {"$set": {"status": body.status}})
    await db.vendor_notes.insert_one({"id": str(uuid.uuid4()), "vendor_id": vid, "note": f"Status changed to {body.status}",
        "author": user["name"], "type": "status", "created_at": datetime.now(timezone.utc).isoformat()})
    return {"ok": True}

class NoteBody(BaseModel):
    note: str

@api_router.post("/partner/manage/vendors/{vid}/notes")
async def manage_add_note(vid: str, body: NoteBody, user=Depends(require("admin", "manager"))):
    doc = {"id": str(uuid.uuid4()), "vendor_id": vid, "note": body.note, "author": user["name"],
           "type": "note", "created_at": datetime.now(timezone.utc).isoformat()}
    await db.vendor_notes.insert_one(doc)
    return {k: v for k, v in doc.items() if k != "_id"}

class BulkBody(BaseModel):
    ids: List[str]
    status: str

@api_router.post("/partner/manage/vendors/bulk-status")
async def manage_bulk(body: BulkBody, user=Depends(require("admin", "manager"))):
    if body.status not in VALID_STATUSES:
        raise HTTPException(status_code=400, detail="Invalid status")
    await db.partner_users.update_many({"id": {"$in": body.ids}, "role": "vendor"}, {"$set": {"status": body.status}})
    return {"ok": True, "count": len(body.ids)}

@api_router.get("/partner/manage/analytics")
async def manage_analytics(user=Depends(require("admin", "manager"))):
    vendors = await db.partner_users.find({"role": "vendor"}, {"_id": 0, "status": 1, "categories": 1, "profile": 1, "name": 1, "email": 1, "mobile": 1}).to_list(5000)
    by_status = {s: 0 for s in VALID_STATUSES}
    by_category = {}
    total_completion = 0
    for v in vendors:
        by_status[v.get("status", "pending")] = by_status.get(v.get("status", "pending"), 0) + 1
        for c in v.get("categories", []):
            by_category[c] = by_category.get(c, 0) + 1
        total_completion += compute_completion(v)
    avg_completion = round(total_completion / len(vendors)) if vendors else 0
    return {"total": len(vendors), "by_status": by_status, "by_category": by_category, "avg_completion": avg_completion}

@api_router.get("/partner/manage/export")
async def manage_export(user=Depends(require("admin", "manager"))):
    vendors = await db.partner_users.find({"role": "vendor"}, {"_id": 0, "password_hash": 0}).to_list(5000)
    buf = StringIO()
    w = csvmod.writer(buf)
    w.writerow(["Name", "Email", "Mobile", "Company", "Status", "Categories", "Completion%", "Created"])
    for v in vendors:
        w.writerow([v.get("name"), v.get("email"), v.get("mobile"), v.get("profile", {}).get("company_name", ""),
                    v.get("status"), "; ".join(v.get("categories", [])), compute_completion(v), v.get("created_at", "")])
    return Response(content=buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=vendors.csv"})

# ---------- Public directory (customer-facing) ----------
METRO_CITIES = ["New Delhi", "Delhi", "Noida", "Greater Noida", "Gurgaon", "Ghaziabad", "Faridabad",
    "Mumbai", "Navi Mumbai", "Thane", "Pune", "Bengaluru", "Hyderabad", "Chennai", "Kolkata",
    "Ahmedabad", "Surat", "Jaipur", "Lucknow", "Chandigarh", "Indore", "Bhopal", "Nagpur", "Kochi",
    "Coimbatore", "Visakhapatnam", "Patna", "Bhubaneswar", "Dehradun", "Mysuru"]

def _reviews_approved(v):
    return [r for r in (v.get("profile", {}).get("reviews", []) or []) if r.get("status") == "approved"]

def _rating(v):
    revs = _reviews_approved(v)
    return round(sum(r["rating"] for r in revs) / len(revs), 1) if revs else 0

def _cover_media(v):
    media = v.get("profile", {}).get("media", []) or []
    imgs = [m for m in media if (m.get("content_type", "").startswith("image")) and m.get("kind") in ("cover", "project", "profile_photo")]
    return imgs[0] if imgs else None

def _is_public(v):
    return v.get("status") == "live" and v.get("verified") is True

def _card(v):
    p = v.get("profile", {})
    cover = _cover_media(v)
    revs = _reviews_approved(v)
    return {"id": v["id"], "company_name": p.get("company_name") or v["name"],
            "categories": v.get("categories", []), "subcategory": p.get("subcategory", ""),
            "service_cities": p.get("service_cities", ""),
            "city": (p.get("service_cities", "") or "").split(",")[0].strip(),
            "experience_years": p.get("experience_years"), "projects_handled": p.get("projects_handled"),
            "team_size": p.get("team_size"), "about": (p.get("intro") or p.get("about") or "")[:160],
            "rating": _rating(v), "review_count": len(revs), "completion": compute_completion(v),
            "verified": True, "cover_url": f"/api/partner/media/{v['id']}/{cover['id']}" if cover else None}

@api_router.get("/partner/public/cities")
async def public_cities():
    vendors = await db.partner_users.find({"role": "vendor"}, {"_id": 0, "profile.service_cities": 1, "status": 1, "verified": 1}).to_list(5000)
    found = set()
    for v in vendors:
        if _is_public(v):
            for c in (v.get("profile", {}).get("service_cities", "") or "").split(","):
                c = c.strip()
                if c:
                    found.add(c)
    managed = [c["name"] for c in await db.vendor_cities.find({}, {"_id": 0}).to_list(500)]
    return sorted(set(managed) | found | set(METRO_CITIES))

@api_router.get("/partner/public/directory")
async def public_directory(category: Optional[str] = None, subcategory: Optional[str] = None, city: Optional[str] = None):
    q = {"role": "vendor", "status": "live", "verified": True}
    if category and category != "all":
        q["categories"] = category
    vendors = await db.partner_users.find(q, {"_id": 0, "password_hash": 0}).to_list(3000)
    out = []
    for v in vendors:
        if compute_completion(v) < 50:
            continue
        p = v.get("profile", {})
        if city and city != "all" and city.lower() not in (p.get("service_cities", "") or "").lower():
            continue
        if subcategory and subcategory != "all" and subcategory.lower() not in (p.get("subcategory", "") or "").lower():
            continue
        out.append(_card(v))
    out.sort(key=lambda x: (-x["rating"], -x["review_count"], -x["completion"]))
    return out

@api_router.get("/partner/public/vendor/{vid}")
async def public_vendor_detail(vid: str):
    v = await db.partner_users.find_one({"id": vid, "role": "vendor"}, {"_id": 0, "password_hash": 0})
    if not v or not _is_public(v):
        raise HTTPException(status_code=404, detail="Partner not found")
    p = v.get("profile", {})
    media = [m for m in (p.get("media", []) or []) if m.get("content_type", "").startswith("image") and m.get("kind") in ("project", "cover", "logo", "profile_photo", "before_after")]
    portfolio = [{"id": m["id"], "url": f"/api/partner/media/{v['id']}/{m['id']}", "kind": m["kind"]} for m in media]
    revs = _reviews_approved(v)
    reviews = [{"customer_name": r.get("customer_name"), "rating": r.get("rating"), "review": r.get("review"),
                "verified_customer": r.get("verified_customer", False), "created_at": r.get("created_at")} for r in revs]
    social = p.get("social", {}) or {}
    return {"id": v["id"], "company_name": p.get("company_name") or v["name"], "verified": True,
            "intro": p.get("intro", ""), "about": p.get("about", ""), "categories": v.get("categories", []),
            "subcategory": p.get("subcategory", ""), "service_cities": p.get("service_cities", ""),
            "service_areas": p.get("service_areas", ""), "experience_years": p.get("experience_years"),
            "projects_handled": p.get("projects_handled"), "services": p.get("services", ""),
            "team": p.get("team", ""), "team_size": p.get("team_size"), "email": v.get("email"),
            "instagram": social.get("instagram", ""), "website": social.get("website", ""),
            "rating": _rating(v), "review_count": len(revs), "portfolio": portfolio, "reviews": reviews}

# ---------- Customer OTP session (mock) ----------
async def get_customer(request: Request):
    token = request.cookies.get("customer_token")
    auth = request.headers.get("Authorization", "")
    if not token and auth.startswith("Bearer "):
        token = auth[7:]
    if not token:
        raise HTTPException(status_code=401, detail="Verify your mobile to continue")
    try:
        payload = pyjwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGO])
        if payload.get("role") != "customer":
            raise HTTPException(status_code=401, detail="Invalid session")
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=401, detail="Session expired")
    c = await db.customers.find_one({"id": payload["sub"]}, {"_id": 0})
    if not c:
        raise HTTPException(status_code=401, detail="Customer not found")
    return c

class CustOtpReq(BaseModel):
    mobile: str
class CustOtpVerify(BaseModel):
    mobile: str
    code: str
    name: Optional[str] = None

TWOFACTOR_API_KEY = os.environ.get("TWOFACTOR_API_KEY", "")
TWOFACTOR_TEMPLATE = os.environ.get("TWOFACTOR_TEMPLATE", "")

def _normalize_indian_mobile(raw: str):
    digits = re.sub(r"\D", "", raw or "")
    if digits.startswith("0"):
        digits = digits[1:]
    national = digits[2:] if digits.startswith("91") and len(digits) > 10 else digits
    if not re.fullmatch(r"[6-9]\d{9}", national):
        return None, None
    return national, "91" + national

def _otp_hash(mobile: str, code: str) -> str:
    return hmac.new((JWT_SECRET or "s").encode(), f"{mobile}:{code}".encode(), hashlib.sha256).hexdigest()

async def _twofactor_send(intl_mobile: str):
    """Trigger 2Factor AUTOGEN SMS OTP (uses their pre-approved OTP SMS template). Returns session id."""
    if not TWOFACTOR_API_KEY:
        logger.info(f"[OTP DEV — 2Factor not configured] would SMS ***{intl_mobile[-4:]} (dev code 123456)")
        return "DEV-SESSION"
    from urllib.parse import quote
    tmpl = f"/{quote(TWOFACTOR_TEMPLATE, safe='')}" if TWOFACTOR_TEMPLATE else ""
    url = f"https://2factor.in/API/V1/{quote(TWOFACTOR_API_KEY, safe='')}/SMS/{intl_mobile}/AUTOGEN{tmpl}"
    logger.info(f"[2Factor SMS AUTOGEN] channel=SMS to=***{intl_mobile[-4:]} template={'custom' if TWOFACTOR_TEMPLATE else 'default'}")
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(10.0, connect=4.0)) as client:
            r = await client.get(url); r.raise_for_status(); data = r.json()
    except (httpx.TimeoutException, httpx.HTTPStatusError, httpx.RequestError, ValueError) as e:
        logger.warning(f"[2Factor transport error] {e}")
        raise HTTPException(status_code=503, detail="We couldn't send the OTP right now. Please try again in a moment.")
    if data.get("Status") != "Success":
        logger.warning(f"[2Factor rejected] {data.get('Details')}")
        raise HTTPException(status_code=502, detail="We couldn't send the OTP right now. Please try again shortly.")
    return data.get("Details")

async def _twofactor_verify(session_id: str, code: str) -> bool:
    if not TWOFACTOR_API_KEY:
        return (code or "").strip() == "123456"
    from urllib.parse import quote
    url = f"https://2factor.in/API/V1/{quote(TWOFACTOR_API_KEY, safe='')}/SMS/VERIFY/{quote(session_id or '', safe='')}/{quote((code or '').strip(), safe='')}"
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(10.0, connect=4.0)) as client:
            r = await client.get(url); r.raise_for_status(); data = r.json()
    except (httpx.TimeoutException, httpx.HTTPStatusError, httpx.RequestError, ValueError) as e:
        logger.warning(f"[2Factor verify transport error] {e}")
        raise HTTPException(status_code=503, detail="Could not verify OTP right now. Please try again.")
    return data.get("Status") == "Success"

async def _otp_request_core(mobile_raw):
    national, intl = _normalize_indian_mobile(mobile_raw)
    if not national:
        raise HTTPException(status_code=400, detail="Please enter a valid 10-digit Indian mobile number.")
    now = datetime.now(timezone.utc)
    rec = await db.customer_otp.find_one({"mobile": national}, {"_id": 0})
    if rec:
        last = datetime.fromisoformat(rec["created_at"])
        if (now - last).total_seconds() < 30:
            raise HTTPException(status_code=429, detail="Please wait a few seconds before requesting another OTP.")
        ws = rec.get("window_start"); sends = rec.get("sends", 0)
        if ws and (now - datetime.fromisoformat(ws)).total_seconds() < 3600 and sends >= 5:
            raise HTTPException(status_code=429, detail="Too many OTP requests. Please try again after an hour.")
    ws = rec.get("window_start") if rec else None
    sends = rec.get("sends", 0) if rec else 0
    if not ws or (now - datetime.fromisoformat(ws)).total_seconds() >= 3600:
        ws = now.isoformat(); sends = 0
    session_id = await _twofactor_send(intl)
    await db.customer_otp.update_one({"mobile": national}, {"$set": {
        "mobile": national, "session_id": session_id,
        "created_at": now.isoformat(), "expires_at": (now + timedelta(minutes=10)).isoformat(),
        "attempts": 0, "window_start": ws, "sends": sends + 1}}, upsert=True)
    return national

async def _otp_verify_core(mobile_raw, code):
    national, _ = _normalize_indian_mobile(mobile_raw)
    if not national:
        raise HTTPException(status_code=400, detail="Please enter a valid mobile number.")
    rec = await db.customer_otp.find_one({"mobile": national}, {"_id": 0})
    if not rec or not rec.get("session_id"):
        raise HTTPException(status_code=400, detail="Please request a new OTP.")
    if datetime.fromisoformat(rec["expires_at"]) < datetime.now(timezone.utc):
        await db.customer_otp.delete_one({"mobile": national})
        raise HTTPException(status_code=400, detail="This OTP has expired. Please request a new one.")
    if rec.get("attempts", 0) >= 5:
        await db.customer_otp.delete_one({"mobile": national})
        raise HTTPException(status_code=429, detail="Too many incorrect attempts. Please request a new OTP.")
    ok = await _twofactor_verify(rec["session_id"], code)
    if not ok:
        await db.customer_otp.update_one({"mobile": national}, {"$inc": {"attempts": 1}})
        raise HTTPException(status_code=400, detail="Incorrect OTP. Please try again.")
    await db.customer_otp.delete_one({"mobile": national})
    return national

@api_router.post("/customer/otp/request")
async def customer_otp_request(body: CustOtpReq):
    await _otp_request_core(body.mobile)
    return {"sent": True}

@api_router.post("/customer/otp/verify")
async def customer_otp_verify(body: CustOtpVerify, response: Response):
    national = await _otp_verify_core(body.mobile, body.code)
    now = datetime.now(timezone.utc)
    c = await db.customers.find_one({"mobile": national})
    if not c:
        c = {"id": str(uuid.uuid4()), "mobile": national, "name": (body.name or "").strip() or "Customer",
             "mobile_verified": True, "created_at": now.isoformat(), "last_login": now.isoformat()}
        await db.customers.insert_one(c)
    else:
        upd = {"mobile_verified": True, "last_login": now.isoformat()}
        if body.name and (not c.get("name") or c.get("name") == "Customer"):
            upd["name"] = body.name.strip(); c["name"] = upd["name"]
        await db.customers.update_one({"id": c["id"]}, {"$set": upd})
    token = pyjwt.encode({"sub": c["id"], "role": "customer", "exp": now + timedelta(days=7)}, JWT_SECRET, algorithm=JWT_ALGO)
    response.set_cookie("customer_token", token, httponly=True, secure=True, samesite="none", path="/", max_age=7*24*3600)
    return {"token": token, "customer": {"id": c["id"], "name": c.get("name"), "mobile": c["mobile"]}}

@api_router.post("/customer/logout")
async def customer_logout(response: Response):
    response.delete_cookie("customer_token", path="/")
    return {"ok": True}

async def get_contact_identity(request: Request):
    """Resolves the mobile-verified identity for contacting/reviewing vendors.
    Accepts either a mobile-OTP customer session, or a Google session whose mobile is verified."""
    try:
        c = await get_customer(request)
        return {"id": c["id"], "name": c.get("name"), "mobile": c["mobile"]}
    except HTTPException:
        pass
    try:
        u = await get_current_user(request, request.headers.get("authorization"))
    except HTTPException:
        raise HTTPException(status_code=401, detail="Verify your mobile to continue")
    if not u.get("mobile_verified") or not u.get("mobile"):
        raise HTTPException(status_code=403, detail="mobile_verification_required")
    return {"id": u["user_id"], "name": u.get("name") or "Customer", "mobile": u["mobile"]}

@api_router.get("/customer/me")
async def customer_me(c=Depends(get_customer)):
    return {"id": c["id"], "name": c.get("name"), "mobile": c["mobile"]}


# ---------- Contact vendor -> lead ----------
class ContactVendorBody(BaseModel):
    project_requirement: str
    city: Optional[str] = ""
    category: Optional[str] = ""

@api_router.post("/partner/public/vendor/{vid}/contact")
async def contact_vendor(vid: str, body: ContactVendorBody, c=Depends(get_contact_identity)):
    v = await db.partner_users.find_one({"id": vid, "role": "vendor"}, {"_id": 0, "password_hash": 0})
    if not v or not _is_public(v):
        raise HTTPException(status_code=404, detail="Partner not found")
    now = datetime.now(timezone.utc)
    p = v.get("profile", {})
    lead = {"id": str(uuid.uuid4()), "vendor_id": vid, "vendor_name": p.get("company_name") or v["name"],
            "customer_id": c["id"], "customer_name": c.get("name"), "customer_mobile": c["mobile"],
            "city": body.city or (p.get("service_cities", "") or "").split(",")[0].strip(),
            "category": body.category or (v.get("categories") or [""])[0],
            "project_requirement": body.project_requirement, "contact_event_type": "contact_reveal",
            "source": "Vendor Listing", "status": "new", "created_at": now.isoformat(),
            "date": now.strftime("%Y-%m-%d"), "time": now.strftime("%H:%M")}
    await db.leads.insert_one(lead)
    await db.partner_users.update_one({"id": vid}, {"$inc": {"stats.leads_received": 1}})
    await db.vendor_notifications.insert_one({"id": str(uuid.uuid4()), "vendor_id": vid, "type": "lead",
        "title": "New customer lead", "body": f"{c.get('name')} is interested — {body.project_requirement[:80]}",
        "lead_id": lead["id"], "read": False, "created_at": now.isoformat()})
    lead_html = _email_shell("New vendor lead", [
        ("Vendor", lead["vendor_name"]), ("Category", lead["category"]), ("City", lead["city"]),
        ("Customer", lead["customer_name"]), ("Customer Mobile", lead["customer_mobile"]),
        ("Requirement", lead["project_requirement"]),
        ("When", f'{lead["date"]} {lead["time"]} UTC'),
    ], "A customer requested this partner's contact via the Nirmantra vendor network.")
    await send_notification_email(f"New lead: {lead['customer_name']} → {lead['vendor_name']}", lead_html)
    return {"ok": True, "lead_id": lead["id"],
            "contact": {"phone": v.get("mobile"), "email": v.get("email"),
                        "instagram": (p.get("social", {}) or {}).get("instagram", ""),
                        "company_name": p.get("company_name") or v["name"]}}

# ---------- Reviews (verified customer only) ----------
async def _can_review(vid, customer_id):
    return await db.leads.find_one({"vendor_id": vid, "customer_id": customer_id, "status": {"$in": ["closed", "converted", "completed"]}}, {"_id": 0, "id": 1}) is not None

@api_router.get("/partner/public/vendor/{vid}/can-review")
async def can_review(vid: str, c=Depends(get_contact_identity)):
    return {"eligible": await _can_review(vid, c["id"])}

class ReviewBody(BaseModel):
    rating: int
    review: str

@api_router.post("/partner/public/vendor/{vid}/review")
async def add_customer_review(vid: str, body: ReviewBody, c=Depends(get_contact_identity)):
    if not await _can_review(vid, c["id"]):
        raise HTTPException(status_code=403, detail="Only customers who completed a project with this partner via Nirmantra can review.")
    review = {"id": str(uuid.uuid4()), "customer_name": c.get("name"), "customer_id": c["id"],
              "rating": max(1, min(5, body.rating)), "review": body.review, "verified_customer": True,
              "status": "approved", "created_at": datetime.now(timezone.utc).isoformat()}
    await db.partner_users.update_one({"id": vid}, {"$push": {"profile.reviews": review}})
    return {"ok": True}

# ---------- Vendor leads dashboard ----------
LEAD_STATUSES = ["new", "contacted", "pending", "closed", "converted"]

@api_router.get("/partner/vendor/leads")
async def vendor_leads(user=Depends(require("vendor"))):
    leads = await db.leads.find({"vendor_id": user["id"]}, {"_id": 0}).sort("created_at", -1).to_list(2000)
    def cnt(s): return sum(1 for l in leads if l.get("status") == s)
    return {"leads": [{k: val for k, val in l.items() if k != "customer_id"} for l in leads],
            "total": len(leads), "new": cnt("new"), "contacted": cnt("contacted"),
            "pending": cnt("pending"), "closed": cnt("closed"), "converted": cnt("converted")}

class LeadStatusBody(BaseModel):
    status: str

@api_router.put("/partner/vendor/leads/{lid}/status")
async def vendor_lead_status(lid: str, body: LeadStatusBody, user=Depends(require("vendor"))):
    if body.status not in LEAD_STATUSES:
        raise HTTPException(status_code=400, detail="Invalid status")
    await db.leads.update_one({"id": lid, "vendor_id": user["id"]}, {"$set": {"status": body.status, "updated_at": datetime.now(timezone.utc).isoformat()}})
    return {"ok": True}

# ---------- Admin leads dashboard ----------
@api_router.get("/partner/manage/customers")
async def manage_customers(user=Depends(require("admin", "manager"))):
    users = await db.users.find({}, {"_id": 0, "user_id": 1, "name": 1, "email": 1, "created_at": 1}).to_list(20000)
    projects = await db.projects.find({}, {"_id": 0, "id": 1, "user_id": 1, "name": 1, "city": 1, "budget": 1, "construction_type": 1, "created_at": 1, "report.overall_score": 1}).to_list(50000)
    proj_by_user = {}
    by_city = {}
    proj_rows = []
    umap = {u["user_id"]: u for u in users}
    for p in projects:
        proj_by_user.setdefault(p["user_id"], []).append(p)
        city = (p.get("city") or "—").strip() or "—"
        by_city[city] = by_city.get(city, 0) + 1
        owner = umap.get(p["user_id"], {})
        proj_rows.append({"id": p.get("id"), "name": p.get("name"), "city": city,
                          "budget": p.get("budget"), "construction_type": p.get("construction_type"),
                          "score": (p.get("report") or {}).get("overall_score"),
                          "owner_name": owner.get("name", "—"), "owner_email": owner.get("email", "—"),
                          "created_at": p.get("created_at")})
    proj_rows.sort(key=lambda x: x.get("created_at") or "", reverse=True)
    cust_rows = []
    for u in users:
        ps = proj_by_user.get(u["user_id"], [])
        cust_rows.append({"user_id": u["user_id"], "name": u.get("name", "—"), "email": u.get("email", "—"),
                          "created_at": u.get("created_at"), "project_count": len(ps),
                          "cities": sorted({(p.get("city") or "").strip() for p in ps if p.get("city")})})
    cust_rows.sort(key=lambda x: x.get("created_at") or "", reverse=True)
    website_chats = len(await db.public_chat_messages.distinct("session_id"))
    project_chat_users = len(await db.chat_messages.distinct("user_id"))
    return {
        "totals": {"customers": len(users), "projects": len(projects),
                   "projects_with_report": sum(1 for p in projects if p.get("report")),
                   "website_ai_chats": website_chats, "project_ai_chat_users": project_chat_users},
        "by_city": dict(sorted(by_city.items(), key=lambda x: -x[1])),
        "customers": cust_rows, "projects": proj_rows,
    }

@api_router.get("/partner/manage/leads")
async def manage_leads(vendor_id: Optional[str] = None, city: Optional[str] = None, category: Optional[str] = None,
                       status: Optional[str] = None, date_from: Optional[str] = None, date_to: Optional[str] = None,
                       user=Depends(require("admin", "manager"))):
    q = {}
    if vendor_id: q["vendor_id"] = vendor_id
    if city: q["city"] = city
    if category: q["category"] = category
    if status and status != "all": q["status"] = status
    if date_from or date_to:
        q["date"] = {}
        if date_from: q["date"]["$gte"] = date_from
        if date_to: q["date"]["$lte"] = date_to
    leads = await db.leads.find(q, {"_id": 0}).sort("created_at", -1).to_list(5000)
    def cnt(s): return sum(1 for l in leads if l.get("status") == s)
    by_city = {}; by_cat = {}; by_vendor = {}
    for l in leads:
        by_city[l.get("city", "—")] = by_city.get(l.get("city", "—"), 0) + 1
        by_cat[l.get("category", "—")] = by_cat.get(l.get("category", "—"), 0) + 1
        by_vendor[l.get("vendor_name", "—")] = by_vendor.get(l.get("vendor_name", "—"), 0) + 1
    return {"leads": leads, "total": len(leads), "new": cnt("new"), "contacted": cnt("contacted"),
            "pending": cnt("pending"), "closed": cnt("closed"), "converted": cnt("converted"),
            "by_city": by_city, "by_category": by_cat, "by_vendor": by_vendor}

@api_router.get("/partner/manage/leads/export.xlsx")
async def manage_leads_export(status: Optional[str] = None, user=Depends(require("admin", "manager"))):
    q = {} if not status or status == "all" else {"status": status}
    leads = await db.leads.find(q, {"_id": 0}).sort("created_at", -1).to_list(5000)
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = Workbook(); ws = wb.active; ws.title = "Leads"
    teal = PatternFill("solid", fgColor="0E9AA7"); hdr = Font(bold=True, color="FFFFFF")
    cols = [("Vendor", "vendor_name"), ("Category", "category"), ("City", "city"), ("Customer", "customer_name"),
            ("Customer Mobile", "customer_mobile"), ("Lead Date", "date"), ("Lead Time", "time"),
            ("Project Requirement", "project_requirement"), ("Lead Status", "status")]
    ws.append([c[0] for c in cols])
    for cc in ws[1]: cc.fill = teal; cc.font = hdr
    for l in leads: ws.append([l.get(k, "") for _, k in cols])
    for i, w in enumerate([26, 20, 16, 20, 16, 14, 10, 44, 12], 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    buf = io.BytesIO(); wb.save(buf); buf.seek(0)
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=nirmantra_leads.xlsx"})

@api_router.put("/partner/manage/leads/{lid}/status")
async def manage_lead_status(lid: str, body: LeadStatusBody, user=Depends(require("admin", "manager"))):
    if body.status not in LEAD_STATUSES:
        raise HTTPException(status_code=400, detail="Invalid status")
    await db.leads.update_one({"id": lid}, {"$set": {"status": body.status}})
    return {"ok": True}

# ---------- Admin: verify, edit, review moderation, cities ----------
class VerifyBody(BaseModel):
    verified: bool

@api_router.put("/partner/manage/vendors/{vid}/verify")
async def manage_verify(vid: str, body: VerifyBody, user=Depends(require("admin"))):
    await db.partner_users.update_one({"id": vid, "role": "vendor"}, {"$set": {"verified": body.verified}})
    await db.vendor_notes.insert_one({"id": str(uuid.uuid4()), "vendor_id": vid,
        "note": f"{'Verified as Nirmantra Partner' if body.verified else 'Verification removed'} by {user['name']}",
        "author": user["name"], "type": "verify", "created_at": datetime.now(timezone.utc).isoformat()})
    return {"ok": True}

@api_router.put("/partner/manage/vendors/{vid}/profile")
async def manage_edit_profile(vid: str, body: dict, user=Depends(require("admin", "manager"))):
    update = {}
    for k in ("name", "email", "categories"):
        if k in body: update[k] = body[k]
    if "profile" in body and isinstance(body["profile"], dict):
        cur = await db.partner_users.find_one({"id": vid}, {"_id": 0, "profile": 1})
        prof = cur.get("profile", {}) or {}; prof.update(body["profile"]); update["profile"] = prof
    if update:
        await db.partner_users.update_one({"id": vid, "role": "vendor"}, {"$set": update})
    return {"ok": True}

@api_router.delete("/partner/manage/vendors/{vid}")
async def manage_remove(vid: str, user=Depends(require("admin"))):
    await db.partner_users.update_one({"id": vid, "role": "vendor"}, {"$set": {"status": "removed", "verified": False}})
    return {"ok": True}

@api_router.get("/partner/manage/vendors/{vid}/reviews")
async def manage_reviews(vid: str, user=Depends(require("admin", "manager"))):
    v = await db.partner_users.find_one({"id": vid}, {"_id": 0, "profile.reviews": 1})
    return (v.get("profile", {}) or {}).get("reviews", []) if v else []

class ReviewModBody(BaseModel):
    status: str

@api_router.put("/partner/manage/vendors/{vid}/reviews/{rid}")
async def manage_review_mod(vid: str, rid: str, body: ReviewModBody, user=Depends(require("admin", "manager"))):
    await db.partner_users.update_one({"id": vid, "profile.reviews.id": rid}, {"$set": {"profile.reviews.$.status": body.status}})
    return {"ok": True}

# ---------- Cities management ----------
@api_router.get("/partner/manage/cities")
async def list_cities_admin(user=Depends(require("admin", "manager"))):
    return await db.vendor_cities.find({}, {"_id": 0}).sort("name", 1).to_list(500)

@api_router.post("/partner/manage/cities")
async def add_city(body: dict, user=Depends(require("admin"))):
    doc = {"id": str(uuid.uuid4()), "name": body.get("name", "").strip()}
    await db.vendor_cities.insert_one(doc)
    return {k: v for k, v in doc.items() if k != "_id"}

@api_router.delete("/partner/manage/cities/{cid}")
async def del_city(cid: str, user=Depends(require("admin"))):
    await db.vendor_cities.delete_one({"id": cid})
    return {"ok": True}

DUMMY_CITIES = ["Delhi", "Noida", "Gurgaon", "Ghaziabad", "Faridabad", "Bengaluru", "Hyderabad", "Pune"]

async def seed_dummy_vendors():
    if await db.partner_users.count_documents({"role": "vendor", "is_dummy": True}) > 0:
        return
    cats = await db.vendor_categories.find({"parent_id": None}, {"_id": 0}).to_list(500)
    for i, c in enumerate(cats):
        city = DUMMY_CITIES[i % len(DUMMY_CITIES)]
        name = f"{c['name']} — {city} Experts"
        uid = str(uuid.uuid4())
        reviews = [{"id": str(uuid.uuid4()), "customer_name": n, "rating": r, "review": "Great work and on-time delivery.",
                    "status": "approved", "created_at": datetime.now(timezone.utc).isoformat()}
                   for n, r in [("Amit S.", 5), ("Priya K.", 4), ("Rahul M.", 5)]]
        doc = {
            "id": uid, "role": "vendor", "is_dummy": True, "mobile": f"90000{i:05d}",
            "name": f"{city} {c['name'].split()[0]} Team", "email": f"vendor{i}@example.com",
            "status": "approved", "verified_mobile": True, "categories": [c["name"]],
            "stats": {"profile_views": 40 + i, "leads_received": 5, "leads_accepted": 3, "quotations": 4, "avg_response_time": "2 hrs", "subscription": "Free"},
            "profile": {
                "company_name": name, "about": f"Experienced {c['name']} serving {city} and nearby areas with quality workmanship.",
                "experience_years": 5 + (i % 15), "team_size": f"{5 + (i % 20)}", "working_hours": "9 AM – 7 PM",
                "languages": "Hindi, English", "business_address": f"{city}, India", "map_location": "https://maps.google.com",
                "service_cities": f"{city}, {DUMMY_CITIES[(i+1) % len(DUMMY_CITIES)]}", "service_areas": "Central, South, West zones",
                "social": {"website": "https://example.com", "instagram": "https://instagram.com", "facebook": "https://facebook.com"},
                "documents": {"gst": "22AAAAA0000A1Z5", "pan": "AAAAA0000A"}, "reviews": reviews, "media": [],
            },
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        await db.partner_users.insert_one(doc)
    logger.info(f"Seeded {len(cats)} dummy vendors")

async def migrate_vendors_public():
    # Seed managed cities once
    if await db.vendor_cities.count_documents({}) == 0:
        await db.vendor_cities.insert_many([{"id": str(uuid.uuid4()), "name": c} for c in METRO_CITIES])
    # Make demo vendors Live + Verified and enrich new profile fields (idempotent)
    dummies = await db.partner_users.find({"role": "vendor", "is_dummy": True}, {"_id": 0}).to_list(2000)
    for v in dummies:
        p = v.get("profile", {}) or {}
        cat = (v.get("categories") or ["Contractor"])[0]
        city = (p.get("service_cities", "") or "City").split(",")[0].strip()
        set_fields = {"status": "live", "verified": True}
        pset = {}
        if not p.get("intro"):
            pset["profile.intro"] = (f"{p.get('company_name', cat)} is a Nirmantra Verified {cat} based in {city}, "
                f"delivering dependable, on-time workmanship for independent home builders. Transparent pricing, quality materials and clear communication on every project.")[:600]
        if not p.get("projects_handled"):
            pset["profile.projects_handled"] = 20 + (hash(v["id"]) % 180)
        if not p.get("services"):
            pset["profile.services"] = f"{cat} services, consultation, execution, site supervision"
        if not p.get("team"):
            pset["profile.team"] = "Experienced project lead, site engineers and skilled on-ground crew"
        if not p.get("subcategory"):
            pset["profile.subcategory"] = "Residential"
        set_fields.update(pset)
        await db.partner_users.update_one({"id": v["id"]}, {"$set": set_fields})
    logger.info(f"migrate_vendors_public: {len(dummies)} demo vendors set Live+Verified")


# ============================================================
#  NCIS ESTIMATE STUDIO  (fully admin-editable, no hardcoded rates)
# ============================================================
def _pkg(name, pct):
    return {"id": str(uuid.uuid4()), "name": name, "pct": pct,
            "upgrades": [{"label": "Standard", "multiplier": 1.0}, {"label": "Premium", "multiplier": 1.3}, {"label": "Luxury", "multiplier": 1.6}]}

DEFAULT_ESTIMATE_CONFIG = {
    "base_rates": [
        {"id": "economy", "name": "Economy", "rate": 1500}, {"id": "standard", "name": "Standard", "rate": 1800},
        {"id": "classic", "name": "Classic", "rate": 2100}, {"id": "premium", "name": "Premium", "rate": 2400},
        {"id": "luxury", "name": "Luxury", "rate": 2800}, {"id": "ultra", "name": "Ultra Luxury", "rate": 3500},
    ],
    "packages": [
        _pkg("Structure", 25), _pkg("Foundation", 6), _pkg("Masonry", 7), _pkg("Flooring", 8),
        _pkg("Doors & Windows", 7), _pkg("Electrical", 6), _pkg("Lighting", 3), _pkg("Plumbing", 6),
        _pkg("Bathroom Fixtures", 4), _pkg("Kitchen", 5), _pkg("Wardrobes", 4), _pkg("False Ceiling", 3),
        _pkg("Painting", 4), _pkg("Elevation", 4), _pkg("External Development", 3), _pkg("Miscellaneous", 5),
    ],
    "foundation": {"default_depth_ft": 6, "extra_rate_per_ft_per_sqft": 50},
    "plinth": {"default_ft": 1.5, "extra_rate_per_ft_per_sqft": 50},
    "basement": {"rate_per_sqft": 2100},
}

def _tiers(pairs):
    return [{"label": l, "multiplier": m} for l, m in pairs]

MATERIALS = {
    "Structure": _tiers([("Economy Steel", 1.0), ("Kamdhenu", 1.05), ("Rathi", 1.09), ("SAIL", 1.13), ("JSW", 1.17), ("Tata Tiscon", 1.22)]),
    "Masonry": _tiers([("JK Cement", 1.0), ("Shree", 1.03), ("ACC", 1.06), ("Ambuja", 1.09), ("UltraTech", 1.12), ("Dalmia", 1.15)]),
    "Doors & Windows": _tiers([("Aluminium", 1.0), ("Premium Aluminium", 1.15), ("uPVC", 1.3), ("Premium uPVC", 1.5), ("System Aluminium", 1.85)]),
    "Flooring": _tiers([("Basic Tiles", 1.0), ("Premium Tiles", 1.25), ("Vitrified", 1.5), ("Marble", 2.0), ("Italian Marble", 3.0), ("Imported Stone", 3.8)]),
    "Plumbing": _tiers([("Economy", 1.0), ("Parryware", 1.2), ("Jaquar", 1.5), ("Kohler", 1.9), ("Grohe", 2.3), ("Imported", 2.8)]),
    "Bathroom Fixtures": _tiers([("Basic", 1.0), ("Premium", 1.4), ("Luxury", 1.9), ("Ultra Luxury", 2.6)]),
    "Electrical": _tiers([("Economy", 1.0), ("Anchor", 1.15), ("Havells", 1.4), ("Legrand", 1.7), ("Schneider", 2.0), ("ABB", 2.3)]),
    "Lighting": _tiers([("Basic", 1.0), ("Philips", 1.3), ("Havells", 1.5), ("Wipro", 1.6), ("Luxury Lighting", 2.4)]),
    "Painting": _tiers([("Economy", 1.0), ("Asian Tractor", 1.1), ("Asian Premium", 1.3), ("Asian Royale", 1.6), ("Dulux Velvet", 1.9), ("Luxury Imported", 2.5)]),
    "Kitchen": _tiers([("Carpenter Finish", 1.0), ("Factory Basic", 1.3), ("Factory Premium", 1.7), ("Factory Luxury", 2.2), ("Imported Kitchen", 3.0)]),
    "Wardrobes": _tiers([("Carpenter Finish", 1.0), ("Factory Finish", 1.3), ("Premium Factory", 1.7), ("Luxury", 2.2)]),
    "False Ceiling": _tiers([("No Ceiling", 0.0), ("Basic", 1.0), ("Premium", 1.5), ("Designer", 2.2)]),
}

@api_router.get("/estimate/config")
async def get_estimate_config():
    rc = await db.estimate_config.find_one({"id": "default"}, {"_id": 0})
    cfg = rc["config"] if rc else DEFAULT_ESTIMATE_CONFIG
    for p in cfg.get("packages", []):
        if p["name"] in MATERIALS:
            p["upgrades"] = MATERIALS[p["name"]]
    cfg["materials_enabled"] = True
    return cfg

class ExplainBody(BaseModel):
    selections: List[dict]  # [{package, brand, base, current}]
    total: float
    base_total: float

@api_router.post("/estimate/explain")
async def estimate_explain(body: ExplainBody):
    upgraded = [s for s in body.selections if (s.get("current", 0) - s.get("base", 0)) > 1]
    if not upgraded:
        return {"text": "You're at the base specification. Upgrade any work package (brand/finish) to see how it affects your project cost and get value-for-money guidance."}
    lines = "\n".join(f"- {s['package']}: {s['brand']} (+₹{round(s['current']-s['base']):,})" for s in sorted(upgraded, key=lambda x: -(x['current']-x['base']))[:6])
    prompt = f"""A homeowner is configuring a construction estimate. Base construction is ₹{round(body.base_total):,}; current total is ₹{round(body.total):,}.
They upgraded these work packages (brand/finish and extra cost):
{lines}

In 4-6 short sentences, explain WHY the cost increased, what quality/durability benefit each major upgrade gives, and give ONE practical value-for-money tip (e.g. a comparable cheaper brand) for the biggest driver. Use INR, India context. Be concise and advisory. Do not use markdown headings."""
    try:
        chat = LlmChat(api_key=EMERGENT_LLM_KEY, session_id=f"estimate_{uuid.uuid4().hex[:8]}",
                       system_message="You are Nirmantra.ai's construction cost advisor. Practical, trustworthy, India-specific.").with_model("anthropic", CLAUDE_MODEL)
        text = await chat.send_message(UserMessage(text=prompt))
        return {"text": text.strip()}
    except Exception as e:
        logger.error(f"estimate explain error: {e}")
        return {"text": "Your upgrades increased the cost because premium brands and finishes carry higher material and labour rates. Consider mid-tier brands (e.g. Kohler vs Grohe, Vitrified vs Marble) for a similar look at better value."}

@api_router.put("/estimate/config")
async def set_estimate_config(config: dict, user=Depends(require("admin"))):
    if not isinstance(config.get("base_rates"), list) or not config["base_rates"]:
        raise HTTPException(status_code=400, detail="base_rates must be a non-empty list")
    if not isinstance(config.get("packages"), list) or not config["packages"]:
        raise HTTPException(status_code=400, detail="packages must be a non-empty list")
    for r in config["base_rates"]:
        if not isinstance(r.get("rate"), (int, float)):
            raise HTTPException(status_code=400, detail=f"Invalid rate for {r.get('name','')}")
    for p in config["packages"]:
        if not isinstance(p.get("pct"), (int, float)) or not p.get("upgrades"):
            raise HTTPException(status_code=400, detail=f"Invalid package: {p.get('name','')}")
    for grp in ("foundation", "plinth", "basement"):
        if not isinstance(config.get(grp), dict):
            raise HTTPException(status_code=400, detail=f"Missing {grp} rules")
    await db.estimate_config.update_one({"id": "default"}, {"$set": {"id": "default", "config": config}}, upsert=True)
    return {"ok": True}

async def seed_estimate_config():
    if await db.estimate_config.count_documents({"id": "default"}) == 0:
        await db.estimate_config.insert_one({"id": "default", "config": DEFAULT_ESTIMATE_CONFIG})
        logger.info("Seeded estimate config")

async def seed_partner_system():
    if await db.vendor_categories.count_documents({}) == 0:
        await db.vendor_categories.insert_many([{"id": str(uuid.uuid4()), "name": n, "parent_id": None} for n in DEFAULT_CATEGORIES])
        logger.info("Seeded default vendor categories")
    if await db.reward_config.count_documents({"id": "default"}) == 0:
        await db.reward_config.insert_one({"id": "default", "config": DEFAULT_REWARDS})
    for email_key, pass_key, role, name in [("ADMIN_EMAIL", "ADMIN_PASSWORD", "admin", "Super Admin"), ("MANAGER_EMAIL", "MANAGER_PASSWORD", "manager", "Vendor Manager")]:
        email = os.environ.get(email_key, "").lower()
        pw = os.environ.get(pass_key, "")
        if not email:
            continue
        ex = await db.partner_users.find_one({"email": email})
        if not ex:
            await db.partner_users.insert_one({"id": str(uuid.uuid4()), "email": email, "password_hash": hash_pw(pw),
                "name": name, "role": role, "created_at": datetime.now(timezone.utc).isoformat()})
        elif not verify_pw(pw, ex.get("password_hash", "")):
            await db.partner_users.update_one({"email": email}, {"$set": {"password_hash": hash_pw(pw)}})
    logger.info("Partner system seeded")

# ============================================================
#  HOMEPAGE TESTIMONIALS — admin-managed, illustrative until verified
# ============================================================
DEFAULT_TESTIMONIALS = [
    {
        "customer_name": "Amit & Neha Sharma", "initials": "AS", "city": "Noida", "locality": "Sector 150",
        "customer_type": "Homeowners", "project_type": "New home",
        "review": "We had quotations from two contractors and honestly couldn't understand why there was such a big difference in the rates. Nirmantra helped us understand the major cost heads and what questions we should ask before finalising anyone. It made the whole discussion with contractors much easier.",
        "display_order": 1, "verified": False, "published": True,
    },
    {
        "customer_name": "Rohit Mehta", "initials": "RM", "city": "Gurugram", "locality": "",
        "customer_type": "Homeowner", "project_type": "New home",
        "review": "I work in finance, not construction, so BOQs and material specifications were completely new to me. What I liked was that Nirmantra explained things in simple language instead of just giving me another estimate. I could finally understand where my money was actually going.",
        "display_order": 2, "verified": False, "published": True,
    },
    {
        "customer_name": "Sanjay Khanna", "initials": "SK", "city": "Delhi", "locality": "South Delhi",
        "customer_type": "Homeowner", "project_type": "Renovation",
        "review": "During renovation, every vendor had a different opinion about what material we should use. After a point it became very confusing. Nirmantra helped us compare the options on cost, quality and actual requirement. It gave us a much clearer basis to take the final decision.",
        "display_order": 3, "verified": False, "published": True,
    },
]

async def seed_testimonials():
    if await db.testimonials.count_documents({}) == 0:
        now = datetime.now(timezone.utc).isoformat()
        await db.testimonials.insert_many([
            {"id": str(uuid.uuid4()), **t, "created_at": now} for t in DEFAULT_TESTIMONIALS
        ])
        logger.info("Seeded default homeowner testimonials")

def _testimonial_public(t):
    return {
        "id": t["id"], "customer_name": t.get("customer_name", ""), "initials": t.get("initials", ""),
        "city": t.get("city", ""), "locality": t.get("locality", ""), "customer_type": t.get("customer_type", "Homeowner"),
        "review": t.get("review", ""), "project_type": t.get("project_type", ""),
        "verified": bool(t.get("verified", False)), "display_order": t.get("display_order", 0),
    }

class TestimonialBody(BaseModel):
    customer_name: str
    initials: str = ""
    city: str = ""
    locality: str = ""
    customer_type: str = "Homeowner"
    review: str
    project_type: str = ""
    display_order: int = 0
    verified: bool = False
    published: bool = True

@api_router.get("/testimonials")
async def list_testimonials_public():
    rows = await db.testimonials.find({"published": True}).sort("display_order", 1).to_list(50)
    return [_testimonial_public(t) for t in rows]

@api_router.get("/partner/testimonials")
async def list_testimonials_admin(user=Depends(require("admin", "manager"))):
    rows = await db.testimonials.find({}, {"_id": 0}).sort("display_order", 1).to_list(200)
    return rows

@api_router.post("/partner/testimonials")
async def create_testimonial(body: TestimonialBody, user=Depends(require("admin"))):
    doc = {"id": str(uuid.uuid4()), **body.model_dump(), "created_at": datetime.now(timezone.utc).isoformat()}
    if not doc.get("initials"):
        parts = [p for p in doc["customer_name"].replace("&", " ").split() if p]
        doc["initials"] = "".join(p[0] for p in parts[:2]).upper()
    await db.testimonials.insert_one(doc)
    return {k: v for k, v in doc.items() if k != "_id"}

@api_router.put("/partner/testimonials/{tid}")
async def update_testimonial(tid: str, body: TestimonialBody, user=Depends(require("admin"))):
    res = await db.testimonials.update_one({"id": tid}, {"$set": body.model_dump()})
    if res.matched_count == 0:
        raise HTTPException(status_code=404, detail="Testimonial not found")
    return {"ok": True}

@api_router.delete("/partner/testimonials/{tid}")
async def delete_testimonial(tid: str, user=Depends(require("admin"))):
    await db.testimonials.delete_one({"id": tid})
    return {"ok": True}


# ============================================================
#  MATERIAL INTELLIGENCE — Save / Confidence / AI Recommendation / BOQ / Downloads
# ============================================================
BOQ_PRICE = 199.0
BOQ_COUPON = {"code": "FREEBOQ100", "limit": 100, "discount_pct": 100}

def _estimate_public(e):
    return {k: v for k, v in e.items() if k != "_id"}

class SaveEstimateBody(BaseModel):
    project_id: str
    inputs: dict
    selections: List[dict]
    totals: dict
    options: dict

def _confidence_from_cats(cats):
    has_arch = "floor_plan" in cats
    has_struct = "structural" in cats
    has_soil = "soil_report" in cats
    if has_arch and has_struct and has_soil:
        score, band = 97, "High"
    elif has_arch and (has_struct or has_soil):
        score, band = 88, "Good"
    elif has_arch:
        score, band = 80, "Good"
    else:
        score, band = 68, "Assumed"
    missing = []
    if not has_arch: missing.append("Architectural / Floor Plan")
    if not has_struct: missing.append("Structural Drawing")
    if not has_soil: missing.append("Soil Report")
    return {"score": score, "band": band, "has_architectural": has_arch,
            "has_structural": has_struct, "has_soil": has_soil, "missing": missing}

@api_router.get("/estimate/confidence/{project_id}")
async def estimate_confidence(project_id: str, user=Depends(get_current_user)):
    p = await db.projects.find_one({"id": project_id, "user_id": user["user_id"]}, {"_id": 0})
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    docs = await db.documents.find({"project_id": project_id, "is_deleted": False}, {"_id": 0, "category": 1}).to_list(200)
    cats = set(d.get("category") for d in docs)
    return _confidence_from_cats(cats)

@api_router.post("/estimate/save")
async def estimate_save(body: SaveEstimateBody, user=Depends(get_current_user)):
    p = await db.projects.find_one({"id": body.project_id, "user_id": user["user_id"]}, {"_id": 0})
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    docs = await db.documents.find({"project_id": body.project_id, "is_deleted": False}, {"_id": 0, "category": 1}).to_list(200)
    conf = _confidence_from_cats(set(d.get("category") for d in docs))
    eid = str(uuid.uuid4())
    doc = {
        "id": eid, "user_id": user["user_id"], "project_id": body.project_id,
        "project_name": p.get("name"), "inputs": body.inputs, "selections": body.selections,
        "totals": body.totals, "options": body.options, "confidence": conf,
        "boq_paid": False, "boq": None, "recommendation": None,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    await db.estimates.insert_one(doc)
    return _estimate_public(doc)

@api_router.get("/estimate/list")
async def estimate_list(project_id: Optional[str] = None, user=Depends(get_current_user)):
    q = {"user_id": user["user_id"]}
    if project_id:
        q["project_id"] = project_id
    items = await db.estimates.find(q, {"_id": 0, "boq": 0}).sort("created_at", -1).to_list(200)
    return items

@api_router.get("/estimate/item/{eid}")
async def estimate_item(eid: str, user=Depends(get_current_user)):
    e = await db.estimates.find_one({"id": eid, "user_id": user["user_id"]}, {"_id": 0})
    if not e:
        raise HTTPException(status_code=404, detail="Estimate not found")
    return e

class RecommendBody(BaseModel):
    selections: List[dict]
    total: float
    base_total: float
    estimate_id: Optional[str] = None

@api_router.post("/estimate/recommendation")
async def estimate_recommendation(body: RecommendBody, user=Depends(get_current_user)):
    upgraded = [s for s in body.selections if (s.get("current", 0) - s.get("base", 0)) > 1]
    lines = "\n".join(f"- {s['package']}: {s.get('brand','')} (base ₹{round(s.get('base',0)):,} → now ₹{round(s.get('current',0)):,})"
                      for s in sorted(body.selections, key=lambda x: -(x.get('current',0)-x.get('base',0)))[:10])
    prompt = f"""A homeowner configured a residential construction estimate in India.
Base construction cost: ₹{round(body.base_total):,}. Current total: ₹{round(body.total):,}.
Work packages and selected brand/finish:
{lines}

Respond with ONLY a valid JSON object (no markdown, no code fences):
{{
  "why": "<3-4 sentences explaining WHY the total cost is at this level and what drove any increase, India context, INR>",
  "alternatives": [ {{"package": "<name>", "from": "<current brand>", "to": "<cheaper comparable brand>", "note": "<why this saves money with similar quality>"}} ],
  "verdict": "<one-line value-for-money verdict>"
}}
Give 2-4 alternatives targeting the biggest cost drivers. If already at base spec, return alternatives as an empty array and explain it's already economical."""
    try:
        chat = LlmChat(api_key=EMERGENT_LLM_KEY, session_id=f"rec_{uuid.uuid4().hex[:8]}",
                       system_message="You are Nirmantra.ai's expert construction cost advisor. Practical, trustworthy, India-specific.").with_model("anthropic", CLAUDE_MODEL)
        raw = (await chat.send_message(UserMessage(text=prompt))).strip()
        if raw.startswith("```"):
            raw = raw.split("```", 2)[1]
            if raw.startswith("json"): raw = raw[4:]
            raw = raw.strip().rstrip("`").strip()
        data = json.loads(raw[raw.find("{"): raw.rfind("}") + 1])
    except Exception as e:
        logger.error(f"recommendation error: {e}")
        data = {"why": "Your total reflects the brands and finishes selected — premium brands carry higher material and labour rates. Foundation, structure and finishing typically drive the largest share.",
                "alternatives": [], "verdict": "Consider mid-tier brands on the largest packages for the best value."}
    if body.estimate_id:
        await db.estimates.update_one({"id": body.estimate_id, "user_id": user["user_id"]}, {"$set": {"recommendation": data}})
    return data

class BoqCheckout(BaseModel):
    estimate_id: str
    origin_url: str

@api_router.get("/estimate/boq/coupon")
async def boq_coupon_status():
    used = len(await db.coupon_redemptions.distinct("user_id", {"code": BOQ_COUPON["code"]}))
    remaining = max(0, BOQ_COUPON["limit"] - used)
    return {"code": BOQ_COUPON["code"], "limit": BOQ_COUPON["limit"], "remaining": remaining, "active": remaining > 0}

class BoqCoupon(BaseModel):
    estimate_id: str
    code: str

@api_router.post("/estimate/boq/apply-coupon")
async def boq_apply_coupon(body: BoqCoupon, user=Depends(get_current_user)):
    est = await db.estimates.find_one({"id": body.estimate_id, "user_id": user["user_id"]}, {"_id": 0})
    if not est:
        raise HTTPException(status_code=404, detail="Estimate not found")
    code = (body.code or "").strip().upper()
    if code != BOQ_COUPON["code"]:
        raise HTTPException(status_code=400, detail="Invalid coupon code")
    if est.get("boq_paid"):
        return {"unlocked": True, "already": True}
    already = await db.coupon_redemptions.find_one({"code": code, "user_id": user["user_id"]}, {"_id": 0})
    if not already:
        used = len(await db.coupon_redemptions.distinct("user_id", {"code": code}))
        if used >= BOQ_COUPON["limit"]:
            raise HTTPException(status_code=400, detail="This launch offer is fully claimed (first 100 customers only).")
    await db.coupon_redemptions.insert_one({"id": str(uuid.uuid4()), "code": code, "user_id": user["user_id"],
        "estimate_id": body.estimate_id, "created_at": datetime.now(timezone.utc).isoformat()})
    await db.estimates.update_one({"id": body.estimate_id},
        {"$set": {"boq_paid": True, "boq_coupon": code, "boq_paid_at": datetime.now(timezone.utc).isoformat()}})
    used_now = len(await db.coupon_redemptions.distinct("user_id", {"code": code}))
    return {"unlocked": True, "remaining": max(0, BOQ_COUPON["limit"] - used_now)}

@api_router.post("/estimate/boq/checkout")
async def boq_checkout(body: BoqCheckout, request: Request, user=Depends(get_current_user)):
    est = await db.estimates.find_one({"id": body.estimate_id, "user_id": user["user_id"]}, {"_id": 0})
    if not est:
        raise HTTPException(status_code=404, detail="Estimate not found")
    if est.get("boq_paid"):
        return {"already_paid": True}
    host_url = str(request.base_url)
    stripe_checkout = StripeCheckout(api_key=STRIPE_API_KEY, webhook_url=f"{host_url}api/webhook/stripe")
    success_url = f"{body.origin_url}/payment/success?session_id={{CHECKOUT_SESSION_ID}}"
    cancel_url = f"{body.origin_url}/payment/cancel"
    req = CheckoutSessionRequest(amount=BOQ_PRICE, currency="inr", success_url=success_url, cancel_url=cancel_url,
        metadata={"purpose": "boq", "estimate_id": body.estimate_id, "user_id": user["user_id"]})
    try:
        session = await stripe_checkout.create_checkout_session(req)
    except Exception as e:
        logger.error(f"BOQ checkout error: {e}")
        raise HTTPException(status_code=502, detail="Payment session could not be created")
    await db.payment_transactions.insert_one({
        "session_id": session.session_id, "estimate_id": body.estimate_id, "purpose": "boq",
        "user_id": user["user_id"], "amount": BOQ_PRICE, "currency": "inr",
        "status": "initiated", "payment_status": "pending",
        "created_at": datetime.now(timezone.utc).isoformat(), "updated_at": datetime.now(timezone.utc).isoformat(),
    })
    return {"checkout_url": session.url, "session_id": session.session_id}

class BoqGenerate(BaseModel):
    estimate_id: str

# ---------- Razorpay (India payments) ----------
RAZORPAY_KEY_ID = os.environ.get("RAZORPAY_KEY_ID", "")
RAZORPAY_KEY_SECRET = os.environ.get("RAZORPAY_KEY_SECRET", "")
_rzp_client = razorpay.Client(auth=(RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET)) if (RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET) else None

class RzpOrder(BaseModel):
    purpose: str
    estimate_id: Optional[str] = None
    plan_id: Optional[str] = None

class RzpVerify(BaseModel):
    razorpay_order_id: str
    razorpay_payment_id: str
    razorpay_signature: str

@api_router.get("/razorpay/config")
async def razorpay_config():
    return {"key_id": RAZORPAY_KEY_ID, "enabled": bool(_rzp_client)}

async def _rzp_amount_for(body: RzpOrder, user):
    if body.purpose == "boq":
        est = await db.estimates.find_one({"id": body.estimate_id, "user_id": user["user_id"]}, {"_id": 0})
        if not est:
            raise HTTPException(status_code=404, detail="Estimate not found")
        if est.get("boq_paid"):
            raise HTTPException(status_code=400, detail="Already paid")
        return BOQ_PRICE, {"purpose": "boq", "estimate_id": body.estimate_id}
    if body.purpose == "plan":
        plan = await db.advisory_plans.find_one({"id": body.plan_id}, {"_id": 0})
        if not plan or not plan.get("price"):
            raise HTTPException(status_code=404, detail="Plan not found")
        return int(plan["price"]), {"purpose": "plan", "plan_id": body.plan_id, "plan_name": plan.get("name")}
    raise HTTPException(status_code=400, detail="Invalid purpose")

@api_router.post("/razorpay/create-order")
async def razorpay_create_order(body: RzpOrder, user=Depends(get_current_user)):
    if not _rzp_client:
        raise HTTPException(status_code=503, detail="Payments are not configured. Please try again later.")
    amount, meta = await _rzp_amount_for(body, user)
    try:
        order = await asyncio.to_thread(_rzp_client.order.create, {
            "amount": amount * 100, "currency": "INR", "payment_capture": 1,
            "notes": {**meta, "user_id": user["user_id"]}})
    except Exception as e:
        logger.error(f"Razorpay order error: {e}")
        raise HTTPException(status_code=502, detail="Could not start payment. Please try again.")
    await db.payment_transactions.insert_one({
        "provider": "razorpay", "order_id": order["id"], "amount": amount, "currency": "inr",
        "user_id": user["user_id"], **meta, "payment_status": "pending",
        "created_at": datetime.now(timezone.utc).isoformat()})
    return {"order_id": order["id"], "amount": amount * 100, "currency": "INR", "key_id": RAZORPAY_KEY_ID}

@api_router.post("/razorpay/verify")
async def razorpay_verify(body: RzpVerify, user=Depends(get_current_user)):
    if not _rzp_client:
        raise HTTPException(status_code=503, detail="Payments are not configured.")
    try:
        _rzp_client.utility.verify_payment_signature({
            "razorpay_order_id": body.razorpay_order_id,
            "razorpay_payment_id": body.razorpay_payment_id,
            "razorpay_signature": body.razorpay_signature})
    except Exception:
        await db.payment_transactions.update_one({"order_id": body.razorpay_order_id, "user_id": user["user_id"]},
            {"$set": {"payment_status": "failed"}})
        raise HTTPException(status_code=400, detail="Payment verification failed.")
    txn = await db.payment_transactions.find_one({"order_id": body.razorpay_order_id, "user_id": user["user_id"]}, {"_id": 0})
    if not txn:
        raise HTTPException(status_code=404, detail="Order not found")
    await db.payment_transactions.update_one({"order_id": body.razorpay_order_id},
        {"$set": {"payment_status": "paid", "razorpay_payment_id": body.razorpay_payment_id,
                  "paid_at": datetime.now(timezone.utc).isoformat()}})
    if txn.get("purpose") == "boq" and txn.get("estimate_id"):
        await db.estimates.update_one({"id": txn["estimate_id"], "user_id": user["user_id"]},
            {"$set": {"boq_paid": True}})
    elif txn.get("purpose") == "consult" and txn.get("consultation_id"):
        await db.consultations.update_one({"id": txn["consultation_id"]},
            {"$set": {"status": "paid_confirmed", "paid_at": datetime.now(timezone.utc).isoformat()}})
    elif txn.get("purpose") == "plan" and txn.get("plan_id"):
        await db.users.update_one({"user_id": user["user_id"]},
            {"$addToSet": {"plans": {"plan_id": txn["plan_id"], "name": txn.get("plan_name"),
                                     "purchased_at": datetime.now(timezone.utc).isoformat(),
                                     "order_id": body.razorpay_order_id}}})
    return {"paid": True, "purpose": txn.get("purpose")}

class ConsultRzpOrder(BaseModel):
    project_id: str
    tier: str
    preferred_date: str
    slot: str
    phone: str
    message: Optional[str] = ""
    promo_code: Optional[str] = ""

@api_router.post("/consultations/razorpay-order")
async def consult_razorpay_order(body: ConsultRzpOrder, user=Depends(get_current_user)):
    if not _rzp_client:
        raise HTTPException(status_code=503, detail="Payments are not configured. Please try again later.")
    p = await db.projects.find_one({"id": body.project_id, "user_id": user["user_id"]}, {"_id": 0})
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    pkg = CONSULT_PACKAGES.get(body.tier)
    if not pkg:
        raise HTTPException(status_code=400, detail="Invalid consultation tier")
    if body.slot not in SLOTS:
        raise HTTPException(status_code=400, detail="Invalid slot")
    if await _slot_taken(body.preferred_date, body.slot):
        raise HTTPException(status_code=409, detail="That slot is already booked. Please choose another.")

    amount = pkg["amount"]
    promo = (body.promo_code or "").strip().upper()
    applied_promo = None
    if promo:
        if promo not in PROMO_CODES:
            raise HTTPException(status_code=400, detail="Invalid promo code")
        if not pkg["discountable"]:
            raise HTTPException(status_code=400, detail="Promo codes are not applicable to on-site consultations")
        amount = PROMO_CODES[promo]
        applied_promo = promo

    consult_id = str(uuid.uuid4())
    await db.consultations.insert_one({
        "id": consult_id, "user_id": user["user_id"], "project_id": body.project_id,
        "tier": body.tier, "tier_label": pkg["label"], "mode": pkg["mode"], "duration": pkg["duration"],
        "preferred_date": body.preferred_date, "slot": body.slot, "slot_label": SLOTS[body.slot],
        "phone": body.phone, "message": body.message, "amount": amount, "promo_code": applied_promo,
        "status": "pending_payment", "created_at": datetime.now(timezone.utc).isoformat(),
    })
    try:
        order = await asyncio.to_thread(_rzp_client.order.create, {
            "amount": int(amount * 100), "currency": "INR", "payment_capture": 1,
            "notes": {"purpose": "consult", "consultation_id": consult_id, "user_id": user["user_id"]}})
    except Exception as e:
        logger.error(f"Razorpay consult order error: {e}")
        raise HTTPException(status_code=502, detail="Could not start payment. Please try again.")
    await db.payment_transactions.insert_one({
        "provider": "razorpay", "order_id": order["id"], "amount": amount, "currency": "inr",
        "user_id": user["user_id"], "purpose": "consult", "consultation_id": consult_id,
        "project_id": body.project_id, "payment_status": "pending",
        "created_at": datetime.now(timezone.utc).isoformat()})
    return {"order_id": order["id"], "amount": int(amount * 100), "currency": "INR", "key_id": RAZORPAY_KEY_ID}


@api_router.post("/estimate/boq/generate")
async def boq_generate(body: BoqGenerate, user=Depends(get_current_user)):
    est = await db.estimates.find_one({"id": body.estimate_id, "user_id": user["user_id"]}, {"_id": 0})
    if not est:
        raise HTTPException(status_code=404, detail="Estimate not found")
    if not est.get("boq_paid"):
        raise HTTPException(status_code=402, detail="BOQ is a paid feature. Please complete payment first.")
    if est.get("boq"):
        return est["boq"]
    inp = est.get("inputs", {})
    sels = est.get("selections", [])
    sel_lines = "\n".join(f"- {s.get('package')}: {s.get('brand','')}" for s in sels)
    prompt = f"""Generate a PRELIMINARY Bill of Quantities (BOQ) for a residential construction project in India.

Project: {est.get('project_name','')}
Built-up area: {inp.get('bua') or inp.get('area_per_floor')} sqft, Floors: {inp.get('floors')}, City: {inp.get('city')}.
Total estimated cost: ₹{round(est.get('totals',{}).get('total',0)):,}.
Selected work packages / brands:
{sel_lines}

Respond with ONLY a valid JSON object (no markdown, no code fences):
{{
  "sections": [
    {{"title": "<work package e.g. Foundation>", "items": [
       {{"description": "<item>", "unit": "<Cum|Sqft|Nos|Kg|Lump sum>", "qty": <number>, "rate": <number INR>, "amount": <number INR>}}
    ], "subtotal": <number>}}
  ],
  "grand_total": <number>,
  "assumptions": ["<assumption 1>", "<assumption 2>"]
}}
Cover 8-12 major sections (Foundation, Structure/RCC, Masonry, Flooring, Doors & Windows, Electrical, Plumbing, Painting, Finishing, etc.) with 2-4 realistic line items each. Use realistic India 2026 rates and quantities derived from the area. Make section subtotals and grand_total consistent with the line items and broadly aligned to the total estimated cost. Provide 3-5 clear assumptions."""
    try:
        chat = LlmChat(api_key=EMERGENT_LLM_KEY, session_id=f"boq_{uuid.uuid4().hex[:8]}",
                       system_message="You are a senior quantity surveyor at Nirmantra.ai producing preliminary BOQs for Indian homes. Be realistic and consistent.").with_model("anthropic", CLAUDE_MODEL)
        raw = (await chat.send_message(UserMessage(text=prompt))).strip()
        if raw.startswith("```"):
            raw = raw.split("```", 2)[1]
            if raw.startswith("json"): raw = raw[4:]
            raw = raw.strip().rstrip("`").strip()
        boq = json.loads(raw[raw.find("{"): raw.rfind("}") + 1])
    except Exception as e:
        logger.error(f"BOQ generate error: {e}")
        raise HTTPException(status_code=502, detail="AI could not generate the BOQ. Please try again.")
    boq["generated_at"] = datetime.now(timezone.utc).isoformat()
    await db.estimates.update_one({"id": body.estimate_id}, {"$set": {"boq": boq}})
    return boq

# ---------- Downloads (PDF / Excel) ----------
def _rupee(n):
    try: return "Rs " + format(int(round(n)), ",d")
    except Exception: return "Rs 0"

def build_estimate_pdf(est, kind="estimate"):
    from reportlab.lib.pagesizes import A4
    from reportlab.lib import colors
    from reportlab.lib.units import mm
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, topMargin=18*mm, bottomMargin=16*mm, leftMargin=16*mm, rightMargin=16*mm)
    styles = getSampleStyleSheet()
    teal = colors.HexColor("#0E9AA7"); dark = colors.HexColor("#0F172A")
    h1 = ParagraphStyle("h1", parent=styles["Title"], textColor=dark, fontSize=20)
    h2 = ParagraphStyle("h2", parent=styles["Heading2"], textColor=teal, fontSize=13)
    normal = styles["Normal"]; small = ParagraphStyle("small", parent=normal, fontSize=8, textColor=colors.grey)
    el = []
    el.append(Paragraph("Nirmantra.ai", ParagraphStyle("brand", parent=h1, textColor=teal)))
    inp = est.get("inputs", {}); tot = est.get("totals", {}); conf = est.get("confidence", {})
    el.append(Paragraph("Construction Cost Estimate" if kind == "estimate" else "Preliminary Bill of Quantities", h1))
    el.append(Paragraph(f"Project: <b>{est.get('project_name','')}</b> &nbsp;|&nbsp; City: {inp.get('city','-')} &nbsp;|&nbsp; Built-up: {round(inp.get('bua',0)):,} sqft &nbsp;|&nbsp; Floors: {inp.get('floors','-')}", normal))
    el.append(Paragraph(f"Generated by Nirmantra.ai NCIS Estimate Studio", small))
    el.append(Spacer(1, 8))

    if kind == "estimate":
        summ = [["Component", "Amount"],
                ["Base Construction", _rupee(tot.get("baseTotal"))],
                ["Upgrade Cost", _rupee(tot.get("upgradeTotal"))],
                ["Foundation Adjustment", _rupee(tot.get("foundationAdj"))],
                ["Plinth Adjustment", _rupee(tot.get("plinthAdj"))],
                ["Basement Cost", _rupee(tot.get("basementCost"))],
                ["Total Project Cost", _rupee(tot.get("total"))]]
        t = Table(summ, colWidths=[110*mm, 60*mm])
        t.setStyle(TableStyle([
            ("BACKGROUND", (0,0), (-1,0), teal), ("TEXTCOLOR", (0,0), (-1,0), colors.white),
            ("FONTNAME", (0,0), (-1,0), "Helvetica-Bold"),
            ("BACKGROUND", (0,-1), (-1,-1), dark), ("TEXTCOLOR", (0,-1), (-1,-1), colors.white),
            ("FONTNAME", (0,-1), (-1,-1), "Helvetica-Bold"),
            ("GRID", (0,0), (-1,-1), 0.5, colors.HexColor("#E2E8F0")),
            ("ALIGN", (1,0), (1,-1), "RIGHT"), ("FONTSIZE", (0,0), (-1,-1), 9), ("ROWBACKGROUNDS", (0,1), (-1,-2), [colors.white, colors.HexColor("#F8FAFC")])]))
        el.append(t); el.append(Spacer(1, 10))

        opt = est.get("options", {})
        el.append(Paragraph("Comparative Options", h2))
        ot = Table([["Smart Budget", "Recommended", "Premium"],
                    [_rupee(opt.get("smart")), _rupee(opt.get("recommended")), _rupee(opt.get("premium"))]], colWidths=[57*mm]*3)
        ot.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#F1F5F9")),("FONTNAME",(0,0),(-1,0),"Helvetica-Bold"),
            ("GRID",(0,0),(-1,-1),0.5,colors.HexColor("#E2E8F0")),("ALIGN",(0,0),(-1,-1),"CENTER"),("FONTSIZE",(0,0),(-1,-1),10),("TEXTCOLOR",(0,1),(-1,1),teal)]))
        el.append(ot); el.append(Spacer(1, 10))

        el.append(Paragraph("Work Package Breakdown", h2))
        rows = [["Work Package", "Brand / Finish", "Cost"]]
        for s in est.get("selections", []):
            rows.append([s.get("package",""), s.get("brand",""), _rupee(s.get("current"))])
        pt = Table(rows, colWidths=[70*mm, 60*mm, 40*mm])
        pt.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),teal),("TEXTCOLOR",(0,0),(-1,0),colors.white),("FONTNAME",(0,0),(-1,0),"Helvetica-Bold"),
            ("GRID",(0,0),(-1,-1),0.5,colors.HexColor("#E2E8F0")),("ALIGN",(2,0),(2,-1),"RIGHT"),("FONTSIZE",(0,0),(-1,-1),8.5),
            ("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white, colors.HexColor("#F8FAFC")])]))
        el.append(pt); el.append(Spacer(1, 10))

        el.append(Paragraph(f"Estimate Confidence: {conf.get('score','-')}% ({conf.get('band','-')})", h2))
        if conf.get("missing"):
            el.append(Paragraph("Upload these documents to improve accuracy: " + ", ".join(conf["missing"]), small))
        rec = est.get("recommendation")
        if rec and rec.get("why"):
            el.append(Spacer(1, 6)); el.append(Paragraph("AI Recommendation", h2))
            el.append(Paragraph(rec.get("why",""), normal))
            if rec.get("verdict"): el.append(Paragraph("<i>" + rec["verdict"] + "</i>", normal))
    else:
        boq = est.get("boq", {})
        for sec in boq.get("sections", []):
            el.append(Paragraph(sec.get("title",""), h2))
            rows = [["Description", "Unit", "Qty", "Rate", "Amount"]]
            for it in sec.get("items", []):
                rows.append([it.get("description",""), it.get("unit",""), str(it.get("qty","")), _rupee(it.get("rate")), _rupee(it.get("amount"))])
            rows.append(["", "", "", "Subtotal", _rupee(sec.get("subtotal"))])
            bt = Table(rows, colWidths=[78*mm, 18*mm, 18*mm, 28*mm, 30*mm])
            bt.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),teal),("TEXTCOLOR",(0,0),(-1,0),colors.white),("FONTNAME",(0,0),(-1,0),"Helvetica-Bold"),
                ("GRID",(0,0),(-1,-1),0.4,colors.HexColor("#E2E8F0")),("ALIGN",(2,1),(-1,-1),"RIGHT"),("FONTSIZE",(0,0),(-1,-1),8),
                ("FONTNAME",(3,-1),(-1,-1),"Helvetica-Bold"),("ROWBACKGROUNDS",(0,1),(-1,-2),[colors.white, colors.HexColor("#F8FAFC")])]))
            el.append(bt); el.append(Spacer(1, 8))
        el.append(Paragraph("Grand Total: " + _rupee(boq.get("grand_total")), h2))
        if boq.get("assumptions"):
            el.append(Spacer(1, 6)); el.append(Paragraph("Assumptions", h2))
            for a in boq["assumptions"]:
                el.append(Paragraph("• " + a, small))
    el.append(Spacer(1, 12))
    el.append(Paragraph("This is a preliminary estimate for planning purposes and may vary with actual site conditions, market rates and final drawings. © Nirmantra.ai", small))
    doc.build(el)
    return buf.getvalue()

def build_estimate_excel(est, kind="estimate"):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    wb = Workbook()
    teal = PatternFill("solid", fgColor="0E9AA7"); hdr = Font(bold=True, color="FFFFFF")
    inp = est.get("inputs", {}); tot = est.get("totals", {})
    if kind == "estimate":
        ws = wb.active; ws.title = "Summary"
        ws.append(["Nirmantra.ai — Construction Cost Estimate"]); ws["A1"].font = Font(bold=True, size=14, color="0E9AA7")
        ws.append([f"Project: {est.get('project_name','')}", f"City: {inp.get('city','')}", f"Built-up: {round(inp.get('bua',0))} sqft", f"Floors: {inp.get('floors','')}"])
        ws.append([])
        ws.append(["Component", "Amount (INR)"])
        for c in ws[ws.max_row]: c.fill = teal; c.font = hdr
        for k, v in [("Base Construction","baseTotal"),("Upgrade Cost","upgradeTotal"),("Foundation Adjustment","foundationAdj"),("Plinth Adjustment","plinthAdj"),("Basement Cost","basementCost"),("Total Project Cost","total")]:
            ws.append([k, round(tot.get(v,0))])
        ws.append([])
        opt = est.get("options", {})
        ws.append(["Comparative Options"]); ws[f"A{ws.max_row}"].font = Font(bold=True)
        ws.append(["Smart Budget", "Recommended", "Premium"])
        for c in ws[ws.max_row]: c.fill = teal; c.font = hdr
        ws.append([round(opt.get("smart",0)), round(opt.get("recommended",0)), round(opt.get("premium",0))])
        ws.column_dimensions["A"].width = 26; ws.column_dimensions["B"].width = 18

        ws2 = wb.create_sheet("Packages")
        ws2.append(["Work Package", "Brand / Finish", "Cost (INR)"])
        for c in ws2[1]: c.fill = teal; c.font = hdr
        for s in est.get("selections", []):
            ws2.append([s.get("package",""), s.get("brand",""), round(s.get("current",0))])
        for col, w in [("A",26),("B",26),("C",16)]: ws2.column_dimensions[col].width = w
    else:
        boq = est.get("boq", {})
        ws = wb.active; ws.title = "BOQ"
        ws.append(["Nirmantra.ai — Preliminary Bill of Quantities"]); ws["A1"].font = Font(bold=True, size=14, color="0E9AA7")
        ws.append([f"Project: {est.get('project_name','')}"]); ws.append([])
        ws.append(["Section", "Description", "Unit", "Qty", "Rate", "Amount"])
        for c in ws[ws.max_row]: c.fill = teal; c.font = hdr
        for sec in boq.get("sections", []):
            for it in sec.get("items", []):
                ws.append([sec.get("title",""), it.get("description",""), it.get("unit",""), it.get("qty",""), it.get("rate",""), it.get("amount","")])
            ws.append([sec.get("title",""), "SUBTOTAL", "", "", "", sec.get("subtotal","")])
        ws.append(["", "GRAND TOTAL", "", "", "", boq.get("grand_total","")])
        ws[f"A{ws.max_row}"].font = Font(bold=True)
        for col, w in [("A",22),("B",40),("C",10),("D",10),("E",14),("F",16)]: ws.column_dimensions[col].width = w
        if boq.get("assumptions"):
            wsa = wb.create_sheet("Assumptions")
            wsa.append(["Assumptions"]); wsa["A1"].font = Font(bold=True)
            for a in boq["assumptions"]: wsa.append([a])
            wsa.column_dimensions["A"].width = 90
    out = io.BytesIO(); wb.save(out); return out.getvalue()

@api_router.get("/estimate/{eid}/download")
async def estimate_download(eid: str, kind: str = Query("estimate"), fmt: str = Query("pdf"), user=Depends(get_current_user)):
    est = await db.estimates.find_one({"id": eid, "user_id": user["user_id"]}, {"_id": 0})
    if not est:
        raise HTTPException(status_code=404, detail="Estimate not found")
    if kind == "boq":
        if not est.get("boq_paid") or not est.get("boq"):
            raise HTTPException(status_code=402, detail="BOQ not available. Purchase and generate it first.")
    fname_base = (est.get("project_name") or "estimate").replace(" ", "_")
    if fmt == "excel":
        data = build_estimate_excel(est, kind)
        return Response(content=data, media_type=MIME_TYPES["xlsx"],
                        headers={"Content-Disposition": f"attachment; filename={fname_base}_{kind}.xlsx"})
    data = build_estimate_pdf(est, kind)
    return Response(content=data, media_type="application/pdf",
                    headers={"Content-Disposition": f"attachment; filename={fname_base}_{kind}.pdf"})

# ============================================================
#  CONSTRUCTION ADVISORY PLANS — DB-driven plans, purchases, admin CRUD, revenue
# ============================================================
ADVISORY_PLAN_SEED = [
    {"slug": "ai-starter", "name": "AI Starter Plan", "category": "starter", "amount": None,
     "price_label": "Free", "price_note": "Beta — unlimited during beta", "validity_label": "Unlimited (Beta)", "validity_days": None,
     "best_for": "Planning stage", "billing": "free", "buyable": False, "cta": "Start Free", "action": "start", "popular": False, "order": 1,
     "short_desc": "Free AI-powered construction intelligence to plan smarter.",
     "features": ["Unlimited Projects", "AI Construction Health Report", "NCIS AI Chat", "Document Storage", "Construction Checklist", "Project Scheduler", "Basic Estimate", "Construction Knowledge Library", "Email Support"]},
    {"slug": "expert-consultation", "name": "Expert Consultation", "category": "consultation", "amount": 199,
     "price_label": "Starting ₹199", "price_note": "30 min ₹199 · 60 min ₹499", "validity_label": "One session", "validity_days": None,
     "best_for": "A second opinion", "billing": "one_time", "buyable": True, "cta": "Book Consultation", "action": "consult", "popular": False, "order": 2,
     "short_desc": "One-on-one guidance from an independent construction expert.",
     "features": ["One Online Consultation", "Project Review", "Budget Review", "Material Guidance", "Meeting Summary"]},
    {"slug": "smart-construction", "name": "Smart Construction Plan", "category": "advisory", "amount": 4999,
     "price_label": "₹4,999", "price_note": "Starting price", "validity_label": "30 Days", "validity_days": 30,
     "best_for": "Customers preparing to construct", "billing": "one_time", "buyable": True, "cta": "Buy Now", "action": "buy", "popular": False, "order": 3,
     "short_desc": "AI estimate, cost tree, BOQ review and an expert consultation.",
     "features": ["AI Estimate Studio", "Professional Estimate", "Cost Tree", "BOQ Review", "Budget Optimization", "One Expert Consultation", "Construction Roadmap", "Email Support"]},
    {"slug": "project-advisory", "name": "Project Advisory Plan", "category": "advisory", "amount": 14999,
     "price_label": "₹14,999", "price_note": "Starting price", "validity_label": "90 Days", "validity_days": 90,
     "best_for": "Projects under construction", "billing": "one_time", "buyable": True, "cta": "Buy Now", "action": "buy", "popular": True, "order": 4,
     "short_desc": "A dedicated advisor, site visits and monthly reports for live builds.",
     "features": ["Dedicated Construction Advisor", "Unlimited AI Advisory", "4 Online Meetings", "2 Site Visits", "Monthly Report", "WhatsApp Support", "Budget Review", "Vendor Guidance", "Material Guidance"]},
    {"slug": "construction-success", "name": "Construction Success Plan", "category": "advisory", "amount": 69999,
     "price_label": "₹69,999", "price_note": "Starting price", "validity_label": "12 Months", "validity_days": 365,
     "best_for": "End-to-end peace of mind", "billing": "annual", "buyable": True, "cta": "Buy Now", "action": "buy", "popular": False, "order": 5,
     "short_desc": "Year-long governance with monthly site visits and executive reports.",
     "features": ["Dedicated Advisor", "Unlimited AI Support", "Unlimited Online Meetings", "2 Site Visits Every Month", "Monthly Executive Report", "Budget Monitoring", "Vendor Guidance", "Priority Support", "Project Reviews"]},
    {"slug": "owners-representative", "name": "Owner's Representative Plan", "category": "advisory", "amount": None,
     "price_label": "Custom", "price_note": "Tailored engagement", "validity_label": "As required", "validity_days": None,
     "best_for": "NRI · Commercial · Luxury Villas · Busy Professionals", "billing": "custom", "buyable": False, "cta": "Contact Sales", "action": "contact", "popular": False, "order": 6,
     "short_desc": "Full project governance for NRI, commercial and luxury builds.",
     "features": ["Senior Construction Advisor", "Complete Project Governance", "Executive Reporting", "Vendor Coordination", "Risk Review", "Construction Monitoring", "Unlimited Advisory", "Priority Support"]},
    {"slug": "dpm", "name": "Dedicated Project Manager (DPM)", "category": "addon_dpm", "amount": 12000,
     "price_label": "₹12,000 / month", "price_note": "Add-on only — attach to any paid plan", "validity_label": "Monthly", "validity_days": 30,
     "best_for": "Independent on-site project monitoring", "billing": "monthly", "buyable": True, "cta": "Add DPM", "action": "buy", "popular": False, "order": 7,
     "short_desc": "Independent monthly site monitoring, reports and risk review.",
     "features": ["6 Site Visits Per Month (max 2 hours each)", "Weekly Progress Report", "Photo Documentation", "Quality Checklist", "Material Verification", "Execution Observation", "Progress Monitoring", "Monthly Executive Report", "Owner Coordination", "Emergency Consultation", "Priority WhatsApp", "Priority Calling", "Response Time — Within 4 Hours"]},
]
ADDON_SEED = [
    ("Extra Site Visit", 2500), ("Structural Drawing Review", 3500), ("BOQ Verification", 4500),
    ("Material Inspection", 3000), ("Construction Quality Audit", 5000), ("Waterproofing Audit", 2500),
    ("Electrical Audit", 3500), ("Interior Design Review", 4000),
]

async def seed_advisory_plans():
    await db.counters.update_one({"_id": "crn"}, {"$setOnInsert": {"seq": 1100}}, upsert=True)
    if await db.advisory_plans.count_documents({}) == 0:
        for p in ADVISORY_PLAN_SEED:
            await db.advisory_plans.insert_one({**p, "id": str(uuid.uuid4()), "active": True,
                "created_at": datetime.now(timezone.utc).isoformat()})
        logger.info("Advisory plans seeded")
    if await db.advisory_addons.count_documents({}) == 0:
        for i, (name, price) in enumerate(ADDON_SEED):
            await db.advisory_addons.insert_one({"id": str(uuid.uuid4()), "name": name, "amount": price,
                "billing": "one_time", "active": True, "order": i, "created_at": datetime.now(timezone.utc).isoformat()})
        logger.info("Advisory add-ons seeded")

@api_router.get("/plans")
async def list_plans():
    plans = await db.advisory_plans.find({"active": True}, {"_id": 0}).sort("order", 1).to_list(100)
    addons = await db.advisory_addons.find({"active": True}, {"_id": 0}).sort("order", 1).to_list(100)
    return {"plans": plans, "addons": addons}

@api_router.get("/plans/preview")
async def plans_preview():
    slugs = ["ai-starter", "expert-consultation", "project-advisory"]
    out = []
    for s in slugs:
        p = await db.advisory_plans.find_one({"slug": s, "active": True}, {"_id": 0})
        if p:
            out.append({"name": "Construction Advisory" if s == "project-advisory" else p["name"],
                        "short_desc": p.get("short_desc", ""), "slug": p["slug"]})
    return out

class PlanCheckout(BaseModel):
    plan_id: str
    origin_url: str
    addons: Optional[List[str]] = []

def _gen_invoice_no():
    return "NIR-" + datetime.now(timezone.utc).strftime("%Y%m") + "-" + uuid.uuid4().hex[:6].upper()

@api_router.post("/plans/checkout")
async def plan_checkout(body: PlanCheckout, request: Request, user=Depends(get_current_user)):
    plan = await db.advisory_plans.find_one({"id": body.plan_id, "active": True}, {"_id": 0})
    if not plan:
        raise HTTPException(status_code=404, detail="Plan not found")
    if not plan.get("buyable") or not plan.get("amount"):
        raise HTTPException(status_code=400, detail="This plan is not available for direct purchase")
    amount = float(plan["amount"])
    addon_docs = []
    if body.addons:
        addon_docs = await db.advisory_addons.find({"id": {"$in": body.addons}, "active": True}, {"_id": 0}).to_list(50)
        amount += sum(a["amount"] for a in addon_docs)
    invoice_no = _gen_invoice_no()
    order_id = "ORD-" + uuid.uuid4().hex[:10].upper()
    host_url = str(request.base_url)
    stripe_checkout = StripeCheckout(api_key=STRIPE_API_KEY, webhook_url=f"{host_url}api/webhook/stripe")
    success_url = f"{body.origin_url}/payment/success?session_id={{CHECKOUT_SESSION_ID}}"
    cancel_url = f"{body.origin_url}/payment/cancel"
    req = CheckoutSessionRequest(amount=amount, currency="inr", success_url=success_url, cancel_url=cancel_url,
        metadata={"purpose": "plan", "plan_id": plan["id"], "user_id": user["user_id"], "invoice_no": invoice_no, "order_id": order_id})
    try:
        session = await stripe_checkout.create_checkout_session(req)
    except Exception as e:
        logger.error(f"Plan checkout error: {e}")
        raise HTTPException(status_code=502, detail="Payment session could not be created")
    await db.payment_transactions.insert_one({
        "session_id": session.session_id, "purpose": "plan", "plan_id": plan["id"], "plan_name": plan["name"],
        "user_id": user["user_id"], "amount": amount, "currency": "inr", "provider": "stripe",
        "invoice_no": invoice_no, "order_id": order_id, "addons": [a["name"] for a in addon_docs],
        "status": "initiated", "payment_status": "pending",
        "created_at": datetime.now(timezone.utc).isoformat(), "updated_at": datetime.now(timezone.utc).isoformat(),
    })
    return {"checkout_url": session.url, "session_id": session.session_id, "invoice_no": invoice_no, "order_id": order_id}

@api_router.get("/plans/my")
async def my_plans(user=Depends(get_current_user)):
    items = await db.user_plans.find({"user_id": user["user_id"]}, {"_id": 0}).sort("started_at", -1).to_list(100)
    now = datetime.now(timezone.utc)
    for it in items:
        it["expired"] = bool(it.get("expiry_at") and datetime.fromisoformat(it["expiry_at"]) < now)
    starter = {"id": "ai-starter-membership", "plan_name": "AI Starter Plan", "amount": 0,
               "status": "active", "is_membership": True, "crn": user.get("crn"),
               "started_at": user.get("created_at"), "expiry_at": None, "expired": False}
    return {"crn": user.get("crn"), "plans": [starter] + items}

@api_router.get("/plans/invoice/{txn_id}")
async def plan_invoice(txn_id: str, user=Depends(get_current_user)):
    txn = await db.payment_transactions.find_one({"session_id": txn_id, "user_id": user["user_id"]}, {"_id": 0})
    if not txn or txn.get("payment_status") != "paid":
        raise HTTPException(status_code=404, detail="Invoice not available")
    u = await db.users.find_one({"user_id": user["user_id"]}, {"_id": 0}) or {}
    data = build_invoice_pdf(txn, u)
    return Response(content=data, media_type="application/pdf",
                    headers={"Content-Disposition": f"attachment; filename={txn.get('invoice_no','invoice')}.pdf"})

def build_invoice_pdf(txn, u):
    from reportlab.lib.pagesizes import A4
    from reportlab.lib import colors
    from reportlab.lib.units import mm
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, topMargin=18*mm, bottomMargin=16*mm, leftMargin=16*mm, rightMargin=16*mm)
    styles = getSampleStyleSheet(); teal = colors.HexColor("#0E9AA7"); dark = colors.HexColor("#0F172A")
    small = ParagraphStyle("s", parent=styles["Normal"], fontSize=8, textColor=colors.grey)
    el = [Paragraph("Nirmantra.ai", ParagraphStyle("b", parent=styles["Title"], textColor=teal, fontSize=22)),
          Paragraph("Tax Invoice", styles["Heading2"]), Spacer(1, 4),
          Paragraph(f"Invoice No: <b>{txn.get('invoice_no','-')}</b> &nbsp;|&nbsp; Order ID: {txn.get('order_id','-')}", styles["Normal"]),
          Paragraph(f"Date: {txn.get('updated_at', txn.get('created_at',''))[:10]}", styles["Normal"]),
          Paragraph(f"Billed to: {u.get('name','')} ({u.get('email','')})", styles["Normal"]), Spacer(1, 10)]
    rows = [["Description", "Amount"], [txn.get("plan_name", "Advisory Plan"), _rupee(txn.get("amount"))]]
    for a in txn.get("addons", []) or []:
        rows.append([f"Add-on: {a}", ""])
    rows.append(["Total Paid", _rupee(txn.get("amount"))])
    t = Table(rows, colWidths=[120*mm, 50*mm])
    t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),teal),("TEXTCOLOR",(0,0),(-1,0),colors.white),("FONTNAME",(0,0),(-1,0),"Helvetica-Bold"),
        ("BACKGROUND",(0,-1),(-1,-1),dark),("TEXTCOLOR",(0,-1),(-1,-1),colors.white),("FONTNAME",(0,-1),(-1,-1),"Helvetica-Bold"),
        ("GRID",(0,0),(-1,-1),0.5,colors.HexColor("#E2E8F0")),("ALIGN",(1,0),(1,-1),"RIGHT"),("FONTSIZE",(0,0),(-1,-1),9)]))
    el += [t, Spacer(1, 14), Paragraph("Payment received via Stripe. This is a system-generated invoice. Nirmantra.ai charges zero project commission. © Nirmantra.ai", small)]
    doc.build(el)
    return buf.getvalue()

# ---------- Admin: Plan management + revenue ----------
class PlanBody(BaseModel):
    name: str; category: str = "advisory"; amount: Optional[float] = None
    price_label: str = ""; price_note: str = ""; validity_label: str = ""; validity_days: Optional[int] = None
    best_for: str = ""; billing: str = "one_time"; buyable: bool = True; cta: str = "Buy Now"
    action: str = "buy"; popular: bool = False; order: int = 99; short_desc: str = ""
    features: List[str] = []; active: bool = True

@api_router.get("/admin/plans")
async def admin_list_plans(user=Depends(require("admin"))):
    return await db.advisory_plans.find({}, {"_id": 0}).sort("order", 1).to_list(200)

@api_router.post("/admin/plans")
async def admin_create_plan(body: PlanBody, user=Depends(require("admin"))):
    doc = {**body.dict(), "id": str(uuid.uuid4()), "slug": body.name.lower().replace(" ", "-")[:40],
           "created_at": datetime.now(timezone.utc).isoformat()}
    await db.advisory_plans.insert_one(doc)
    return {k: v for k, v in doc.items() if k != "_id"}

@api_router.put("/admin/plans/{pid}")
async def admin_update_plan(pid: str, body: PlanBody, user=Depends(require("admin"))):
    await db.advisory_plans.update_one({"id": pid}, {"$set": body.dict()})
    return await db.advisory_plans.find_one({"id": pid}, {"_id": 0})

@api_router.delete("/admin/plans/{pid}")
async def admin_delete_plan(pid: str, user=Depends(require("admin"))):
    await db.advisory_plans.delete_one({"id": pid})
    return {"deleted": True}

@api_router.get("/admin/plans/revenue")
async def admin_plans_revenue(user=Depends(require("admin"))):
    txns = await db.payment_transactions.find({"purpose": "plan", "payment_status": "paid"}, {"_id": 0}).to_list(5000)
    total = sum(t.get("amount", 0) for t in txns)
    by_plan = {}
    for t in txns:
        by_plan[t.get("plan_name", "—")] = by_plan.get(t.get("plan_name", "—"), 0) + t.get("amount", 0)
    return {"total_revenue": total, "orders": len(txns), "by_plan": by_plan,
            "recent": sorted(txns, key=lambda x: x.get("updated_at", ""), reverse=True)[:20]}

@api_router.get("/admin/plans/transactions.csv")
async def admin_plans_txn_csv(user=Depends(require("admin"))):
    txns = await db.payment_transactions.find({"purpose": "plan"}, {"_id": 0}).sort("created_at", -1).to_list(5000)
    lines = ["Invoice,Order ID,Plan,Amount,Status,Date"]
    for t in txns:
        lines.append(f"{t.get('invoice_no','')},{t.get('order_id','')},{t.get('plan_name','')},{t.get('amount','')},{t.get('payment_status','')},{t.get('created_at','')[:10]}")
    return Response(content="\n".join(lines), media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=plan_transactions.csv"})

# ============================================================
#  NIRMANTRA VENDOR DISCOVERY AGENT (internal tool) — /api/vda/*
# ============================================================
GOOGLE_PLACES_API_KEY = os.environ.get("GOOGLE_PLACES_API_KEY")
VDA_CATEGORIES = ["Civil Contractor","Turnkey Contractor","Labour Contractor","Architect","Structural Engineer","Interior Designer","Modular Kitchen","Carpenter","Plumber","Electrician","Painter","Tile Contractor","Marble Contractor","Granite Contractor","Waterproofing Contractor","Aluminium Contractor","UPVC Window Contractor","Glass Contractor","Fabricator","HVAC Contractor","Electrical Contractor","Plumbing Contractor","False Ceiling Contractor","Landscape Contractor","Flooring Contractor"]
NA = "Not Available"

async def seed_vda():
    if await db.vda_categories.count_documents({}) == 0:
        for i, c in enumerate(VDA_CATEGORIES):
            await db.vda_categories.insert_one({"id": str(uuid.uuid4()), "name": c, "subcategories": [], "active": True, "order": i})

def _norm(s):
    return "".join(ch for ch in (s or "").lower() if ch.isalnum())

def _score(v):
    pts = 0; reasons = []
    if v.get("category"): pts += 20; reasons.append("Category matched (+20)")
    if v.get("city") or v.get("service_areas"): pts += 15; reasons.append("City/service area (+15)")
    if v.get("phone") not in (None, NA): pts += 15; reasons.append("Public phone (+15)")
    if v.get("website") not in (None, NA): pts += 10; reasons.append("Website (+10)")
    if v.get("email") not in (None, NA): pts += 10; reasons.append("Public email (+10)")
    if v.get("portfolio") not in (None, NA): pts += 10; reasons.append("Portfolio (+10)")
    if v.get("instagram") not in (None, NA): pts += 5; reasons.append("Instagram (+5)")
    if v.get("rating_count"): pts += 10; reasons.append("Public reviews (+10)")
    if v.get("years_experience") not in (None, NA): pts += 5; reasons.append("Experience info (+5)")
    band = "High Priority" if pts >= 80 else "Medium Priority" if pts >= 60 else "Low Priority"
    return pts, band, reasons

def _completeness(v):
    fields = ["business_name","phone","email","website","instagram","address","google_url","services","years_experience","portfolio"]
    filled = sum(1 for f in fields if v.get(f) not in (None, NA, "", []))
    return int(round(filled / len(fields) * 100))

async def _places_search(query, target):
    results = []; token = None
    async with httpx.AsyncClient(timeout=25) as client:
        for _ in range(min(3, (target // 20) + 1)):
            params = {"query": query, "key": GOOGLE_PLACES_API_KEY}
            if token: params["pagetoken"] = token
            r = await client.get("https://maps.googleapis.com/maps/api/place/textsearch/json", params=params)
            data = r.json()
            if data.get("status") not in ("OK", "ZERO_RESULTS"):
                raise HTTPException(status_code=502, detail=f"Google Places error: {data.get('status')} {data.get('error_message','')}")
            results.extend(data.get("results", []))
            token = data.get("next_page_token")
            if not token or len(results) >= target: break
            await asyncio.sleep(2)
        # enrich with details (phone/website)
        details = {}
        for p in results[:target]:
            pid = p.get("place_id")
            try:
                dr = await client.get("https://maps.googleapis.com/maps/api/place/details/json",
                    params={"place_id": pid, "key": GOOGLE_PLACES_API_KEY,
                            "fields": "formatted_phone_number,international_phone_number,website,url"})
                details[pid] = (dr.json().get("result") or {})
            except Exception:
                details[pid] = {}
    return results[:target], details

class VdaDiscover(BaseModel):
    city: str; state: str = ""; category: str; subcategory: str = ""; target: int = 50

@api_router.post("/vda/discover")
async def vda_discover(body: VdaDiscover, user=Depends(require("admin"))):
    if not GOOGLE_PLACES_API_KEY:
        raise HTTPException(status_code=400, detail="Google Places API key not configured")
    run_id = str(uuid.uuid4()); now = datetime.now(timezone.utc).isoformat()
    query = f"{body.category}{(' ' + body.subcategory) if body.subcategory else ''} in {body.city}, {body.state}".strip()
    log = [{"t": now, "msg": f"Search started: {query} (target {body.target})"}]
    places, details = await _places_search(query, body.target)
    log.append({"t": datetime.now(timezone.utc).isoformat(), "msg": f"Google Places returned {len(places)} results"})
    discovered = 0; created = 0; dupes = 0
    for p in places:
        discovered += 1
        gid = p.get("place_id"); name = p.get("name")
        det = details.get(gid, {})
        phone = det.get("formatted_phone_number") or det.get("international_phone_number") or NA
        website = det.get("website") or NA
        gurl = det.get("url") or NA
        addr = p.get("formatted_address") or NA
        rec = {"business_name": name or NA, "contact_person": NA, "category": body.category, "subcategory": body.subcategory or NA,
               "city": body.city, "state": body.state, "service_areas": body.city, "phone": phone, "email": NA,
               "website": website, "instagram": NA, "google_url": gurl, "address": addr, "years_experience": NA,
               "services": ", ".join(t.replace("_", " ") for t in (p.get("types") or [])[:5]) or NA, "portfolio": NA,
               "rating": p.get("rating"), "rating_count": p.get("user_ratings_total"),
               "source_url": gurl, "source_type": "Public Business Listing (Google)"}
        # dedup: google id, or normalized name+phone, or website
        existing = await db.vda_prospects.find_one({"$or": [
            {"google_place_id": gid},
            {"norm_name": _norm(name), "city": body.city},
            {"website_norm": _norm(website)} if website != NA else {"_never": 1},
        ]}, {"_id": 0, "id": 1, "sources": 1})
        if existing:
            dupes += 1
            await db.vda_prospects.update_one({"id": existing["id"]}, {
                "$addToSet": {"sources": {"url": gurl, "type": "Public Business Listing (Google)", "date": now}},
                "$set": {"last_verified": now}})
            log.append({"t": now, "msg": f"Duplicate merged: {name}"})
            continue
        pts, band, reasons = _score(rec)
        vid = "VDA" + uuid.uuid4().hex[:8].upper()
        doc = {**rec, "id": vid, "google_place_id": gid, "norm_name": _norm(name), "website_norm": _norm(website),
               "discovery_score": pts, "score_band": band, "score_reasons": reasons, "profile_completeness": _completeness(rec),
               "verification_status": "Discovered", "duplicate_status": "Unique", "outreach_status": NA,
               "last_contacted": NA, "contact_channel": NA, "opt_in": False, "opt_out": False, "notes": "",
               "sources": [{"url": gurl, "type": "Public Business Listing (Google)", "date": now}],
               "date_discovered": now, "last_verified": now, "run_id": run_id}
        await db.vda_prospects.insert_one(doc)
        created += 1
    log.append({"t": datetime.now(timezone.utc).isoformat(), "msg": f"Completed: discovered {discovered}, created {created}, duplicates {dupes}"})
    await db.vda_runs.insert_one({"id": run_id, "city": body.city, "state": body.state, "category": body.category,
        "target": body.target, "discovered": discovered, "unique": created, "duplicates": dupes,
        "created_at": now, "log": log})
    return {"run_id": run_id, "discovered": discovered, "unique": created, "duplicates": dupes}

@api_router.get("/vda/categories")
async def vda_cats(user=Depends(require("admin"))):
    return await db.vda_categories.find({}, {"_id": 0}).sort("order", 1).to_list(200)

@api_router.post("/vda/categories")
async def vda_add_cat(body: dict, user=Depends(require("admin"))):
    doc = {"id": str(uuid.uuid4()), "name": body.get("name"), "subcategories": body.get("subcategories", []), "active": True, "order": 999}
    await db.vda_categories.insert_one(doc); return {k: v for k, v in doc.items() if k != "_id"}

@api_router.put("/vda/categories/{cid}")
async def vda_edit_cat(cid: str, body: dict, user=Depends(require("admin"))):
    await db.vda_categories.update_one({"id": cid}, {"$set": {k: body[k] for k in ("name", "active", "subcategories") if k in body}})
    return {"ok": True}

@api_router.get("/vda/prospects")
async def vda_prospects(city: Optional[str] = None, category: Optional[str] = None, band: Optional[str] = None,
                        status: Optional[str] = None, has_phone: Optional[bool] = None, has_website: Optional[bool] = None,
                        user=Depends(require("admin"))):
    q = {}
    if city: q["city"] = city
    if category: q["category"] = category
    if band: q["score_band"] = band
    if status: q["verification_status"] = status
    if has_phone: q["phone"] = {"$ne": NA}
    if has_website: q["website"] = {"$ne": NA}
    return await db.vda_prospects.find(q, {"_id": 0}).sort("discovery_score", -1).to_list(2000)

@api_router.get("/vda/prospects/{vid}")
async def vda_prospect(vid: str, user=Depends(require("admin"))):
    v = await db.vda_prospects.find_one({"id": vid}, {"_id": 0})
    if not v: raise HTTPException(status_code=404, detail="Not found")
    return v

@api_router.put("/vda/prospects/{vid}/status")
async def vda_status(vid: str, body: dict, user=Depends(require("admin"))):
    upd = {k: body[k] for k in ("verification_status", "outreach_status", "notes", "duplicate_status") if k in body}
    await db.vda_prospects.update_one({"id": vid}, {"$set": upd}); return {"ok": True}

@api_router.get("/vda/dashboard")
async def vda_dashboard(user=Depends(require("admin"))):
    items = await db.vda_prospects.find({}, {"_id": 0}).to_list(5000)
    runs = await db.vda_runs.find({}, {"_id": 0}).sort("created_at", -1).to_list(50)
    tot = len(items)
    def cnt(f): return sum(1 for v in items if v.get(f) not in (None, NA))
    avg = int(round(sum(v.get("profile_completeness", 0) for v in items) / tot)) if tot else 0
    return {
        "unique": tot,
        "discovered": sum(r.get("discovered", 0) for r in runs),
        "duplicates": sum(r.get("duplicates", 0) for r in runs),
        "with_phone": cnt("phone"), "with_email": cnt("email"), "with_website": cnt("website"), "with_instagram": cnt("instagram"),
        "high": sum(1 for v in items if v.get("score_band") == "High Priority"),
        "medium": sum(1 for v in items if v.get("score_band") == "Medium Priority"),
        "low": sum(1 for v in items if v.get("score_band") == "Low Priority"),
        "avg_completeness": avg, "runs": runs[:10],
    }

@api_router.get("/vda/export.csv")
async def vda_export(status: Optional[str] = None, user=Depends(require("admin"))):
    q = {"verification_status": status} if status else {}
    items = await db.vda_prospects.find(q, {"_id": 0}).to_list(5000)
    cols = ["business_name","category","city","phone","email","website","instagram","google_url","discovery_score","profile_completeness","source_url","date_discovered","verification_status","outreach_status"]
    lines = [",".join(cols)]
    for v in items:
        lines.append(",".join('"' + str(v.get(c, "")).replace('"', "'") + '"' for c in cols))
    return Response(content="\n".join(lines), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=vendor_prospects.csv"})

@api_router.get("/vda/activity")
async def vda_activity(user=Depends(require("admin"))):
    runs = await db.vda_runs.find({}, {"_id": 0}).sort("created_at", -1).to_list(30)
    return runs

@api_router.get("/vda/export.xlsx")
async def vda_export_xlsx(status: Optional[str] = None, user=Depends(require("admin"))):
    q = {"verification_status": status} if status else {}
    items = await db.vda_prospects.find(q, {"_id": 0}).sort("discovery_score", -1).to_list(5000)
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = Workbook(); ws = wb.active; ws.title = "Vendor Prospects"
    teal = PatternFill("solid", fgColor="0E9AA7"); hdr = Font(bold=True, color="FFFFFF")
    cols = [("Business", "business_name"), ("Category", "category"), ("Subcategory", "subcategory"),
            ("City", "city"), ("State", "state"), ("Phone", "phone"), ("Email", "email"),
            ("Website", "website"), ("Instagram", "instagram"), ("Address", "address"),
            ("Google Listing", "google_url"), ("Rating", "rating"), ("Reviews", "rating_count"),
            ("Discovery Score", "discovery_score"), ("Priority", "score_band"), ("Profile %", "profile_completeness"),
            ("Status", "verification_status"), ("Source", "source_type"), ("Discovered On", "date_discovered")]
    ws.append([c[0] for c in cols])
    for c in ws[1]: c.fill = teal; c.font = hdr
    for v in items:
        ws.append([v.get(c[1], "") for c in cols])
    widths = [30, 20, 16, 14, 14, 16, 24, 30, 24, 40, 36, 8, 8, 14, 16, 10, 14, 28, 22]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    buf = io.BytesIO(); wb.save(buf); buf.seek(0)
    fname = f"vendor_prospects{('_' + status.lower()) if status else ''}.xlsx"
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={fname}"})

def _digits(s):
    return "".join(ch for ch in (s or "") if ch.isdigit())

@api_router.post("/vda/prospects/{vid}/onboard")
async def vda_onboard(vid: str, user=Depends(require("admin"))):
    p = await db.vda_prospects.find_one({"id": vid}, {"_id": 0})
    if not p:
        raise HTTPException(status_code=404, detail="Prospect not found")
    if p.get("onboarded_vendor_id"):
        ex = await db.partner_users.find_one({"id": p["onboarded_vendor_id"]}, {"_id": 0, "password_hash": 0})
        if ex:
            return {"already": True, "vendor_id": ex["id"], "vendor_name": ex.get("name")}
    mobile = _digits(p.get("phone")) if p.get("phone") not in (None, NA) else ""
    now = datetime.now(timezone.utc).isoformat()
    if mobile:
        ex = await db.partner_users.find_one({"role": "vendor", "mobile": mobile}, {"_id": 0, "password_hash": 0})
        if ex:
            await db.vda_prospects.update_one({"id": vid}, {"$set": {"onboarded_vendor_id": ex["id"], "verification_status": "Onboarded", "outreach_status": "Onboarded to Partner CRM"}})
            return {"already": True, "vendor_id": ex["id"], "vendor_name": ex.get("name")}
    def val(k):
        v = p.get(k)
        return v if v not in (None, NA, "") else ""
    website = val("website"); insta = val("instagram"); gurl = val("google_url")
    name = val("contact_person") or val("business_name") or "Vendor"
    social = {k: v for k, v in {"website": website, "instagram": insta, "google_business": gurl}.items() if v}
    uid = str(uuid.uuid4())
    doc = {
        "id": uid, "role": "vendor", "source": "VDA", "vda_prospect_id": vid,
        "mobile": mobile, "name": name, "email": val("email"),
        "status": "pending", "verified_mobile": bool(mobile),
        "categories": [p.get("category")] if p.get("category") else [],
        "stats": {},
        "profile": {
            "company_name": val("business_name"), "about": "",
            "business_address": val("address"), "map_location": gurl,
            "service_cities": val("city"), "service_areas": val("service_areas"),
            "social": social, "media": [], "reviews": [], "documents": {},
        },
        "created_at": now,
    }
    await db.partner_users.insert_one(doc)
    await db.vda_prospects.update_one({"id": vid}, {"$set": {"onboarded_vendor_id": uid, "verification_status": "Onboarded", "outreach_status": "Onboarded to Partner CRM"}})
    return {"already": False, "vendor_id": uid, "vendor_name": name}

# ============================================================
#  NCIS™ KNOWLEDGE CENTER — standalone, data-driven knowledge system
#  Reusable framework for all specialist domains (MIA/DIA/QIA/VDA/BYLAW/COST).
# ============================================================
KB_INDEX = []          # in-memory TF-IDF index of PUBLISHED knowledge records
KB_DF = Counter()
KC_DOMAINS = ["GENERAL", "MIA", "DIA", "QIA", "VDA", "BYLAW", "COST"]
MATERIAL_KEYWORDS = {"cement", "steel", "tmt", "rebar", "brick", "bricks", "sand", "aggregate",
    "concrete", "rcc", "tile", "tiles", "flooring", "paint", "wood", "plywood", "marble", "granite",
    "vitrified", "price", "rate", "material", "opc", "ppc", "wire", "pipe", "sanitary", "cost of", "per bag", "per sqft"}
NCR_CITIES = ["greater noida", "new delhi", "noida", "gurugram", "gurgaon", "delhi", "ghaziabad", "faridabad"]

def _kb_search_text(rec):
    d = rec.get("data") or {}
    parts = [rec.get("title", ""), rec.get("question", ""), rec.get("answer", ""),
             rec.get("category", ""), rec.get("subcategory", ""), rec.get("city", ""),
             rec.get("location", ""), rec.get("project_type", ""), " ".join(rec.get("tags") or [])]
    for key in ("material_category", "material", "brand", "specification", "grade", "unit", "application",
                "recommended_use", "quality_level", "work_category", "item", "authority", "regulation", "topic"):
        if d.get(key):
            parts.append(str(d[key]))
    return " ".join(p for p in parts if p)

async def reload_kb():
    global KB_INDEX, KB_DF
    rows = await db.knowledge.find({"status": "published"}, {"_id": 0}).to_list(5000)
    idx, df = [], Counter()
    for r in rows:
        tf = Counter(_tokenize(_kb_search_text(r)))
        if not tf:
            continue
        idx.append({"id": r["id"], "domain": r.get("domain", "GENERAL"),
                    "city": (r.get("city") or "").lower(), "rec": r, "tf": tf})
        for term in tf:
            df[term] += 1
    KB_INDEX, KB_DF = idx, df
    logger.info(f"KB reloaded: {len(KB_INDEX)} published knowledge records")

def kb_search_db(query, k=5, domain=None, city=None):
    qc = Counter(_tokenize(query))
    if not qc or not KB_INDEX:
        return []
    N = len(KB_INDEX)
    out = []
    for s in KB_INDEX:
        if domain and s["domain"] != domain:
            continue
        score = 0.0
        for term, c in qc.items():
            if term in s["tf"]:
                score += c * s["tf"][term] * math.log(1 + N / (1 + KB_DF[term]))
        if city and s["city"] and city in s["city"]:
            score *= 1.6
        if score > 0:
            norm = math.sqrt(sum(v * v for v in s["tf"].values())) or 1.0
            out.append((score / norm, s["rec"]))
    out.sort(key=lambda x: x[0], reverse=True)
    return out[:k]

def kc_detect_city(query):
    q = query.lower()
    for c in NCR_CITIES:
        if c in q:
            return c
    return None

# Config-driven multi-agent routing (keywords live in the DB agent registry, not hard-coded logic).
AGENT_ROUTES = []  # [{code, domain, keywords[], priority, active}]

DOMAIN_KEYWORDS = {
    "MIA": sorted(MATERIAL_KEYWORDS),
    "DIA": ["design", "room", "bedroom", "living", "dining", "kitchen", "bathroom", "toilet", "layout",
            "plan", "planning", "ventilation", "lighting", "natural light", "orientation", "staircase",
            "stairs", "size", "dimension", "dimensions", "space", "vastu", "balcony", "parking", "storage",
            "pooja", "study", "utility", "circulation", "privacy", "clearance", "proportion"],
    "QIA": ["quantity", "boq", "how much", "how many", "bags", "wastage", "measurement", "estimate quantity",
            "cement bags", "steel quantity", "tiles needed", "flooring area", "quantities", "volume", "formula",
            "cft", "brass", "cubic", "sqft required", "required for"],
    "BYLAW": ["bylaw", "byelaw", "by-law", "far", "fsi", "setback", "setbacks", "permissible", "allowed",
              "height limit", "g+", "floors allowed", "sanction", "regulation", "coverage", "ground coverage",
              "gnida", "gda", "dda", "yeida", "authority", "approval", "norms", "build g+"],
}

async def load_agent_routes():
    global AGENT_ROUTES
    rows = await db.agents.find({"active": True}, {"_id": 0}).sort("priority", 1).to_list(50)
    AGENT_ROUTES = [{"code": r["code"], "domain": r.get("domain", r["code"]),
                     "keywords": r.get("keywords", []), "priority": r.get("priority", 99)}
                    for r in rows if r.get("keywords")]
    logger.info(f"Agent routes loaded: {[r['code'] for r in AGENT_ROUTES]}")

def route_domains(query):
    """Return specialist domains whose configured keywords match the query, best-match first (multi-agent)."""
    q = query.lower()
    scored = []
    for route in AGENT_ROUTES:
        matches = sum(1 for kw in route["keywords"] if kw in q)
        if matches:
            scored.append((matches, -route["priority"], route["domain"]))
    scored.sort(reverse=True)
    seen, out = set(), []
    for _, _, dom in scored:
        if dom not in seen:
            seen.add(dom)
            out.append(dom)
    return out

def _kb_line(r):
    d = r.get("data") or {}
    if r.get("type") == "material" or r.get("domain") == "MIA":
        if d.get("price"):
            pr = f"Price: Rs {d.get('price')} per {d.get('unit', 'unit')}"
        elif d.get("price_min"):
            pr = f"Price range: Rs {d.get('price_min')}–{d.get('price_max')} per {d.get('unit', 'unit')}"
        else:
            pr = ""
        return f"{d.get('material', '')} {d.get('brand', '')} {d.get('grade', '')} in {r.get('city', '')} — {pr}. {r.get('answer', '')}".strip()
    return (r.get("question", "") + " " + r.get("answer", "")).strip() or r.get("title", "")

def build_verified_context(query):
    """Multi-agent retrieval. Returns (context_str, hits_meta, used_domains, gap_domains)."""
    domains = route_domains(query)
    city = kc_detect_city(query)
    blocks, meta, used, gaps = [], [], [], []
    for dom in domains[:3]:
        hits = kb_search_db(query, k=3, domain=dom, city=city)
        if city and dom == "MIA":
            hits = [(s, r) for (s, r) in hits
                    if r.get("type") != "material" or not r.get("city") or city in (r.get("city") or "").lower()]
        if not hits:
            gaps.append(dom)
            continue
        used.append(dom)
        seg = f"\n\n[AGENT: {dom} — authoritative for this domain]"
        for _, r in hits:
            src = r.get("source") or "Nirmantra verified data"
            date = r.get("effective_date") or (r.get("updated_at") or "")[:10]
            seg += (f"\n• {_kb_line(r)[:1000]}\n  (source: {src}, as of {date}, confidence: {r.get('confidence', 'medium')})")
            meta.append({"id": r["id"], "agent": dom, "domain": dom, "source": src, "date": date, "confidence": r.get("confidence")})
        blocks.append(seg)
    if not blocks:  # general fallback
        for _, r in kb_search_db(query, k=4, city=city):
            src = r.get("source") or "Nirmantra knowledge"
            date = r.get("effective_date") or (r.get("updated_at") or "")[:10]
            blocks.append(f"\n\n[AGENT: {r.get('domain', 'GENERAL')}]\n• {_kb_line(r)[:1000]}\n  (source: {src}, as of {date})")
            meta.append({"id": r["id"], "agent": r.get("domain", "GENERAL"), "domain": r.get("domain"), "source": src, "date": date})
    return "".join(blocks), meta, used, gaps

KC_GOVERNANCE = ("\n\nPRICING & REGULATION GOVERNANCE (STRICT): Never invent, guess or estimate a current market "
    "material price, construction rate or building bylaw value. If a Nirmantra VERIFIED KNOWLEDGE record is provided "
    "below, use those exact figures and naturally mention they are as of the given date/source. If no verified record "
    "is provided for a current price/rate/bylaw question, clearly say you do not have verified current data for that "
    "specific figure and suggest how the owner can confirm it — do NOT state a number as if it were current. For "
    "estimated quantities (QIA) clearly label them as ESTIMATES needing professional verification. Never present AI "
    "output as legal approval or sanctioned building permission. General construction, design and quantity principles "
    "may still be answered from expertise, preferring the verified agent knowledge below when present.")

def verified_knowledge_block(query):
    ctx, meta, used, gaps = build_verified_context(query)
    block = ""
    if ctx:
        block = ("\n\n--- NCIS VERIFIED KNOWLEDGE (authoritative, published by Nirmantra specialist agents — use each "
                 "agent's knowledge as the PRIMARY source for its domain; for multi-domain questions combine them; "
                 "cite source/date naturally) ---" + ctx + "\n--- end verified knowledge ---")
    return block + KC_GOVERNANCE, meta, used, gaps

async def kc_log_retrieval(question, used_domains, meta, model, response, project_id=None, user_id=None, gap_domains=None):
    try:
        await db.retrieval_logs.insert_one({
            "id": str(uuid.uuid4()), "question": question[:500],
            "agent_selected": ",".join(used_domains) if used_domains else None,
            "knowledge_ids": [m["id"] for m in (meta or [])], "sources": [m.get("source") for m in (meta or [])],
            "model": model, "response": (response or "")[:1500], "project_id": project_id, "user_id": user_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
        })
        for dom in (gap_domains or []):
            await db.knowledge_gaps.insert_one({
                "id": str(uuid.uuid4()), "question": question[:500], "detected_domain": dom, "agent": dom,
                "missing": f"No published {dom} record matched this query",
                "response": (response or "")[:800], "status": "open",
                "created_at": datetime.now(timezone.utc).isoformat(),
            })
    except Exception as e:
        logger.error(f"kc_log_retrieval failed: {e}")

# ---- Agent Registry ----
DEFAULT_AGENTS = [
    {"code": "NCIS", "name": "NCIS Orchestrator", "domain": "ALL", "description": "Overall orchestration and reasoning layer.", "priority": 0, "active": True},
    {"code": "MIA", "name": "Material Intelligence", "domain": "MIA", "description": "Materials, specifications and current material prices.", "priority": 1, "active": True, "keywords": DOMAIN_KEYWORDS["MIA"]},
    {"code": "DIA", "name": "Design Intelligence", "domain": "DIA", "description": "Space planning, room sizes and residential design.", "priority": 2, "active": True, "keywords": DOMAIN_KEYWORDS["DIA"]},
    {"code": "QIA", "name": "Quantity Intelligence", "domain": "QIA", "description": "BOQ, quantity formulas and measurement.", "priority": 3, "active": True, "keywords": DOMAIN_KEYWORDS["QIA"]},
    {"code": "VDA", "name": "Vendor Discovery", "domain": "VDA", "description": "Verified vendor intelligence.", "priority": 4, "active": True},
    {"code": "BYLAW", "name": "NCR Bylaw Intelligence", "domain": "BYLAW", "description": "NCR building regulations, FAR/FSI, setbacks, coverage.", "priority": 5, "active": True, "keywords": DOMAIN_KEYWORDS["BYLAW"]},
    {"code": "COST", "name": "Cost & Rate Intelligence", "domain": "COST", "description": "Construction costs and rates.", "priority": 6, "active": False},
]

async def seed_agents():
    for a in DEFAULT_AGENTS:
        await db.agents.update_one({"code": a["code"]},
            {"$set": dict(a), "$setOnInsert": {"id": str(uuid.uuid4())}}, upsert=True)

# ---- Models ----
class KnowledgeBody(BaseModel):
    domain: str = "GENERAL"
    type: str = "knowledge_card"
    title: Optional[str] = ""
    question: Optional[str] = ""
    answer: Optional[str] = ""
    category: Optional[str] = ""
    subcategory: Optional[str] = ""
    city: Optional[str] = ""
    location: Optional[str] = ""
    project_type: Optional[str] = ""
    tags: List[str] = []
    source: Optional[str] = ""
    source_url: Optional[str] = ""
    confidence: str = "medium"
    status: str = "draft"
    effective_date: Optional[str] = ""
    review_date: Optional[str] = ""
    data: dict = {}

def _kc_public(r):
    return {k: v for k, v in r.items() if k != "_id"}

# ---- Overview ----
@api_router.get("/kc/overview")
async def kc_overview(user=Depends(require("admin"))):
    total = await db.knowledge.count_documents({})
    async def c(q): return await db.knowledge.count_documents(q)
    by_status = {s: await c({"status": s}) for s in ["draft", "review", "published", "archived"]}
    by_domain = {d: await c({"domain": d}) for d in KC_DOMAINS}
    recent = await db.knowledge.find({}, {"_id": 0}).sort("updated_at", -1).to_list(6)
    return {
        "total": total, "by_status": by_status, "by_domain": by_domain,
        "materials": await c({"domain": "MIA"}),
        "documents": await c({"type": "document"}),
        "vendor_pending": await c({"type": "vendor_price", "status": "review"}),
        "gaps": await db.knowledge_gaps.count_documents({"status": "open"}),
        "recent_updates": recent,
        "agents_active": await db.agents.count_documents({"active": True}),
    }

# ---- Knowledge CRUD ----
@api_router.get("/kc/knowledge")
async def kc_list(domain: Optional[str] = None, status: Optional[str] = None, type: Optional[str] = None,
                  city: Optional[str] = None, q: Optional[str] = None, user=Depends(require("admin"))):
    query = {}
    if domain: query["domain"] = domain
    if status: query["status"] = status
    if type: query["type"] = type
    if city: query["city"] = {"$regex": city, "$options": "i"}
    if q:
        rx = {"$regex": q, "$options": "i"}
        query["$or"] = [{"title": rx}, {"question": rx}, {"answer": rx}, {"category": rx},
                        {"tags": rx}, {"data.material": rx}, {"data.brand": rx}]
    rows = await db.knowledge.find(query, {"_id": 0}).sort("updated_at", -1).to_list(500)
    return rows

@api_router.get("/kc/knowledge/{kid}")
async def kc_get(kid: str, user=Depends(require("admin"))):
    r = await db.knowledge.find_one({"id": kid}, {"_id": 0})
    if not r:
        raise HTTPException(status_code=404, detail="Not found")
    return r

@api_router.post("/kc/knowledge")
async def kc_create(body: KnowledgeBody, user=Depends(require("admin"))):
    now = datetime.now(timezone.utc).isoformat()
    doc = {"id": str(uuid.uuid4()), **body.model_dump(), "version": 1,
           "created_by": user.get("email"), "updated_by": user.get("email"),
           "created_at": now, "updated_at": now}
    await db.knowledge.insert_one(doc)
    if doc["status"] == "published":
        await reload_kb()
    return _kc_public(doc)

@api_router.put("/kc/knowledge/{kid}")
async def kc_update(kid: str, body: KnowledgeBody, user=Depends(require("admin"))):
    existing = await db.knowledge.find_one({"id": kid})
    if not existing:
        raise HTTPException(status_code=404, detail="Not found")
    upd = {**body.model_dump(), "updated_by": user.get("email"),
           "updated_at": datetime.now(timezone.utc).isoformat(), "version": existing.get("version", 1) + 1}
    await db.knowledge.update_one({"id": kid}, {"$set": upd})
    await reload_kb()
    return {"ok": True, "version": upd["version"]}

@api_router.post("/kc/knowledge/{kid}/status")
async def kc_set_status(kid: str, body: dict, user=Depends(require("admin"))):
    status = body.get("status")
    if status not in ["draft", "review", "published", "archived"]:
        raise HTTPException(status_code=400, detail="Invalid status")
    res = await db.knowledge.update_one({"id": kid}, {"$set": {"status": status,
        "updated_by": user.get("email"), "updated_at": datetime.now(timezone.utc).isoformat()}})
    if res.matched_count == 0:
        raise HTTPException(status_code=404, detail="Not found")
    await reload_kb()
    return {"ok": True, "status": status}

@api_router.delete("/kc/knowledge/{kid}")
async def kc_delete(kid: str, user=Depends(require("admin"))):
    await db.knowledge.delete_one({"id": kid})
    await reload_kb()
    return {"ok": True}

# ---- Excel / CSV import for material prices ----
@api_router.post("/kc/import/parse")
async def kc_import_parse(file: UploadFile = File(...), user=Depends(require("admin"))):
    import pandas as pd, io
    raw = await file.read()
    name = (file.filename or "").lower()
    try:
        if name.endswith(".csv"):
            df = pd.read_csv(io.BytesIO(raw))
        else:
            df = pd.read_excel(io.BytesIO(raw))
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Could not read file: {e}")
    df = df.fillna("")
    cols = [str(c) for c in df.columns]
    rows = df.head(200).astype(str).to_dict(orient="records")
    return {"columns": cols, "rows": rows, "total": int(len(df))}

class MaterialImportBody(BaseModel):
    rows: List[dict]
    status: str = "draft"
    default_city: Optional[str] = ""
    source: Optional[str] = "Excel/CSV import"

@api_router.post("/kc/import/materials")
async def kc_import_materials(body: MaterialImportBody, user=Depends(require("admin"))):
    now = datetime.now(timezone.utc).isoformat()
    docs = []
    for r in body.rows:
        g = lambda *keys: next((str(r[k]).strip() for k in keys if k in r and str(r[k]).strip()), "")
        material = g("material", "Material", "item", "Item")
        if not material:
            continue
        city = g("city", "City") or body.default_city
        price_raw = g("price", "Price", "rate", "Rate")
        try:
            price = float(re.sub(r"[^0-9.]", "", price_raw)) if price_raw else None
        except Exception:
            price = None
        data = {
            "material_category": g("category", "Category", "material_category"),
            "material": material, "brand": g("brand", "Brand"),
            "grade": g("grade", "Grade"), "specification": g("specification", "Specification", "spec"),
            "unit": g("unit", "Unit") or "unit", "price": price,
            "supplier": g("supplier", "Supplier", "vendor", "Vendor"),
            "quality_level": g("quality", "Quality", "quality_level"),
        }
        docs.append({
            "id": str(uuid.uuid4()), "domain": "MIA", "type": "material",
            "title": f"{material} {data['brand']} {data['grade']}".strip(), "question": "", "answer": "",
            "category": data["material_category"], "subcategory": "", "city": city, "location": "",
            "project_type": "", "tags": [material.lower()], "source": body.source, "source_url": "",
            "confidence": "medium", "status": body.status if body.status in ["draft", "review", "published"] else "draft",
            "effective_date": now[:10], "review_date": "", "data": data,
            "version": 1, "created_by": user.get("email"), "updated_by": user.get("email"),
            "created_at": now, "updated_at": now,
        })
    if docs:
        await db.knowledge.insert_many(docs)
        if body.status == "published":
            await reload_kb()
    return {"imported": len(docs)}

# ---- Vendor-submitted material price (vendor auth) ----
class VendorPriceBody(BaseModel):
    material: str
    brand: Optional[str] = ""
    grade: Optional[str] = ""
    unit: str = "unit"
    price: float
    city: str
    notes: Optional[str] = ""

@api_router.post("/partner/vendor/material-price")
async def vendor_submit_price(body: VendorPriceBody, user=Depends(require("vendor"))):
    now = datetime.now(timezone.utc).isoformat()
    doc = {
        "id": str(uuid.uuid4()), "domain": "MIA", "type": "vendor_price",
        "title": f"{body.material} {body.brand} {body.grade}".strip(), "question": "", "answer": body.notes or "",
        "category": "", "city": body.city, "project_type": "", "tags": [body.material.lower()],
        "source": f"Vendor submitted: {user.get('business_name') or user.get('email') or user.get('user_id')}",
        "confidence": "low", "status": "review", "effective_date": now[:10],
        "data": {"material": body.material, "brand": body.brand, "grade": body.grade,
                 "unit": body.unit, "price": body.price, "supplier": user.get("business_name")},
        "version": 1, "created_by": user.get("user_id"), "updated_by": user.get("user_id"),
        "created_at": now, "updated_at": now,
    }
    await db.knowledge.insert_one(doc)
    return {"ok": True, "status": "review"}

# ---- Knowledge Gaps, Agents, Logs ----
@api_router.get("/kc/gaps")
async def kc_gaps(status: Optional[str] = None, user=Depends(require("admin"))):
    q = {"status": status} if status else {}
    return await db.knowledge_gaps.find(q, {"_id": 0}).sort("created_at", -1).to_list(300)

@api_router.post("/kc/gaps/{gid}/status")
async def kc_gap_status(gid: str, body: dict, user=Depends(require("admin"))):
    await db.knowledge_gaps.update_one({"id": gid}, {"$set": {"status": body.get("status", "resolved")}})
    return {"ok": True}

@api_router.get("/kc/agents")
async def kc_agents(user=Depends(require("admin"))):
    return await db.agents.find({}, {"_id": 0}).sort("priority", 1).to_list(50)

@api_router.get("/kc/logs")
async def kc_logs(user=Depends(require("admin"))):
    return await db.retrieval_logs.find({}, {"_id": 0}).sort("created_at", -1).to_list(100)

# ---- Document / PDF ingestion (extract → assign domain → review → publish) ----
@api_router.post("/kc/documents")
async def kc_upload_document(file: UploadFile = File(...), domain: str = Form("GENERAL"),
                             title: str = Form(""), source: str = Form(""), status: str = Form("draft"),
                             user=Depends(require("admin"))):
    data = await file.read()
    ext = (file.filename or "").split(".")[-1].lower()
    extracted = extract_text(data, ext, file.filename or "document")
    now = datetime.now(timezone.utc).isoformat()
    st = status if status in ["draft", "review", "published"] else "draft"
    doc = {
        "id": str(uuid.uuid4()), "domain": domain if domain in KC_DOMAINS else "GENERAL", "type": "document",
        "title": title or (file.filename or "Document"), "question": "", "answer": (extracted or "")[:12000],
        "category": "", "city": "", "project_type": "", "tags": [], "source": source or (file.filename or "Uploaded document"),
        "source_url": "", "confidence": "medium", "status": st, "effective_date": now[:10],
        "data": {"filename": file.filename, "extracted_chars": len(extracted or "")},
        "version": 1, "created_by": user.get("email"), "updated_by": user.get("email"),
        "created_at": now, "updated_at": now,
    }
    await db.knowledge.insert_one(doc)
    if st == "published":
        await reload_kb()
    return {"ok": True, "id": doc["id"], "status": st, "extracted_chars": len(extracted or ""),
            "preview": (extracted or "")[:500]}

app.include_router(api_router)

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=os.environ.get('CORS_ORIGINS', '*').split(','),
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.on_event("startup")
async def startup():
    try:
        init_storage()
        logger.info("Storage initialized")
    except Exception as e:
        logger.error(f"Storage init failed: {e}")
    try:
        await seed_partner_system()
        await seed_dummy_vendors()
        await migrate_vendors_public()
        await seed_estimate_config()
        await seed_advisory_plans()
        await seed_vda()
        await seed_testimonials()
        await seed_agents()
        await load_agent_routes()
        await reload_kb()
    except Exception as e:
        logger.error(f"Partner seed failed: {e}")

@app.on_event("shutdown")
async def shutdown_db_client():
    client.close()
