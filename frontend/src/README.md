VeriFact AI: AI Response Verification & Hallucination Detection
Final-year project by Harshita,Ganavi,Achala, ISE DEPARTMENT, DSATM COLLEGE.
VeriFact AI is a verification layer for Large Language Model (LLM) answers. The user pastes an AI-generated response. The system splits it into factual claims, retrieves evidence from several sources, checks whether each claim is supported, contradicted, or has insufficient evidence, and produces a reliability score with a claim-by-claim report.
> The score shows how much of a response is backed by the evidence found. It is **not** a guarantee of truth.
---
1. Problem statement
LLMs write fluent answers that can contain wrong dates, wrong names, invented facts, and unsupported claims ("hallucinations"). A single "true / false" verdict is not enough: an answer usually mixes correct and incorrect claims, and some claims cannot be checked at all. VeriFact AI therefore verifies each claim separately and keeps "not enough evidence" distinct from "false".
2. Objectives
Extract individual factual claims from an AI response.
Retrieve evidence from more than one source and show where it came from.
Decide per claim: `SUPPORTED`, `CONTRADICTED` or `INSUFFICIENT_EVIDENCE`.
Combine the claim results into a reliability score.
Store every verification and show it again in a History view.
Measure the system honestly on labelled claims.
3. Architecture
```
Pasted AI response
   -> claim extraction (sentence splitting)
   -> entity extraction (builds search queries)
   -> evidence retrieval: Wikipedia + Wikidata + Tavily web search
   -> evidence sentence selection (MiniLM similarity)
   -> NLI verdict (cross-encoder) + year-mismatch check
   -> relevance gate + per-source status
   -> majority vote -> claim status
   -> reliability score (0-100) -> report + saved to SQLite
```
Part	File	Job
API	`backend/main.py`	FastAPI endpoints, input validation, error handling
Pipeline	`backend/verify.py`	Retrieval, NLI, voting, scoring
Storage	`backend/database.py`	SQLite history and statistics
Evaluation	`backend/evaluate.py`	Accuracy, precision, recall, F1, latency
Frontend	`frontend/src/App.jsx`	React interface, reliability gauge, History
4. Methodology
Claim extraction: the response is split into sentences. Each sentence of at least 20 characters is treated as one claim (compound sentences are not split).
Evidence sources: the best-matching Wikipedia article intro (chosen by similarity among search candidates), the Wikidata entity description, and up to two independent web pages from the Tavily search API.
Evidence sentence: the sentence most similar to the claim (Sentence-BERT `all-MiniLM-L6-v2`, cosine similarity). Birth-death dates such as "(1930-2012)" are removed first because they confuse the NLI model.
NLI: `cross-encoder/nli-distilroberta-base` labels the evidence sentence as entailment, contradiction or neutral for the claim. Only verdicts with confidence of at least 0.55 count.
Year check: for Wikipedia, if the claim's year appears nowhere in the evidence but the best sentence states a different year, the source contradicts the claim. Future years are ignored.
Relevance gate: a Wikidata or web source may vote only if its evidence sentence shares at least 2 content words with the claim.
Similarity is not truth: high similarity alone never marks a claim as supported unless the NLI model is unsure (and never when it is confidently neutral).
Voting: the majority of decisive sources wins. A tie, or no decisive source, gives `INSUFFICIENT_EVIDENCE`. Insufficient evidence is never treated as proof that a claim is false.
Reliability score: `SUPPORTED = 100`, `INSUFFICIENT_EVIDENCE = 50`, `CONTRADICTED = 0`, averaged over claims. High is 75 or more, Moderate is 50 or more, Low is below 50. The weights are constants in `verify.py`.
5. Features
Implemented:
Paste-and-verify interface with claim-level results, evidence sentences, NLI verdicts and source links
Circular reliability gauge and an on-screen note that the score is not a guarantee
Verification history (SQLite) with reopenable reports, and statistics computed only from stored data
Evaluation script producing accuracy, precision, recall, F1, confusion matrix, retrieval check and latency
Input validation (length limit), friendly error messages, secrets kept in `.env`
Planned (not implemented):
Generating the answer with an LLM inside the app (currently the user pastes a response)
PDF export of a report
User accounts and login (the interface has a placeholder Login button)
Evaluation on FEVER, HaluEval and TruthfulQA
Splitting compound sentences into separate claims, claim-type detection (opinion, prediction)
Vector database, multilingual support, source-credibility scoring, browser extension
6. Technology stack
Python, FastAPI, Uvicorn, Sentence-Transformers (MiniLM, NLI cross-encoder), scikit-learn, requests, BeautifulSoup, SQLite, React with Vite. Evidence: Wikipedia API, Wikidata API, Tavily Search API.
7. Installation
Requirements: Python 3.10 or newer, Node.js 18 or newer, an internet connection, and a free Tavily API key. The first run downloads the models (a few hundred MB).
Backend
```
cd backend
python -m venv venv
venv\Scripts\activate        (Windows)   |   source venv/bin/activate   (Linux/Mac)
pip install -r requirements.txt
copy .env.example .env       (then edit .env and add your keys)
uvicorn main:app --reload
```
Frontend (new terminal)
```
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`. API documentation is at `http://127.0.0.1:8000/docs`.
8. Environment variables (`backend/.env`)
Variable	Meaning
`TAVILY_API_KEY`	Tavily search key. Without it the web source is skipped.
`CONTACT_EMAIL`	Your email, sent in the User-Agent header as Wikipedia/Wikidata require
Never commit `.env`. Keys are never exposed to the frontend.
9. API
Method and path	Purpose
`POST /verify`	Body `{"text": "..."}` (max 5000 characters). Returns the full result and saves it.
`GET /history?limit=50&offset=0`	Saved verifications, newest first
`GET /verification/{id}`	One saved result
`GET /stats`	Totals and claim-status percentages from stored data
`GET /health`	Health check
`POST /verify` returns `result`, `reliability_score`, `reliability_label`, `sources_checked`, `latency` and a `claims` list. Each claim has `status`, `supporting_sources`, `contradicting_sources` and `sources`. Each source has `domain`, `url`, `nli_label`, `nli_confidence`, `evidence_sentence`, `year_conflict`, `relevant` and `status`.
10. Evaluation
Method. The pipeline was run on labelled claims (`SUPPORTED`, `CONTRADICTED`, `INSUFFICIENT_EVIDENCE`), and the predicted status was compared with the label. Search results are cached so reruns are identical.
```
cd backend
python evaluate.py                                                   (development set)
python evaluate.py --claims heldout_claims.csv --name heldout        (held-out set)
```
Datasets. FEVER, HaluEval and TruthfulQA were not used. Two small hand-made sets were used:
`eval_claims.csv`: 44 development claims (16 true, 20 false, 8 unverifiable). The pipeline was tuned on this set.
`heldout_claims.csv`: 24 claims on different topics, kept for a single final run.
Results on the development set (44 claims).
Stage	Accuracy	Macro F1	CONTRADICTED precision / recall
Baseline	72.7%	63.5%	78.3% / 90.0%
+ lifespan stripping, relevance gate	77.3%	70.1%	84.2% / 80.0%
+ strict similarity fallback (final)	81.8%	76.2%	85.0% / 85.0%
Final configuration by category: true 15/16, wrong entity 8/8, wrong number 3/3, wrong year 6/9, unverifiable 4/8. Average latency was 7.1 s per claim (live searches, 4 sources).
The changes were tuned on this same set, so these figures are development results, not a benchmark.
Held-out set (24 claims): TODO, paste the result from `eval_report_heldout.txt` here, or delete this line if it was not run.
11. Limitations
Small hand-made evaluation sets; results do not generalise.
Evidence quality depends on the sources. Wikipedia and Wikidata are both Wikimedia projects, so they are not fully independent.
The NLI model is weak on date ranges ("lasted from 1939 to 1945") and sometimes calls an unrelated sentence a contradiction.
A wrong year is caught only when the retrieved evidence states the real year.
Opinions, predictions, private facts and vague claims are not recognised as such and can be mislabelled.
One sentence is one claim; compound sentences are not split.
Each claim costs web-search credits and takes several seconds.
No automated fact-checker can guarantee absolute truth; ambiguous claims need a human.
12. Folder structure
```
AI-Hallucination-Detector/
  backend/    main.py, verify.py, database.py, evaluate.py, eval_claims.csv,
              heldout_claims.csv, requirements.txt, .env.example
  frontend/   src/App.jsx, src/History.css, src/components/Navbar.jsx, ...
  README.md
```