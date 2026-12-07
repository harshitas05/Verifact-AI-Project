# check_claims.py
# Run from the backend folder (venv active):  python check_claims.py
# Writes a compact summary to check_output.txt (no secrets inside).

from verify import verify_claim

CLAIMS = [
    # batch 1 (true)
    "The Eiffel Tower was completed in 1889.",
    "Marie Curie won two Nobel Prizes.",
    "Neil Armstrong walked on the Moon in 1969.",
    "Albert Einstein developed the theory of relativity.",
    # batch 2 (false)
    "The Eiffel Tower was completed in 1925.",
    "Albert Einstein discovered penicillin.",
    "Neil Armstrong walked on the Moon in 1975.",
    "Mount Everest is located in Brazil.",
]

lines = []

for claim in CLAIMS:

    result = verify_claim(claim)

    lines.append(f"CLAIM: {claim}")
    lines.append(f"  RESULT: {result['status']}")

    for s in result["sources"]:
        lines.append(
            f"  - {s['domain']} | {s['status']} | "
            f"nli={s['nli_label']} {s['nli_confidence']} | "
            f"sim={s['similarity']} | year_conflict={s['year_conflict']}"
        )
        lines.append(f"      sentence: {s['evidence_sentence'][:160]}")

    lines.append("")

text = "\n".join(lines)

with open("check_output.txt", "w", encoding="utf-8") as f:
    f.write(text)

try:
    print(text)
except UnicodeEncodeError:
    print(text.encode("ascii", "replace").decode("ascii"))

print("\nSaved to check_output.txt (in the backend folder)")
