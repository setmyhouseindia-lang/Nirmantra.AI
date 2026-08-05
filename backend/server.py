from fastapi import FastAPI, APIRouter, HTTPException, Depends, UploadFile, File, Form, Header, Query, Request, Response
from fastapi.responses import StreamingResponse
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
import os
import io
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
    floors: int = 1
    budget: float
    construction_type: str = "residential"
    notes: Optional[str] = ""

class ConsultationCreate(BaseModel):
    project_id: str
    mode: str  # online | site
    preferred_date: str
    phone: str
    message: Optional[str] = ""

class ChatRequest(BaseModel):
    project_id: str
    message: str

class ContactCreate(BaseModel):
    name: str
    email: str
    phone: Optional[str] = ""
    message: str

# ----------------------- Auth -----------------------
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
    return {"user_id": user["user_id"], "email": user["email"], "name": user.get("name"), "picture": user.get("picture")}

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
    doc = {
        "id": pid, "user_id": user["user_id"], **body.model_dump(),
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
- Floors: {p['floors']}
- Construction type: {p['construction_type']}
- Owner's budget: Rs {p['budget']:,.0f}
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
    context = f"Project: {p['name']} in {p['city']}, {p['plot_area']} {p['plot_unit']}, {p['floors']} floor(s), budget Rs {p['budget']:,.0f}."
    if report:
        context += f" Health score: {report.get('overall_score')}. Estimated cost: Rs {report.get('estimated_cost', {}).get('total_inr', 0):,.0f}."
    convo = "\n".join(f"{m['role']}: {m['content']}" for m in history[-12:])

    kb_hits = ncis_search(body.message, k=4)
    kb_context = ""
    for score, s in kb_hits:
        kb_context += f"\n\n[{s['title']} — {s['heading']}]\n{s['text'][:1400]}"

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
        yield f"data: {json.dumps({'done': True})}\n\n"

    return StreamingResponse(event_gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

# ----------------------- Consultations -----------------------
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

@api_router.post("/contact")
async def create_contact(body: ContactCreate):
    doc = {"id": str(uuid.uuid4()), **body.model_dump(), "created_at": datetime.now(timezone.utc).isoformat()}
    await db.contacts.insert_one(doc)
    return {"ok": True}

@api_router.get("/")
async def root():
    return {"message": "Nirmantra.ai API"}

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

@app.on_event("shutdown")
async def shutdown_db_client():
    client.close()
