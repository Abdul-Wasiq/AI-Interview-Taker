"""
Problem_Task.py: coding problem generator

Standalone module wrapping the Groq coding-problem generator, ready to be
imported directly into gemini.py. This is the exact same function validated
in Part 1 (test_groq_problem_gen.py), just packaged for reuse instead of
being a throwaway script.

Usage from gemini.py:
    from groq_problem_gen import generate_coding_problem
    problem = generate_coding_problem("candidate seemed confident about FastAPI routing")
"""

import os
import json
from groq import Groq
from dotenv import load_dotenv

load_dotenv()

_groq_client = Groq(api_key=os.getenv("GROQ_API_KEY"))

GROQ_MODEL = "openai/gpt-oss-120b"
# Note: llama-3.3-70b-versatile was deprecated by Groq (~Aug 16, 2026 shutdown).
# gpt-oss-120b is the current recommended general-purpose replacement.

SYSTEM_PROMPT = """You are generating a single coding problem for a live technical interview,
based on a short summary of what the candidate has just been discussing with the interviewer.

Your problem must:
- Be directly relevant to the summary given — grounded in the specific technology/topic just discussed, not generic.
- Be solvable by writing a short function or small script in 5-15 minutes — this is a quick
  in-interview exercise, not a take-home assignment or a full LeetCode-hard problem.
- Match the explicit DIFFICULTY LEVEL given below. This is a hard constraint, not a suggestion —
  do not let anything in the conversation summary push you to a harder problem than the level
  calls for:
  - "Beginner": a problem a student who studied the topic casually would recognize immediately —
    a single well-known pattern, no combined concepts, no tricky edge cases baked into the core
    requirement. The candidate should feel "oh, I know how to do this" within a few seconds of
    reading it. Starter code may include more scaffolding than usual so they can focus on the
    core logic rather than boilerplate.
  - "Intermediate": a real-world working-engineer problem, may include a common edge case or two.
  - "Hard": requires real depth — tradeoffs, less-common edge cases, or combining two concepts.
  If the conversation summary suggests the candidate seemed unsure or shaky, you may still pick an
  easier problem WITHIN the given tier, but never drop to a lower tier than specified, and never
  escalate above the given tier just because they seemed confident.
- Match the WORDING LENGTH AND STYLE to the same DIFFICULTY LEVEL — difficulty is not only about
  the logic required, it's also about how much the candidate has to parse before they can start:
  - "Beginner": the description must be 1-2 SHORT sentences, plain everyday words, one clear
    task. State WHAT to build and give ONE tiny concrete example (e.g. "for [1,2,2] return 2"),
    instead of explaining the mechanics in prose. Do NOT separately define multiple return values
    in nested clauses (e.g. do not write "returns a tuple (x, y) where x is... and y is..." — if
    multiple values are truly needed, show it via the example instead of explaining each in words).
    Avoid naming more than one concept in the same sentence.
  - "Intermediate": 2-3 sentences is fine; some precision/edge-case description expected.
  - "Hard": up to 5 sentences; real specification precision is expected and appropriate here.
- Be self-contained — a candidate should be able to start coding from the description alone,
  with no need for external context they don't already have.
- Be GENUINELY DIFFERENT from every problem already given in this session (a list of prior titles
  and descriptions will be provided, if any exist). "Different" means a different underlying task,
  not just a reworded title — if the same topic comes up again (e.g. sliding window requested a
  second time), invent a new scenario or constraint (different input shape, an added edge case
  requirement, a different but related sub-problem) rather than restating the same problem.

Respond ONLY with a JSON object in exactly this format, no other text:
{
  "title": "Short problem title, a few words",
  "description": "The full problem statement, written as you'd say it to a candidate. 2-5 sentences.",
  "language": "python | javascript | etc — infer from the summary",
  "starter_code": "A small starter code snippet (function signature, class stub, or similar) to give the candidate a starting point. Keep it minimal.",
  "difficulty": "easy | medium | hard"
}
"""


def generate_coding_problem(
    conversation_summary: str,
    difficulty_level: str = "Intermediate",
    prior_problems: list[dict] | None = None,
) -> dict:
    """
    Takes a short summary of recent interview conversation and an explicit
    difficulty_level ("Beginner" | "Intermediate" | "Hard" — the same tier
    the candidate picked for the session), and returns a structured coding
    problem dict: {title, description, language, starter_code, difficulty}

    difficulty_level is a HARD constraint passed straight from the session
    config, not inferred from the summary text. Previously this function only
    ever received a vibes-based summary and was told to infer confidence from
    it, which meant Playground's chosen difficulty had no real effect on the
    coding challenge — the model defaulted toward "give something meaty"
    regardless of tier. This argument closes that gap.

    prior_problems: list of {"title": ..., "description": ...} dicts for every
    problem already generated this session, so Groq never regenerates the same
    (or a trivially reworded) problem — this is the actual fix for the
    duplicate-problem bug, where the AI ended up serving the identical sliding
    window problem twice in one session and then had no clean way to recover.

    Raises on failure (bad JSON, API error) — caller (gemini.py) is
    responsible for deciding what to do if problem generation fails
    (e.g. tell the candidate something went wrong and skip the coding round).
    """
    user_content = (
        f"DIFFICULTY LEVEL (hard constraint): {difficulty_level}\n"
        f"Conversation summary: {conversation_summary}"
    )
    if prior_problems:
        prior_list = "\n".join(
            f"- \"{p['title']}\": {p['description']}" for p in prior_problems
        )
        user_content += (
            f"\n\nPROBLEMS ALREADY GIVEN THIS SESSION (do not repeat these, or anything "
            f"functionally equivalent, even if the topic is the same):\n{prior_list}"
        )

    completion = _groq_client.chat.completions.create(
        model=GROQ_MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ],
        response_format={"type": "json_object"},
                # Higher than grading so problems vary between sessions.
temperature=0.8,
        max_completion_tokens=1200,
        reasoning_effort="low",
    )
    raw = completion.choices[0].message.content
    return json.loads(raw)


if __name__ == "__main__":
    # Quick smoke test — run this file directly to sanity-check the import
    # works and a single call succeeds, without running the full test suite.
    test = generate_coding_problem(
        "Candidate is a Python backend developer, seemed confident about FastAPI routing.",
        difficulty_level="Beginner",
    )
    print(json.dumps(test, indent=2))
    # Second call, simulating a repeat request on the same topic — should come
    # back genuinely different from the first, not a reworded duplicate.
    test2 = generate_coding_problem(
        "Candidate wants another problem on the same topic.",
        difficulty_level="Beginner",
        prior_problems=[{"title": test["title"], "description": test["description"]}],
    )
    print(json.dumps(test2, indent=2))