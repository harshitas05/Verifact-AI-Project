# verify.py

import json
import os
import re
import time
from datetime import datetime
from functools import wraps
from urllib.parse import urlparse, quote

import numpy as np
import requests
from bs4 import BeautifulSoup
from sentence_transformers import SentenceTransformer, CrossEncoder
from sklearn.metrics.pairwise import cosine_similarity
from dotenv import load_dotenv


# ============================================================
# MODELS
# ============================================================

# Similarity model: "is this text about the same topic as the claim?"
model = SentenceTransformer("all-MiniLM-L6-v2")

# NLI model: "does this text AGREE with, DISAGREE with, or say
# nothing about the claim?" Evidence = premise, claim = hypothesis.
# NOTE: label order is this model's documented output order.
nli_model = CrossEncoder("cross-encoder/nli-distilroberta-base")
NLI_LABELS = ["contradiction", "entailment", "neutral"]


# ============================================================
# SETTINGS
# ============================================================

SUPPORTED_THRESHOLD = 0.65

# NLI must be at least this confident before we trust its
# entailment / contradiction call.
NLI_CONFIDENCE_THRESHOLD = 0.55

# Contribution of each claim status to the 0-100 reliability score.
RELIABILITY_WEIGHTS = {
    "SUPPORTED": 100,
    "INSUFFICIENT_EVIDENCE": 50,
    "CONTRADICTED": 0,
}

# Secrets and personal settings live in backend/.env (never in code):
#   TAVILY_API_KEY=tvly-xxxxxxxx
#   CONTACT_EMAIL=you@example.com
load_dotenv()

TAVILY_API_KEY = os.getenv("TAVILY_API_KEY", "")
CONTACT_EMAIL = os.getenv("CONTACT_EMAIL", "not-set@example.com")

# Total evidence sources per claim: Wikipedia + Wikidata + web results.
# Lower this (e.g. to 3) if verification feels too slow.
MAX_SOURCES = 4

# Remove birth-death dates such as "(1930-2012)" from evidence sentences
# before NLI. The NLI model wrongly treats them as conflicting with the
# year in the claim. Set to False to switch this fix off.
STRIP_LIFESPANS = True

# Relevance gate: a Wikidata or web source may only vote if its evidence
# sentence shares at least MIN_SHARED_WORDS content words with the claim.
# This stops off-topic pages from voting. Set RELEVANCE_GATE to False
# to switch it off. (Wikipedia is exempt: its article is chosen by title.)
RELEVANCE_GATE = True
MIN_SHARED_WORDS = 2

# Strict similarity fallback: for Wikipedia, high similarity may turn
# "no clear NLI verdict" into SUPPORTED, but NEVER when the NLI model is
# confidently neutral or leans to contradiction. High similarity only means
# "same topic", not "true". Set to False to restore the old behaviour.
STRICT_FALLBACK = True

CURRENT_YEAR = datetime.now().year

# Domains never used as web evidence (already used, or not factual).
BLOCKED_DOMAINS = {
    "wikipedia.org", "wikidata.org", "facebook.com", "instagram.com",
    "twitter.com", "x.com", "youtube.com", "reddit.com", "quora.com",
}

# Wikimedia requires a descriptive User-Agent with contact info.
HEADERS = {
    "User-Agent": f"VeriFactAI/1.0 (final-year project; contact: {CONTACT_EMAIL})"
}


# ============================================================
# SEARCH CACHE (used by evaluate.py)
# ============================================================
# When CACHE_ENABLED is True, every search result is saved in
# search_cache.json and reused next time. That makes evaluation runs
# repeatable (same evidence every run) and saves API credits.
# It is OFF by default, so the live app always searches fresh.
# Delete search_cache.json to force fresh searches.

CACHE_ENABLED = False
CACHE_FILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "search_cache.json"
)
CACHE_STATS = {"hits": 0, "misses": 0}
_cache = None


def _load_cache():

    global _cache

    if _cache is None:
        try:
            with open(CACHE_FILE, encoding="utf-8") as f:
                _cache = json.load(f)
        except Exception:
            _cache = {}

    return _cache


def cached_search(name):

    def decorator(func):

        @wraps(func)
        def wrapper(query, *args, **kwargs):

            if not CACHE_ENABLED:
                return func(query, *args, **kwargs)

            cache = _load_cache()
            key = f"{name}::{query}"

            if key in cache:
                CACHE_STATS["hits"] += 1
                return cache[key]

            CACHE_STATS["misses"] += 1

            result = func(query, *args, **kwargs)

            # Never cache an empty result: it may be a failed request.
            if result:
                cache[key] = result
                with open(CACHE_FILE, "w", encoding="utf-8") as f:
                    json.dump(cache, f, ensure_ascii=False, indent=1)

            return result

        return wrapper

    return decorator


# ============================================================
# CLAIM EXTRACTION
# ============================================================

def extract_claims(text):
    """Split the input into sentences, keep the ones long enough to be claims."""

    sentences = re.split(r"(?<=[.!?])\s+", text.strip())

    claims = []

    for sentence in sentences:
        sentence = sentence.strip()

        if len(sentence) >= 20:
            claims.append(sentence)

    return claims


# ============================================================
# ENTITY EXTRACTION (used to build better search queries)
# ============================================================

def extract_entity(claim):
    """
    Pick the longest run of capitalised words, e.g.
    'Alexander Fleming discovered penicillin in 1928.' -> 'Alexander Fleming'
    """

    # a name is a run of capitalised words or Roman numerals
    word = r"(?:[A-Z][a-z]+|\b[IVX]{1,4}\b)"
    matches = re.findall(word + r"(?:\s+" + word + r")*", claim)

    if not matches:
        return claim

    entity = max(matches, key=len)

    if entity.startswith("The "):
        entity = entity[4:]

    return entity


# ============================================================
# WIKIPEDIA
# ============================================================

def fetch_wikipedia_candidates(query, limit=3):
    """
    One API call: search Wikipedia and get each result's intro text.
    """

    params = {
        "action": "query",
        "format": "json",
        "generator": "search",
        "gsrsearch": query,
        "gsrlimit": limit,
        "prop": "extracts",
        "exintro": 1,
        "explaintext": 1,
        "exlimit": limit,
        "utf8": 1
    }

    try:
        response = requests.get(
            "https://en.wikipedia.org/w/api.php",
            params=params,
            headers=HEADERS,
            timeout=10
        )

        print("Wikipedia status:", response.status_code)

        if response.status_code != 200:
            return []

        pages = response.json().get("query", {}).get("pages", {})

        candidates = []

        for page in pages.values():

            title = page.get("title", "")
            extract = page.get("extract", "")

            if not title or not extract:
                continue

            candidates.append({
                "title": title,
                "url": "https://en.wikipedia.org/wiki/"
                       + quote(title.replace(" ", "_")),
                "domain": "wikipedia.org",
                "snippet": extract[:1500]
            })

        return candidates

    except Exception as e:
        print("Wikipedia error:", e)
        return []


@cached_search("wikipedia")
def search_wikipedia(query):
    """
    Search by entity AND by full claim, merge the results, and keep
    the page whose intro is most similar to the claim (the plain
    top search result is sometimes the wrong page).
    """

    candidates = []
    seen_titles = set()

    for q in (extract_entity(query), query):
        for candidate in fetch_wikipedia_candidates(q):
            if candidate["title"] not in seen_titles:
                seen_titles.add(candidate["title"])
                candidates.append(candidate)

    if not candidates:
        return []

    best = max(
        candidates,
        key=lambda c: calculate_similarity(query, c["snippet"])
    )

    print("Wikipedia picked:", best["title"])

    return [best]


# ============================================================
# WIKIDATA
# ============================================================

def search_wikidata(query):
    """Look up the claim's main entity on Wikidata."""

    return _wikidata_lookup(extract_entity(query))


@cached_search("wikidata_entity")
def _wikidata_lookup(entity):
    """
    Wikidata entity lookup. Returns a short description only, so it
    can rarely confirm a full claim on its own - it adds entity
    context as a second source.
    """

    params = {
        "action": "wbsearchentities",
        "format": "json",
        "language": "en",
        "search": entity,
        "limit": 3
    }

    try:
        response = requests.get(
            "https://www.wikidata.org/w/api.php",
            params=params,
            headers=HEADERS,
            timeout=10
        )

        print("Wikidata status:", response.status_code)

        if response.status_code != 200:
            return []

        results = []

        for item in response.json().get("search", []):

            label = item.get("label", "")
            description = item.get("description", "")
            entity_id = item.get("id", "")

            if not label or not entity_id:
                continue

            snippet_text = f"{label}: {description}" if description else label

            results.append({
                "title": label,
                "url": f"https://www.wikidata.org/wiki/{entity_id}",
                "domain": "wikidata.org",
                "snippet": snippet_text
            })

        return results

    except Exception as e:
        print("Wikidata error:", e)
        return []


# ============================================================
# WEB SEARCH VIA TAVILY (independent third-party sources)
# ============================================================

def get_domain(url):

    try:
        domain = urlparse(url).netloc.lower()

        if domain.startswith("www."):
            domain = domain[4:]

        return domain

    except Exception:
        return ""


def is_blocked_domain(domain):

    return any(
        domain == blocked or domain.endswith("." + blocked)
        for blocked in BLOCKED_DOMAINS
    )


@cached_search("tavily")
def search_tavily(query, max_results=6):
    """
    Tavily is a search API built for AI use: it returns a relevant
    text snippet from each web page, so we do not scrape anything.
    Needs TAVILY_API_KEY in .env (free tier available).
    """

    if not TAVILY_API_KEY:
        print("Tavily skipped: TAVILY_API_KEY not set in .env")
        return []

    try:
        response = requests.post(
            "https://api.tavily.com/search",
            headers={
                "Authorization": f"Bearer {TAVILY_API_KEY}",
                "Content-Type": "application/json"
            },
            json={
                "query": query,
                "search_depth": "basic",
                "max_results": max_results
            },
            timeout=15
        )

        print("Tavily status:", response.status_code)

        if response.status_code != 200:
            return []

        results = []

        for item in response.json().get("results", []):

            url = item.get("url", "")
            content = item.get("content", "")
            domain = get_domain(url)

            if not url or not content or is_blocked_domain(domain):
                continue

            results.append({
                "title": item.get("title") or domain,
                "url": url,
                "domain": domain,
                "snippet": content
            })

        return results

    except Exception as e:
        print("Tavily error:", e)
        return []


# ============================================================
# FETCH WEBPAGE TEXT (fallback when a snippet is very short)
# ============================================================

@cached_search("page")
def fetch_page_text(url, max_chars=6000):

    try:
        response = requests.get(url, headers=HEADERS, timeout=8)

        if response.status_code != 200:
            return ""

        soup = BeautifulSoup(response.text, "html.parser")

        for tag in soup(["script", "style", "nav", "footer",
                         "header", "aside", "form"]):
            tag.decompose()

        text_parts = []

        for paragraph in soup.find_all("p"):

            text = paragraph.get_text(" ", strip=True)

            if len(text) > 40:
                text_parts.append(text)

            if len(" ".join(text_parts)) >= max_chars:
                break

        return " ".join(text_parts)[:max_chars]

    except Exception:
        return ""


# ============================================================
# SEARCH MULTIPLE SOURCES
# ============================================================

def search_multiple_sources(claim, max_sources=MAX_SOURCES):

    collected = []
    used_domains = set()

    # 1. Wikipedia (best-matching article intro)
    for result in search_wikipedia(claim):

        if result["domain"] not in used_domains:
            collected.append(result)
            used_domains.add(result["domain"])
            break

    # 2. Wikidata (entity description)
    for result in search_wikidata(claim):

        if result["domain"] not in used_domains:
            collected.append(result)
            used_domains.add(result["domain"])
            break

    # 3. Independent web pages via Tavily, one result per domain
    for result in search_tavily(claim):

        if len(collected) >= max_sources:
            break

        if result["domain"] in used_domains:
            continue

        collected.append(result)
        used_domains.add(result["domain"])

    return collected[:max_sources]


# ============================================================
# SEMANTIC SIMILARITY
# ============================================================

def calculate_similarity(claim, evidence):

    if not evidence:
        return 0.0

    try:
        embeddings = model.encode([claim, evidence], convert_to_numpy=True)

        score = cosine_similarity([embeddings[0]], [embeddings[1]])[0][0]

        score = max(0.0, min(1.0, float(score)))

        return round(score * 100, 2)

    except Exception:
        return 0.0


# ============================================================
# EVIDENCE SENTENCE SELECTION
# ============================================================

def clean_evidence_text(text):
    """Remove web-page noise: markdown symbols, '[...]', 'alt=', extra spaces."""

    text = text.replace("[...]", " ")
    text = re.sub(r"\balt=\S*", " ", text)
    text = re.sub(r"[#|*>]+", " ", text)
    text = re.sub(r"\s+", " ", text)

    return text.strip()


def strip_lifespans(text):
    """
    Remove birth-death dates like '(1930-2012)' or '(14 March 1879 - 18
    April 1955)'. Only ranges of 20-125 years are removed, so a period
    such as '(1939-1945)' is kept.
    """

    def remove(match):

        years = [int(y) for y in re.findall(r"\d{4}", match.group(0))]

        if len(years) >= 2 and 20 <= years[-1] - years[0] <= 125:
            return ""

        return match.group(0)

    text = re.sub(
        r"\([^()]*\d{4}[^()]*[\u2013\u2014-][^()]*\d{4}[^()]*\)",
        remove,
        text
    )

    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s+([,.;:])", r"\1", text)

    return text.strip()


_STOPWORDS = {
    "the", "and", "for", "are", "was", "were", "has", "had", "have", "its",
    "his", "her", "who", "how", "why", "can", "not", "but", "you", "our",
    "any", "all", "this", "that", "these", "those", "with", "from", "into",
    "than", "then", "also", "only", "over", "under", "both", "each", "other",
    "such", "more", "most", "some", "very", "just", "like", "been", "being",
    "which", "their", "there", "they", "what", "when", "where", "will",
    "would", "could", "should", "about", "after", "before", "while", "said",
    "does", "did", "out", "off", "per", "may", "too", "yet",
}


def content_words(text):

    words = re.findall(r"[a-z0-9]+", text.lower())

    return {w for w in words if len(w) >= 3 and w not in _STOPWORDS}


def shared_word_count(claim, sentence):
    """
    How many content words of the claim also appear in the sentence.
    Words are compared by their first 4 letters, so 'walked' matches 'walk'.
    """

    sentence_stems = {w[:4] for w in content_words(sentence)}

    return sum(1 for w in content_words(claim) if w[:4] in sentence_stems)


def best_evidence_sentence(claim, evidence):
    """
    Pick the single sentence in the evidence most similar to the claim.
    NLI models judge ONE short sentence far better than a long
    paragraph full of unrelated facts. Questions (sentences containing
    '?') are skipped: a question is not evidence.
    """

    evidence = clean_evidence_text(evidence)

    sentences = [
        s.strip()
        for s in re.split(r"(?<=[.!?])\s+", evidence)
        if len(s.strip()) > 30 and "?" not in s
    ]

    def finish(sentence):
        return strip_lifespans(sentence) if STRIP_LIFESPANS else sentence

    if not sentences:
        return finish(evidence)

    try:
        embeddings = model.encode([claim] + sentences, convert_to_numpy=True)

        scores = cosine_similarity([embeddings[0]], embeddings[1:])[0]

        return finish(sentences[int(np.argmax(scores))])

    except Exception:
        return finish(evidence)


# ============================================================
# YEAR MISMATCH CHECK
# ============================================================

def extract_years(text):
    """
    Find 4-digit years (1000-2099). A decade such as '1940s' counts
    as every year from 1940 to 1949, so a claim about 1943 is not
    wrongly flagged against evidence that only says 'the 1940s'.
    """

    years = set(re.findall(r"(?<!\d)(1[0-9]{3}|20[0-9]{2})(?!\d)", text))

    for decade in re.findall(r"(?<!\d)(1[0-9]{2}|20[0-2])0s", text):
        start = int(decade) * 10
        years.update(str(y) for y in range(start, start + 10))

    return years


def has_year_conflict(claim, key_sentence, full_evidence):
    """
    True when the claim states a year that appears NOWHERE in the
    evidence, while the most relevant evidence sentence states a
    different year. Catches wrong-date hallucinations that a small
    NLI model often calls 'neutral'.

    Limitation (state this in your report): it is a heuristic. If
    the best sentence is about a different event, it can misfire.
    """

    # Short one-line descriptions (e.g. Wikidata) often contain
    # birth/death years like (1881-1955). They are not real evidence
    # about the claim, so never use them for the year check.
    if len(full_evidence) < 200:
        return False

    # A year in the future cannot appear in any evidence, so the check
    # would be meaningless (and unfair) for predictions like "in 2030".
    claim_years = {y for y in extract_years(claim) if int(y) <= CURRENT_YEAR}
    sentence_years = extract_years(key_sentence)

    if not claim_years or not sentence_years:
        return False

    return claim_years.isdisjoint(extract_years(full_evidence))


# ============================================================
# NLI CHECK
# ============================================================

def check_entailment(claim, evidence):
    """
    Returns (label, confidence): does the evidence agree with
    ('entailment'), disagree with ('contradiction'), or say nothing
    about ('neutral') the claim?
    """

    if not evidence:
        return "neutral", 0.0

    try:
        scores = nli_model.predict([(evidence, claim)])[0]

        probs = np.exp(scores) / np.sum(np.exp(scores))

        best_index = int(np.argmax(probs))

        return NLI_LABELS[best_index], round(float(probs[best_index]), 2)

    except Exception:
        return "neutral", 0.0


# ============================================================
# PER-SOURCE STATUS
# ============================================================

def get_source_status(similarity, nli_label, nli_confidence,
                      year_conflict=False, allow_similarity_fallback=True):
    """
    Order of decisions:
    1. NLI confident entailment      -> SUPPORTED
    2. NLI confident contradiction   -> CONTRADICTED
    3. Year mismatch                 -> CONTRADICTED
    4. Very high similarity          -> SUPPORTED (fallback, Wikipedia only,
                                        and only if NLI is unsure; see STRICT_FALLBACK)
    5. Otherwise                     -> INSUFFICIENT_EVIDENCE
    """

    if nli_label == "entailment" and nli_confidence >= NLI_CONFIDENCE_THRESHOLD:
        return "SUPPORTED"

    if nli_label == "contradiction" and nli_confidence >= NLI_CONFIDENCE_THRESHOLD:
        return "CONTRADICTED"

    if year_conflict:
        return "CONTRADICTED"

    if allow_similarity_fallback and similarity / 100 >= SUPPORTED_THRESHOLD:

        if not STRICT_FALLBACK:
            return "SUPPORTED"

        # Strong entailment/contradiction already returned above, so here
        # NLI is either unsure (low confidence) or confidently neutral.
        nli_unsure = nli_confidence < NLI_CONFIDENCE_THRESHOLD

        if nli_unsure and nli_label != "contradiction":
            return "SUPPORTED"

    return "INSUFFICIENT_EVIDENCE"


# ============================================================
# VERIFY ONE CLAIM
# ============================================================

def verify_claim(claim):

    sources = search_multiple_sources(claim)

    processed_sources = []

    supporting_count = 0
    contradicting_count = 0
    best_similarity = 0.0
    best_match = None

    for source in sources:

        evidence = source.get("snippet", "")

        # Short snippet -> try the full page (skip Wikidata: its
        # pages are JavaScript-rendered, so scraping returns nothing)
        if len(evidence) < 100 and source["domain"] != "wikidata.org":

            page_text = fetch_page_text(source["url"])

            if page_text:
                evidence = page_text

        similarity = calculate_similarity(claim, evidence)

        key_sentence = best_evidence_sentence(claim, evidence)

        nli_label, nli_confidence = check_entailment(claim, key_sentence)

        # Wikipedia intros are curated, so the year check and the
        # similarity fallback are safe there. Web snippets are noisy:
        # for them only an explicit NLI verdict counts.
        is_wikipedia = source["domain"] == "wikipedia.org"

        year_conflict = (
            has_year_conflict(claim, key_sentence, evidence)
            if is_wikipedia else False
        )

        sentence_similarity = calculate_similarity(claim, key_sentence)

        # Relevance gate (see settings): Wikidata and web sources may
        # only vote when their evidence sentence is about the claim.
        relevant = True

        if RELEVANCE_GATE and not is_wikipedia:
            relevant = shared_word_count(claim, key_sentence) >= MIN_SHARED_WORDS

        if relevant:
            status = get_source_status(
                similarity,
                nli_label,
                nli_confidence,
                year_conflict,
                allow_similarity_fallback=is_wikipedia
            )
        else:
            status = "INSUFFICIENT_EVIDENCE"

        if status == "SUPPORTED":
            supporting_count += 1
        elif status == "CONTRADICTED":
            contradicting_count += 1

        if similarity > best_similarity:

            best_similarity = similarity

            best_match = {
                "source": source["domain"],
                "title": source["title"],
                "url": source["url"],
                "text": evidence[:1000],
                "similarity": similarity
            }

        processed_sources.append({
            "source": source["domain"],
            "domain": source["domain"],
            "title": source["title"],
            "url": source["url"],
            "similarity": similarity,
            "nli_label": nli_label,
            "nli_confidence": nli_confidence,
            "year_conflict": year_conflict,
            "relevant": relevant,
            "sentence_similarity": sentence_similarity,
            "evidence_sentence": key_sentence,
            "status": status
        })

    # Majority of the decisive sources wins. A tie (including 0 vs 0,
    # or one source for and one against) means the evidence is missing
    # or conflicting, which is NOT treated as proof the claim is false.
    if contradicting_count > supporting_count:
        claim_status = "CONTRADICTED"

    elif supporting_count > contradicting_count:
        claim_status = "SUPPORTED"

    else:
        claim_status = "INSUFFICIENT_EVIDENCE"

    return {
        "claim": claim,
        "status": claim_status,
        "confidence": round(best_similarity, 2),
        "sources_checked": len(processed_sources),
        "supporting_sources": supporting_count,
        "contradicting_sources": contradicting_count,
        "sources": processed_sources,
        "best_match": best_match
    }


# ============================================================
# RELIABILITY SCORE
# ============================================================

def calculate_reliability_score(claim_results):

    if not claim_results:
        return 0.0, "Low"

    total = sum(
        RELIABILITY_WEIGHTS.get(claim["status"], 50)
        for claim in claim_results
    )

    score = round(total / len(claim_results), 2)

    if score >= 75:
        label = "High"
    elif score >= 50:
        label = "Moderate"
    else:
        label = "Low"

    return score, label


# ============================================================
# VERIFY COMPLETE TEXT
# ============================================================

def verify_text(text):

    start_time = time.time()

    claims = extract_claims(text)

    if not claims:

        return {
            "success": False,
            "result": "NO CLAIMS FOUND",
            "reliability_score": 0,
            "reliability_label": "Low",
            "sources_checked": 0,
            "supporting_sources": 0,
            "claims": [],
            "latency": 0
        }

    claim_results = []

    total_sources = 0
    total_supporting = 0

    for claim in claims:

        result = verify_claim(claim)

        claim_results.append(result)

        total_sources += result["sources_checked"]
        total_supporting += result["supporting_sources"]

    reliability_score, reliability_label = calculate_reliability_score(
        claim_results
    )

    contradicted_claims = sum(
        1 for c in claim_results if c["status"] == "CONTRADICTED"
    )

    insufficient_claims = sum(
        1 for c in claim_results if c["status"] == "INSUFFICIENT_EVIDENCE"
    )

    if contradicted_claims > 0:
        overall_result = "POSSIBLE HALLUCINATION"
    elif insufficient_claims > 0:
        overall_result = "NEEDS VERIFICATION"
    else:
        overall_result = "SUPPORTED"

    latency = round((time.time() - start_time) * 1000, 2)

    return {
        "success": True,
        "result": overall_result,
        "reliability_score": reliability_score,
        "reliability_label": reliability_label,
        "sources_checked": total_sources,
        "supporting_sources": total_supporting,
        "claims": claim_results,
        "latency": latency
    }
