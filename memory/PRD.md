# BuildGuard — Product Requirements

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

## Backlog / Future
- P1: Vision-based analysis of uploaded images (currently images noted by filename/category only; text docs fully analyzed)
- P1: Email/SMS notification on consultation booking
- P2: Report PDF export / share link
- P2: Multi-user collaboration on a project
- P2: Signed short-lived download URLs
