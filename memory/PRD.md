# BuildGuard — Product Requirements

## Razorpay Payments (replaces Stripe) (2026-08-11)
User: "replace Stripe with Razorpay everywhere" + "don't need stripe now". Keys in backend env `RAZORPAY_KEY_ID` (rzp_test_TOQb18HgGYCvGH) + `RAZORPAY_KEY_SECRET` (only Key ID exposed to browser).
- Backend (server.py): `razorpay` SDK client. `GET /api/razorpay/config` (key_id, enabled), `POST /api/razorpay/create-order` (auth; purpose 'boq'→BOQ_PRICE ₹199 / 'plan'→advisory_plans price; stores payment_transactions pending), `POST /api/razorpay/verify` (utility.verify_payment_signature; on success marks txn paid + fulfills: boq→estimates.boq_paid=true, plan→users.plans addToSet). Degrades gracefully (503) if keys unset.
- Frontend: `lib/razorpay.js` `payWithRazorpay()` (loads checkout.js, create-order → Razorpay modal → verify). Wired EstimateStudio `unlockBoq` (₹199 BOQ) + AdvisoryPlans `buyNow`. Stripe endpoints still exist in backend but are NO LONGER called by frontend.
- Verified (curl, live test keys): create-order returns real order_id; invalid signature→400; valid signature (HMAC computed)→{paid:true} + boq_paid set true. Compiles clean.
- ⚠️ Follow-ups: (1) Advisory Plans ADDONS not yet included in Razorpay amount (base plan price only); (2) consultations checkout (ProjectDetail.js /consultations/checkout) still on Stripe — migrate next; (3) real card modal flow not auto-tested (Razorpay-hosted); (4) PROD: add RAZORPAY_KEY_ID/SECRET to nimantra.net env + redeploy.


Bug: user received OTP via VOICE CALL / non-delivery. Root cause: `_send_via_2factor` appended `/AUTOGEN` as a template segment on a custom-OTP call → 2Factor voice fallback. Fix: switched to 2Factor's canonical **AUTOGEN SMS session flow** — `_twofactor_send` GETs `/SMS/{intl}/AUTOGEN` (their approved OTP SMS template) returning a session id; `_twofactor_verify` GETs `/SMS/VERIFY/{session_id}/{otp}`. Cores store `session_id` (not local hash). **Vendor onboarding OTP** (`/partner/vendor/otp/*`) now uses the same cores (removed mock demo_code). Optional `TWOFACTOR_TEMPLATE` env for a custom DLT template. Frontend: removed demo-OTP display from VendorRegister.js + ContactVendorDialog.jsx. Verified iteration_10 (8/8 backend + frontend 100%): SMS channel confirmed via log `[2Factor SMS AUTOGEN] channel=SMS`, no code/key leak, wrong-OTP 400, rate-limit 429. OTP tests: /app/backend/tests/test_otp_2factor.py (consume live SMS credits).


User chose model: Google email = the account identity; a verified mobile is stored ON that user (`users.mobile`, `users.mobile_verified`). Both Google & mobile-OTP reach the same dashboard; vendor-connect requires a verified mobile (no repeat OTP if already verified).
- Backend: `/auth/me` now returns `mobile` + `mobile_verified`. New Google-session-gated `POST /auth/mobile/request-otp` & `/auth/mobile/verify-otp` (reuse `_otp_request_core`/`_otp_verify_core` = real 2Factor, rate-limit, hashed, 5-attempt). `get_contact_identity` dependency accepts EITHER a mobile-OTP customer session OR a Google session whose mobile is verified (reads cookie or Bearer). `contact_vendor`, `can-review`, `review` use it → a Google user with verified mobile contacts vendors with NO OTP; unverified → 403 `mobile_verification_required`.
- Frontend: `MobileVerifyGate.jsx` (blocking modal on /dashboard when logged-in Google user has `mobile_verified===false` → mobile→OTP→checkAuth). `ContactVendorDialog.jsx` rewritten: tries contact first; only on 401/403 shows mobile→OTP (so verified users skip OTP). Demo OTP display removed everywhere.
- Verified (curl, simulated Google sessions): verified user → contact OK (lead+reveal, no OTP); unverified → 403; auth mobile request → 200; refactored customer OTP intact.
- Follow-up: vendor-portal OTP (VendorRegister.js) still on its own mock code — unify to 2Factor next. Prod: add TWOFACTOR_API_KEY to nimantra.net env + redeploy.


Production-ready real-SMS mobile OTP via **2Factor.in** (key in backend env `TWOFACTOR_API_KEY`, never exposed). User chose (b): mobile OTP alongside Google.
- Backend (server.py): `_normalize_indian_mobile` (validates [6-9]\d{9}), `_send_via_2factor` (httpx GET `2factor.in/API/V1/{key}/SMS/{intl}/{code}/AUTOGEN`, user-safe errors, no key in logs), upgraded `/customer/otp/request` (secure `secrets` OTP, hashed with HMAC, 10-min expiry, rate-limit 1/30s + 5/hr) + `/customer/otp/verify` (max 5 attempts, HMAC compare, sets mobile_verified+last_login, JWT HttpOnly Secure SameSite=None cookie 7d) + new `/customer/logout`. Imports added: hmac, hashlib, secrets, re.
- Frontend: ContactVendorDialog.jsx now uses real OTP (removed demo-code display). Session persists app-wide (cookie+localStorage) → no repeat OTP across customer/vendor-network pages.
- Verified (curl): invalid mobile→400, request→{sent:true} (no code/key leaked), 2nd request→429 rate-limit, wrong OTP→400, logout→ok. 2Factor accepted send.
- ⚠️ NOT YET WIRED (follow-ups): (1) surfacing mobile-OTP as a login button on the Google-based /dashboard so a mobile user lands there (option b full unification — Google login untouched & still works); (2) vendor-portal OTP (/partner/vendor/otp in VendorRegister.js) still uses its own mock demo code — unify to 2Factor next. Staff/admin (/login) intentionally stays email+password.
- PROD: add TWOFACTOR_API_KEY to nimantra.net env + redeploy.


## Admin Customers & Activity Dashboard (2026-08-10)
New admin analytics view at **/admin/customers** (admin+manager; PartnerNav link "Customers"). Answers: how many customers signed up, projects created, AI chats, + customer details and city-wise projects.
- Backend: `GET /api/partner/manage/customers` → totals {customers (users), projects, projects_with_report, website_ai_chats (distinct public_chat_messages.session_id), project_ai_chat_users (distinct chat_messages.user_id)}, by_city map, customers[] (name/email/signup date/project_count/cities), projects[] (name/city/type/budget/score/owner/created).
- Frontend: AdminCustomers.js — 5 stat cards, "Projects by City" bar chart (recharts), Customers/Projects tabs with search.
- Verified: endpoint returns live data (5 customers, 3 projects, 8 website chats, city split); compiles clean, no runtime errors. NOTE: website AI chats are anonymous visitor sessions (not linked to signed-in users).


## Email Notifications — Resend (2026-08-10)
Admin email notifications to **NOTIFY_EMAIL** (set to setmyhouseindia@gmail.com) via Resend, on: (1) Contact Us form submit (`POST /api/contact`), (2) new vendor lead (`POST /api/partner/public/vendor/{id}/contact`).
- Helper `send_notification_email(subject, html, reply_to)` in server.py — non-blocking (asyncio.to_thread), NO-OPS safely + logs `[EMAIL SKIPPED]` if `RESEND_API_KEY` unset. `_email_shell()` builds branded HTML.
- .env keys added: `NOTIFY_EMAIL`, `SENDER_EMAIL` (default onboarding@resend.dev), `RESEND_API_KEY` (EMPTY — user must paste their `re_...` key). requirements.txt: resend==2.35.0.
- ⚠️ PENDING USER: paste Resend API key (sign up at resend.com with setmyhouseindia@gmail.com so onboarding@resend.dev can deliver to it without domain verification). Then restart backend. For production nimantra.net, add RESEND_API_KEY to prod env + redeploy.
- ✅ ACTIVATED (2026-08-11): RESEND_API_KEY set in preview .env. Verified REAL email delivery (Resend email id returned) for Contact Us submit. Lead emails use same helper. STILL PENDING: add RESEND_API_KEY to production env + redeploy for nimantra.net. Optional: verify nirmantra.net domain in Resend to send from a branded address (currently onboarding@resend.dev).
- Verified: contact form saves + email hook fires (skips cleanly without key). Real delivery UNTESTED (no key provided).


## Original Problem Statement
Premium SaaS web app for independent homeowners constructing houses in India. Create projects, enter plot & budget details, upload construction documents (floor plans, BOQ, quotations, images, soil reports), receive an AI-generated Construction Health Report (overall score, estimated cost, optimizations, risks, next steps, CTA to book consultation). Clean, premium, mobile-responsive, trust-inspiring. Includes auth, project dashboard, secure document storage, AI chat, consultation booking.

## User Choices
- Auth: Emergent-managed Google OAuth (social login)
- AI model: Claude Sonnet 4.6 (`claude-sonnet-4-6` via emergentintegrations + EMERGENT_LLM_KEY)
- Consultation: booking request form (no payment)
- Uploads: PDF + Images + Excel/CSV via Emergent Object Storage
- AI: analyzes uploaded document content + form details

## Architecture
- Backend: FastAPI (`/app/backend/server.py`), MongoDB (motor). All routes `/api` prefixed.
- Frontend: React + Tailwind + Shadcn UI, recharts. Design: "Industrial Earthy" (Terracotta #C25E30 + Slate), Cabinet Grotesk + Satoshi fonts.
- Object storage via Emergent objstore API; DB is source of truth (soft-delete).
- Document text extraction: pypdf (PDF), openpyxl (xlsx), csv/txt decode — fed to Claude.

## Personas
- Independent homeowner in India building a house, non-expert, budget-conscious, wants trust and clarity.

## Implemented (2026-08-03)
- Google OAuth session auth (cookie + Bearer), /auth/session, /auth/me, /auth/logout
- Projects CRUD + dashboard with create dialog
- Document upload/list/soft-delete/download (object storage), categories
- AI Construction Health Report (Claude): overall_score, score_label, summary, estimated_cost, optimizations, risks, next_steps, cost_breakdown — rendered with pie chart
- AI chat advisor (SSE streaming, persisted history)
- Consultation booking form (online/site, date, phone, message)
- All 9 backend tests pass; AI report + chat verified with real Claude output; frontend e2e verified via screenshots

## Implemented — Material Intelligence & Upgrade Engine (2026-08-06)
NCIS Estimate Studio (`/estimate`) is now login-protected and every estimate ties to a project.
- Brand hierarchies per work package (MATERIALS in server.py); upgrading a package recalculates only that package.
- Live graphical cost impact: comparative-options bar chart + top-package chart (recharts).
- 3 auto-generated options: Smart Budget (cheapest brand/pkg), Recommended (current selection), Premium (top brand/pkg).
- AI Recommendation Engine: `POST /api/estimate/recommendation` (Claude sonnet-4-6) → {why, alternatives[], verdict}; persisted to estimate.
- Estimate Confidence Score: `GET /api/estimate/confidence/{project_id}` from uploaded doc categories — floor_plan(architectural)+structural+soil_report → 97% High; arch+one → 88%; arch only → 80%; else 68% Assumed. Added "structural" upload category in ProjectDetail.
- AI BOQ (PAID ₹199 via Stripe): `boq/checkout` → Stripe; `boq/generate` (Claude) gated by boq_paid; `_mark_paid` handles purpose=boq.
- Launch coupon **FREEBOQ100** = 100% off BOQ for first 100 unique customers: `GET /api/estimate/boq/coupon`, `POST /api/estimate/boq/apply-coupon` (distinct user_id count in db.coupon_redemptions).
- Downloads: `GET /api/estimate/{id}/download?kind=estimate|boq&fmt=pdf|excel` (reportlab PDF + openpyxl Excel); BOQ downloads gated by boq_paid.
- Save/list: `POST /api/estimate/save`, `GET /api/estimate/list`; ProjectDetail has an "Estimates" tab listing saved estimates with download buttons.
- Verified: backend pytest 19/19 (iteration_5) + curl (confidence, save, recommendation, BOQ gating/generate, PDF/Excel, coupon); frontend Playwright flows pass.

## Backlog / Future
- Post-login advisor continuity (2026-08-07): home chat "Sign in to continue"/attach sets bg_chat_continue; Dashboard then redirects users-with-projects to recent project chat (/project/{id}?tab=chat) and shows an inline DashboardAdvisor (public chat) for first-time/no-project users. Verified live (streams reply).
- Home/Project AI chat (2026-08-07): removed voice buttons; home chat limited to 3 free prompts then login-gate; attachment on home asks login + redirect to dashboard; replies use generic sans font; project ChatTab attachment uploads to Documents + AI replies (area statement for layouts via doc_context in /api/chat); uploading any document auto-regenerates the Construction Health Score. Verified by testing_agent (iteration_6, 8/8 pass).
- Advisory Plans module (2026-08-06/07): DB-driven plans + preview + Stripe Buy Now (invoice/order/history) + My Plans + admin CRUD/revenue; every customer = AI Starter member with CRN starting NAI1101.
- PENDING: Twilio integration (paused by user — awaiting use case + Account SID/Auth Token/phone number).
- Homepage (2026-08-06): public AI chat open to all (no login/project) via `POST /api/public/chat`; "Our Promise" trust section (independence / zero-commission); global floating "Book Expert Consultation" CTA (deep-links to latest project consult tab); Home/Dashboard nav for logged-in customers; auth-aware PublicNav.
- Partner admin (2026-08-06): shared PartnerNav across /manager, /admin, /admin/estimate (Vendors · Categories & Rewards · Estimate Config) fixing "can't get back to vendors". Vendor profile: project photos optional up to 20 (capped in UI + backend `vendor_upload_media`), plus save-&-submit-anytime notice ("only complete profiles get business").

- Technology page (2026-08-06): new public `/technology` (Powered by NCIS™) — hero, 10-engine ecosystem cards (ACTIVE/COMING SOON), animated NCIS pipeline diagram, "Why NCIS is Different" comparison table. Added to PublicNav. Landing audience figure updated to ₹30 lakh–₹9 crore.
- Paid consultations (Stripe, emergentintegrations Flow B) added 2026-08-03: tiers online_30 ₹199 / online_60 ₹499 / onsite ₹1999; 2 fixed daily slots (12–1 PM, 4–5 PM) each bookable once/date; promo LAUNCH99→₹99 online-only; success → status paid_confirmed shown in Overview. Uses shared test key STRIPE_API_KEY=sk_test_emergent. NOTE: claimable Stripe sandbox is NOT available for India; to accept real payments the user must provide their own Stripe key (BYOK) with a registered business.
- P1: Vision-based analysis of uploaded images (currently images noted by filename/category only; text docs fully analyzed)
- P1: Email/SMS notification on consultation booking
- P2: Report PDF export / share link
- P2: Multi-user collaboration on a project
- P2: Signed short-lived download URLs

## Customer Vendor Network (2026-08-10)
Customer-facing Vendor Listing + Profile + OTP Contact + Leads + Dashboards. Tested 100% (iteration_9, 16/16 backend + all frontend flows).
**Trust model:** vendor doc gets `verified` (bool) + status `live`; public shows ONLY Live+Verified ("Nirmantra Verified Partner" badge only when verified). Workflow: Discovery→Prospect→Registration→Admin Review→Verify→Approve→Live. Demo vendors migrated Live+Verified via `migrate_vendors_public()` at startup.
**Privacy:** phone NEVER on public listing/profile; revealed only after customer OTP verification via the contact flow. Business email shown on profile.
**Backend (server.py):**
- Public: `GET /partner/public/directory` (filters city/category/subcategory, live+verified, no phone), `GET /partner/public/vendor/{id}` (no phone, email+portfolio+reviews), `GET /partner/public/cities` (metros + managed + live cities, ~expandable to 100).
- Customer OTP session (mock, JWT role=customer, cookie `customer_token`): `POST /customer/otp/request`, `/customer/otp/verify`, `GET /customer/me`, `get_customer` dep.
- Contact→Lead: `POST /partner/public/vendor/{id}/contact` (creates lead in `db.leads`, in-app `vendor_notifications`, reveals phone/email). Session persists → contact many vendors, no re-OTP.
- Reviews (verified customer only): `GET .../can-review` + `POST .../review` gated to customers with a closed/converted/completed lead.
- Vendor leads: `GET /partner/vendor/leads` (counts + hides customer_id), `PUT /partner/vendor/leads/{id}/status`.
- Admin leads: `GET /partner/manage/leads` (filters vendor/city/category/status/date + aggregates), `GET /partner/manage/leads/export.xlsx`, `PUT .../{id}/status`.
- Admin control: `PUT /partner/manage/vendors/{id}/verify`, `.../profile` (edit), `DELETE .../{id}` (remove→status removed), review moderation `GET/PUT .../reviews`, cities CRUD `/partner/manage/cities`. VALID_STATUSES += live, removed.
- Vendor profile new fields: intro (≤600), subcategory, projects_handled, services, team.
**Frontend:** Partners.js (listing), VendorProfile.js (`/partner/:id`), ContactVendorDialog.jsx (OTP), customerApi.js, AdminLeads.js (`/admin/leads`), VendorPortal Leads tab + new fields, ManagerPortal Live/Verify/Remove controls, PartnerNav Leads link.
**Incentive retained:** 100% profile completion = 2 free leads.
**FUTURE:** real SMS OTP (Twilio, paused); email lead notifications (Resend); listing pagination; per-mobile OTP rate-limit; modularize server.py into routers.


Standalone INTERNAL admin tool at `/vda` — deliberately NOT linked from the public Nirmantra site (public "Book Expert Consultation" CTA is hidden on /vda). Discovers publicly listed construction businesses via **Google Places Classic API** (`textsearch/json` + `place/details/json`; the provided key only supports the Classic API, NOT Places API New).
- Backend (`/app/backend/server.py` ~L1918-2103): all `/api/vda/*` endpoints protected with `Depends(require("admin"))` (partner JWT). Endpoints: POST `/vda/discover`, GET/POST/PUT `/vda/categories`, GET `/vda/prospects` (+filters city/category/band/has_phone/has_website), GET `/vda/prospects/{id}`, PUT `/vda/prospects/{id}/status`, GET `/vda/dashboard`, GET `/vda/export.csv`, GET `/vda/activity`.
- Workflow: query Google → structure → **dedup** (Google Place ID / normalized name+city / website) → **Discovery Score /100** (rubric: category+20, city+15, phone+15, website+10, email+10, portfolio+10, reviews+10, instagram+5, experience+5 → bands High≥80 / Medium≥60 / Low<60) → **profile completeness %** → store in `vda_prospects`; runs logged in `vda_runs`.
- Data integrity: missing fields stored as "Not Available" — never invented.
- Frontend (`/app/frontend/src/pages/vda/`): dark-sidebar ops dashboard with Super-Admin-only login gate + 9 sections: Dashboard, Discover Vendors, Vendor Prospects (filter/search/detail-drawer/status), Categories (toggle/add), Verification (pipeline tabs), Reports (charts), Export (CSV), Activity Logs, Settings (rubric/source status).
- Verified (iteration_7, 100% backend+frontend): real Noida/Interior Designer run → 50 unique prospects (46 phones, 44 websites); manager role correctly blocked (403). RBAC + all 9 sections working.
- FUTURE: scheduled/bulk multi-category runs; email/instagram enrichment; convert VDA prospect → onboard into main Verified Partner system.

### VDA enhancements (2026-08-10)
- Excel (.xlsx) export: `GET /api/vda/export.xlsx` (openpyxl, styled, freeze header) alongside CSV. Export section has both CSV + Excel buttons.
- One-Click Onboard: `POST /api/vda/prospects/{id}/onboard` (admin) creates a `partner_users` vendor (status=pending, source="VDA", pre-filled company/mobile/category/address/social from the prospect), marks prospect verification_status=Onboarded, idempotent (dedup by mobile / existing onboarded_vendor_id). Prospect drawer shows an "Onboard as Partner" button → green "Onboarded to Partner CRM (pending admin review)" state. Verified iteration_8 (frontend 100%) + curl (vendor appears in /api/partner/manage/vendors?status=pending).

### UX Overhaul — Phase 1 (2026-06, "Journey Backbone")
User brief: make Nirmantra feel like ONE guided construction journey (not a collection of tools). Keep all backend logic/NCIS/VDA/CRM/Estimate/vendor/auth intact — improve EXPERIENCE only. Design blueprint at /app/design_guidelines.json (kept LIGHT theme + teal #0E9AA7/navy brand; did NOT adopt full dark theme — too risky/out of scope).
**Delivered (verified iteration_11, 100%):**
- Landing hero: single primary CTA "Create My Project" (auth-aware: startLogin('/new-project') if logged-out, else navigate), secondary "Ask NCIS™", tertiary "explore verified vendors" link. Same change on how-cta + final cta-primary. Removed report as primary; report/consult no longer compete in hero.
- Floating "Book Expert Consultation" (ConsultCTA.js) now hidden for logged-out visitors (`if(!user) return null`).
- NEW guided Project Wizard `/new-project` (Protected) — `/app/frontend/src/pages/ProjectWizard.js`. 4 steps (name/city → plot area+unit+ground coverage → floors+basement → stage+optional budget) with LIVE Estimated Construction Area calculator (navy card). Post-create Launchpad ("Your project is ready → What next?") with 4 action cards (estimate/upload/chat/vendors) + summary.
- Backend (`server.py`): ProjectCreate extended (ground_coverage, basement, stage, budget now Optional). `compute_construction_area()` normalizes units→sqft (sqft/sqyd×9/sqm×10.7639), stores plot_area_sqft, ground_floor_area, above_ground_area, basement_area, est_construction_area. Guarded None budget in report prompt + chat context. Verified: 200 sqyd/60%/3fl/1bsmt = 4,320 sqft.
- Dashboard: New Project button → /new-project (old modal removed); post-login bg_goto redirect; "Recommended next step" band; project cards show est. construction area.
- ProjectDetail Overview: rule-based "Recommended next step" card (no docs→upload / docs no report→generate / report→ask NCIS).
**OPEN DECISION:** MobileVerifyGate.jsx hard-blocks the ENTIRE dashboard for Google users with mobile_verified=false — this stops a first-timer from creating a project until OTP. Contradicts the new journey. Pending user decision: defer mobile verification to vendor-contact only, vs keep verify-once-after-login.
**Phase 2 (pending):** doc upload → "Analyse with NCIS™" → chat with doc context; chat suggested-question chips + rule-based contextual vendor/expert CTAs; contextual "Find Vendors for My Project".
**Phase 3 (pending):** Health Report → Save/Add to My Project; expert-escalation placement; simplified nav (Home/My Project/NCIS/Find Vendors/Tools/Learn); mobile-first + visual declutter pass.
**ON HOLD:** consultation→Razorpay migration (code written in ProjectDetail.js + /api/consultations/razorpay-order + verify, NOT tested/finished per user "hold razorpay").

### Rebrand — Logo + color alignment (2026-06)
- New logo/icon (navy rounded-square, cyan "N" + orange diagonal stroke) swapped everywhere: artifact `3lbt7aob_nirmantra_ai_icon.png` replaces old `qp6eo3dr_nirmantra_icon_dark.png` in Navbar, PublicNav, Footer, StaffLogin, VendorPortal, VendorRegister, PartnerNav + favicon (public/index.html).
- Minimal, contrast-safe palette shift to match logo (global replace_all, 38 files): primary #0E9AA7→#0E9AC8 (bluer cyan, same R/G luminance), hover #0B7E89→#0B7EA4, accent amber #EBA05B→#F5923C (logo orange); rgba variants updated in index.css/component shadows. Verified via landing screenshot; webpack compiles clean.

### Phase 2 Analyse Loop + Testimonials + Savings Guide (2026-06)
- **Analyse Loop (verified iter_12, race fixed):** Document upload → success banner with "Analyse with NCIS™" (`upload-success-banner`/`analyse-with-ncis-button`) + per-row `analyse-doc-{id}`. Opens chat with context header (`chat-context-header`, project + doc), auto-sends category-aware analysis prompt, shows suggestion chips (`chat-suggestions`). Backend chat already auto-includes all project docs in context. Race/StrictMode fix: lifted focusDoc+pendingAnalyze to parent (ProjectDetail), module-level `lastAnalyzedNonce` guard, effect gated on history `loaded`.
- **Homepage testimonials (verified iter_13, 100%):** Admin-managed collection `testimonials`. Public GET /api/testimonials (published, sorted). Admin CRUD /api/partner/testimonials (require admin; GET admin/manager). Seeded 3 Delhi-NCR illustrative reviews (Noida Amit&Neha Sharma, Gurugram Rohit Mehta, Delhi Sanjay Khanna). Fields: customer_name, initials, city, locality, customer_type, review, project_type, display_order, verified, published. Landing renders initials avatars (NO stars/photos), disclaimer "Illustrative homeowner scenarios. Individual experiences and results may vary.", "Verified Homeowner" badge only if verified. Admin UI: /admin/testimonials (AdminTestimonials.js) + PartnerNav item (admin only). Reusable pytest: /app/backend/tests/test_testimonials.py.
- **"10 ways to save up to 20%" guide:** Added as the FOURTH card in homepage Proof stories row (`story-card-guide`) → full page /guide/save-20-percent (GuideSave20.js): hero + stats strip (500+ partners, expert advice, design optimisation, material selection) + 10 numbered ways + CTA. NOT a standalone homepage section (per user).

### NCIS Knowledge Center — Phase 1 & 2 (2026-08)
Standalone internal app at **/kc** (Super Admin only, own login gate + sidebar; NOT in Admin Panel). Data-driven knowledge → NCIS retrieval → AI answer, no code changes needed to update knowledge.
- **Schema:** Mongo `knowledge` (unified: domain GENERAL/MIA/DIA/QIA/VDA/BYLAW/COST, type knowledge_card/material/vendor_price/document, common fields + typed `data{}`, status draft/review/published/archived, version, source/effective_date/confidence, created/updated_by). `agents` (registry, config-driven keywords), `knowledge_gaps`, `retrieval_logs`.
- **Retrieval wiring (server.py):** TF-IDF `KB_INDEX` over PUBLISHED records (`reload_kb()` on publish/update/delete/startup). `route_domains()` reads active-agent keywords from DB (config-driven, multi-domain). `build_verified_context()` builds per-`[AGENT: X]` blocks with source/date/confidence; city-guard prevents cross-city material prices; general fallback. `KC_GOVERNANCE`: never invent prices/rates/bylaw values; label QIA quantities as estimates; not legal approval. Wired into BOTH `POST /api/chat` and `POST /api/public/chat`; `kc_log_retrieval()` logs + auto-creates knowledge gaps for unmatched specialist domains.
- **Endpoints (require admin):** /api/kc/overview, CRUD /api/kc/knowledge (+/status), /api/kc/import/parse + /import/materials (Excel/CSV), POST /api/kc/documents (extract_text → draft, domain-scoped), /api/kc/gaps(+status), /api/kc/agents, /api/kc/logs. Vendor price submission: POST /api/partner/vendor/material-price (require vendor → status review).
- **Phase 1 (iter_14, 100%):** MIA materials, Excel import, manual/vendor entry, workflow, search, gaps, agent registry, MIA→NCIS→AI (cement Noida Rs 425 verified).
- **Phase 2 (iter_15, 100%):** DIA/QIA/BYLAW activated (config-driven routing), multi-agent orchestration (e.g. flooring choice+cost combines DIA+QIA+MIA), NCR bylaw (GNIDA G+2 with qualification), document/PDF ingestion (draft→review→publish, domain-assigned), MIA regression intact, fallback declines unknown-city prices. KC UI nav: Overview/Library/MIA/DIA/QIA/Bylaws/Documents/Gaps/Agents.
- **Frontend:** /app/frontend/src/pages/kc/KnowledgeCenter.js (single standalone app; login gate reuses partner auth, admin-only). Route in App.js `/kc`.
- **Regression suites:** /app/backend/tests/test_kc_knowledge_center.py (14), test_kc_phase2.py (9).
- **Phase 3 backlog:** external/web price discovery fallback, advanced cross-agent reasoning, analytics, sources&versions UI, automated gap workflows, COST domain, response-trace UI. Hardening notes: route_domains whole-word match; doc size/MIME limits; runtime load_agent_routes() if agent-edit UI added.
