import logging

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from database import (
    get_stats,
    get_verification,
    init_db,
    list_verifications,
    save_verification,
)
from verify import verify_text


logger = logging.getLogger("verifact")

# Each claim uses web-search credits and several seconds, so the input
# length is limited (input validation).
MAX_TEXT_LENGTH = 5000


app = FastAPI(
    title="VeriFact AI API",
    description="AI-Powered Hallucination Detection and Fact Verification System",
    version="1.1.0"
)

# Create the database tables if they do not exist yet.
init_db()


# --------------------------------------------------
# CORS
# --------------------------------------------------

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://localhost:5174",
        "http://localhost:5175",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:5174",
        "http://127.0.0.1:5175",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# --------------------------------------------------
# Request Model
# --------------------------------------------------

class VerificationRequest(BaseModel):
    text: str


# --------------------------------------------------
# Home
# --------------------------------------------------

@app.get("/")
def home():
    return {
        "message": "VeriFact AI Backend is running!",
        "status": "success"
    }


# --------------------------------------------------
# Health Check
# --------------------------------------------------

@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "service": "VeriFact AI"
    }


# --------------------------------------------------
# Verification API
# --------------------------------------------------

@app.post("/verify")
def verify(request: VerificationRequest):

    text = request.text.strip()

    if not text:
        return {
            "success": False,
            "error": "Please provide text to verify."
        }

    if len(text) > MAX_TEXT_LENGTH:
        return {
            "success": False,
            "error": (
                f"The text is too long. Please keep it under "
                f"{MAX_TEXT_LENGTH} characters."
            )
        }

    result = verify_text(text)

    # Save for the History page. If saving fails, the user still gets
    # the verification result (and never sees the raw database error).
    if result.get("success"):
        try:
            result["id"] = save_verification(text, result)
        except Exception as error:
            logger.error("Could not save verification: %s", error)

    return result


# --------------------------------------------------
# History
# --------------------------------------------------

@app.get("/history")
def history(limit: int = 50, offset: int = 0):

    limit = max(1, min(limit, 200))
    offset = max(0, offset)

    try:
        return {
            "success": True,
            "items": list_verifications(limit, offset)
        }
    except Exception as error:
        logger.error("Could not load history: %s", error)
        raise HTTPException(
            status_code=500,
            detail="Could not load the history right now."
        )


@app.get("/verification/{verification_id}")
def verification_detail(verification_id: int):

    try:
        result = get_verification(verification_id)
    except Exception as error:
        logger.error("Could not load verification: %s", error)
        raise HTTPException(
            status_code=500,
            detail="Could not load this verification right now."
        )

    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Verification not found."
        )

    return result


# --------------------------------------------------
# Stats (calculated from stored data only)
# --------------------------------------------------

@app.get("/stats")
def stats():

    try:
        return get_stats()
    except Exception as error:
        logger.error("Could not load stats: %s", error)
        raise HTTPException(
            status_code=500,
            detail="Could not load the statistics right now."
        )
