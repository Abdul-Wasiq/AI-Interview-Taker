"""
feedback_generator.py

Standalone module that grades a completed interview transcript and returns
structured, red/yellow/green feedback per question plus category scores.
Kept separate from gemini.py on purpose: this is a distinct Groq-backed
capability (own API key, own quota, own iteration cycle), not something
that should live inside the live-interview file — same reasoning as why
Problem_Task.py is its own module rather than being folded into gemini.py.

Uses a SEPARATE Groq API key from Problem_Task.py (GROQ_FEEDBACK_API_KEY,
not GROQ_API_KEY) — deliberately isolated so feedback generation and
problem generation never share a quota or rate limit, and their usage/cost
is visible independently in Groq's dashboard.

Usage from gemini.py:
    from feedback_generator import generate_feedback

    feedback = generate_feedback(
        transcript_log,       # the same list of (speaker, text) tuples gemini.py already builds
        mode,                 # "real" or "playground" — determines category structure
        language, role, difficulty_level,
    )
"""

import os
import json
from groq import Groq
from dotenv import load_dotenv

load_dotenv()

_feedback_client = Groq(api_key=os.getenv("GROQ_FEEDBACK_API_KEY"))
FEEDBACK_MODEL = "openai/gpt-oss-120b"


def _format_transcript_for_grading(transcript_log: list) -> str:
    """Turns the flat [(speaker, text), ...] log into a numbered, readable
    transcript, marking code submissions distinctly so the grading prompt
    can tell at a glance which entries need the code rubric."""
    lines = []
    turn_num = 1
    for speaker, text in transcript_log:
        if speaker == "interviewer":
            lines.append(f"{turn_num}. INTERVIEWER: {text}")
        elif speaker == "candidate_code":
            lines.append(f"{turn_num}. CANDIDATE SUBMITTED CODE:\n```\n{text}\n```")
        else:
            lines.append(f"{turn_num}. CANDIDATE: {text}")
        turn_num += 1
    return "\n".join(lines)


FEEDBACK_SYSTEM_PROMPT = """You are grading a completed mock technical interview transcript.

DO THIS IN TWO PASSES, IN ORDER — do not skip straight to grading individual lines:

PASS 1 — READ THE WHOLE TRANSCRIPT FIRST, THEN IDENTIFY REAL TOPICS:
Read the entire transcript start to finish before judging anything. Identify the distinct TOPICS
genuinely covered (e.g. "JWT", "Sliding Window", "REST API Design") — not a mechanical list of every
literal question asked. A single topic may span several back-and-forth turns, clarifying questions,
a coding challenge, reconnects, or the interviewer rephrasing itself — treat all of that as ONE topic
to judge as a whole, not separate isolated items.

While identifying topics, also notice things a purely line-by-line reading would miss:
- If the interviewer's own flow was confusing, glitchy, or shifted mid-topic (e.g. it asked for one
  thing, the candidate answered something adjacent, and the interviewer moved on without circling
  back) - judge the candidate on what they were ACTUALLY able to demonstrate, not against a version
  of the question that never got a clean chance to land.
- If a coding challenge was clearly duplicated or repeated due to a system glitch (the interviewer
  apologizing for a "technical issue", "glitch", or serving what is obviously the same problem again),
  do NOT penalize the candidate for that repeat attempt as if it were a fresh failure. Either merge it
  with their first attempt on that topic, or exclude the duplicate attempt from scoring entirely -
  use judgment based on what's fair, and never count a system-caused repeat as a candidate mistake.
- A brief self-introduction / warm-up ("tell me about yourself") is usually not worth scoring like a
  technical topic - you may include it as a topic with a score if it was substantial and the mode
  calls for it (see CATEGORY STRUCTURE), but do not force a harsh technical-style score onto small talk.

PASS 2 — GRADE EACH IDENTIFIED TOPIC HOLISTICALLY:
For each topic, look at everything the candidate said and did about it (all their turns, any code
submitted, any clarifying back-and-forth) and form ONE overall judgment - not a separate verdict per
individual line. Use the right rubric for what was actually being assessed in that topic:

1. TECHNICAL / THEORY UNDERSTANDING: factual correctness and completeness, calibrated to the stated
   DIFFICULTY LEVEL:
   - Beginner: judge against textbook/fundamental understanding. Don't penalize for missing advanced
     nuance a beginner wouldn't be expected to know.
   - Intermediate: judge against real-world, working-engineer understanding, including common edge cases.
   - Hard: judge with staff-engineer rigor - incomplete or imprecise answers should not get green.

2. CODE WRITTEN for that topic: correctness, obvious edge cases, and reasonable approach for the
   difficulty level. If multiple attempts exist for the same topic due to a repeat/duplicate (see
   Pass 1), judge based on their best real attempt, not the discarded duplicate.

3. BEHAVIORAL / INTRO / PROJECT CONTENT: there is no single "correct" answer. Grade on:
   - Specificity: a real, concrete example vs. a generic/rehearsed-sounding non-answer.
   - Structure: for project questions, did they cover the problem, their role, the tech, the outcome?
   - Self-awareness: for things like strengths/weaknesses, is it genuine and paired with what they're
     doing about it, rather than a deflection (e.g. "I'm a perfectionist").

VERDICT DEFINITIONS (one per topic, reflecting the whole topic, not a single line):
- "red": wrong, or reveals a fundamental misunderstanding / a generic non-answer with no real content.
- "yellow": right general idea but incomplete, imprecise, missing an important nuance.
- "green": correct and reasonably complete for the stated difficulty level, or a specific,
  well-structured behavioral/project answer.

CATEGORY STRUCTURE — you will be told which of these two to use for grouping the topics you found:
- "fixed_phases": map each topic you identified into whichever of these it best fits: "Fundamentals",
  "Extended Technical", "System Design", "Behavioral". Only include phases that actually appear.
- "topic_based": there are no fixed phases (open-ended practice session) - just use the topic names
  you identified directly as the categories.

Each category gets a score from 0-100 reflecting overall quality across everything in that category
(weigh it holistically - do not mechanically average red=0/yellow=50/green=100; use real judgment
about severity, how many topics were involved, and anything from Pass 1 that affects fairness).

Respond ONLY with a JSON object in exactly this shape, no other text:
{
  "categories": [
    {"name": "...", "score": 0-100, "summary": "one sentence on how they did in this category"}
  ],
  "questions": [
    {
      "category": "must match one of the category names above",
      "question": "short description of the TOPIC as a whole (not one isolated line), e.g. 'JWT verification and signing'",
      "verdict": "red" | "yellow" | "green",
      "what_they_said": "brief summary of what they demonstrated across the whole topic, not a single quote",
      "correct_answer": "the accurate answer or what a strong overall showing would have included, explained clearly",
      "why": "specifically what was missing, wrong, or weak across the topic - empty string if verdict is green"
    }
  ]
}

If the transcript is too short or empty to grade meaningfully (e.g. the candidate left almost
immediately), respond with: {"categories": [], "questions": [], "insufficient_data": true}
"""


def generate_feedback(transcript_log: list, mode: str, language: str, role: str, difficulty_level: str) -> dict:
    """
    Sends the completed transcript to Groq (on the SEPARATE feedback API key)
    and returns structured category scores + per-question verdicts.
    Raises on failure — caller (gemini.py) is responsible for deciding how to
    degrade gracefully (e.g. send an error state to the frontend instead of
    crashing session teardown).
    """
        # Fewer than two entries means there is no exchange to grade.
if not transcript_log or len(transcript_log) < 2:
        return {"categories": [], "questions": [], "insufficient_data": True}

        # Real interviews group by phase; Playground groups by topic.
category_structure = "fixed_phases" if mode != "playground" else "topic_based"
    transcript_text = _format_transcript_for_grading(transcript_log)

    user_content = (
        f"CANDIDATE LANGUAGE: {language}\n"
        f"CANDIDATE ROLE: {role}\n"
        f"DIFFICULTY LEVEL: {difficulty_level}\n"
        f"CATEGORY STRUCTURE TO USE: {category_structure}\n\n"
        f"FULL TRANSCRIPT:\n{transcript_text}"
    )

    completion = _feedback_client.chat.completions.create(
        model=FEEDBACK_MODEL,
        messages=[
            {"role": "system", "content": FEEDBACK_SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ],
        response_format={"type": "json_object"},
        temperature=0.3,  # grading should be consistent, not creative
        max_completion_tokens=4000,
    )
    return json.loads(completion.choices[0].message.content)


if __name__ == "__main__":
    # Quick smoke test — run this file directly to sanity-check the import
    # and a single grading call work, without needing a real session.
    fake_transcript = [
        ("interviewer", "Can you explain the difference between a stack and a queue?"),
        ("candidate", "A stack is LIFO, last in first out, like a stack of plates. A queue is FIFO."),
        ("interviewer", "What's the time complexity of binary search?"),
        ("candidate", "I think it's O(n)? Not totally sure."),
    ]
    result = generate_feedback(fake_transcript, "playground", "python", "backend", "Intermediate")
    print(json.dumps(result, indent=2))