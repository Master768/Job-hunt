---
topic: JobPilot Product & PRD
goal: Brainstorm JobPilot product direction and features to create a PRD
mode: facilitator
created: 2026-12-11T20:35
status: complete
---

- (technique) started Yes And Building
- (idea) Pain point: regenerating resumes in DOCX causes ATS parsing failures, manual hassle, and risk of LLM adding fake claims that HRs scrutinize
- (idea) Auto-discover jobs posted within the past 5 days for AI Engineer, Data Science, and AI Agents Evaluation
- (idea) Fetch JD from each discovered post and generate a verified, tailored resume
- (idea) Human-in-the-loop verification gate before saving the updated resume
- (idea) After verification, save resume, open/take user directly to the apply page, and log all details to Excel
- (idea) Batch-score all discovered 5-day jobs against master_resume.yaml and let human select high-scoring ones to proceed
- (decision) Human brings job link and JD -> evaluate, verify, save 1-page resume, open apply page, and update status in Excel (avoids login/anti-bot ToS issues)
