import ast
import json
import re
import os
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from groq import Groq
from pydantic import BaseModel

load_dotenv()

# --- CORS ---
# Allowed: localhost (any port), *.vercel.app, *.onrender.com,
# plus any exact origins listed in ALLOWED_ORIGINS (comma-separated, e.g. "https://myreviewer.com").
_ORIGIN_REGEX = (
    r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$"
    r"|^https://[a-z0-9-]+\.vercel\.app$"
    r"|^https://[a-z0-9-]+\.onrender\.com$"
)
_EXTRA_ORIGINS = [o.strip().rstrip("/") for o in os.environ.get("ALLOWED_ORIGINS", "").split(",") if o.strip()]


def _is_allowed_origin(origin: str) -> bool:
    if not origin:
        return False
    return origin in _EXTRA_ORIGINS or re.match(_ORIGIN_REGEX, origin) is not None


def _cors_headers_for_origin(origin: str) -> dict:
    if not _is_allowed_origin(origin):
        return {}
    return {
        "Access-Control-Allow-Origin": origin,
        "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
        "Access-Control-Allow-Headers": "Content-Type, Authorization",
        "Access-Control-Max-Age": "86400",
        "Vary": "Origin",
    }


app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=_EXTRA_ORIGINS,
    allow_origin_regex=_ORIGIN_REGEX,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Run first (added last): handle OPTIONS before any other middleware or routing.
class OptionsPreflightMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope.get("method") == "OPTIONS":
            origin = ""
            for name, value in scope.get("headers", []):
                if name == b"origin":
                    origin = value.decode("latin-1")
                    break
            headers = _cors_headers_for_origin(origin)
            headers_list = [(k.encode(), v.encode()) for k, v in headers.items()]
            await send({"type": "http.response.start", "status": 200, "headers": headers_list})
            await send({"type": "http.response.body", "body": b""})
            return
        await self.app(scope, receive, send)


app.add_middleware(OptionsPreflightMiddleware)

# --- Constants ---
GROQ_API_KEY_ENV = "GROQ_API_KEY"
# Model is configurable so it can be swapped (or compared in eval/) without a code change.
# Default: openai/gpt-oss-20b (Groq retired llama-3.1-8b-instant on 2026-08-16).
MODEL = os.environ.get("GROQ_MODEL", "openai/gpt-oss-20b")
MAX_TOKENS_REVIEW = 4096
MAX_TOKENS_CHAT = 1024
CODE_LIMIT_REVIEW = 8000
CODE_LIMIT_CHAT = 4000
MAX_CHAT_HISTORY = 10  # last N messages sent to the model (user + assistant)

# In-memory chat history per session_id. Key: session_id, Value: list of {"role": "user"|"assistant", "content": str}
_chat_history: dict[str, list[dict]] = {}


# --- Request models ---
class ReviewRequest(BaseModel):
    code: str
    language: Optional[str] = None


class ChatRequest(BaseModel):
    session_id: str
    message: str
    code: Optional[str] = None


class RefactorRequest(BaseModel):
    code: str
    language: Optional[str] = None


# --- Helpers ---
def _detect_language(code: str) -> str:
    """Guess language from code when user does not select one. Returns a short label for the prompt."""
    s = (code or "")[:4000].strip()
    if not s:
        return "unknown"
    s_lower = s.lower()
    # Order matters: more specific first
    if "<?php" in s or "$_" in s and ("echo " in s_lower or "function " in s_lower):
        return "php"
    if "#include" in s or "int main(" in s or "void main(" in s or "printf(" in s or "cout " in s or "std::" in s:
        return "c/c++"
    if "package main" in s_lower or "func " in s_lower and "import (" in s_lower:
        return "go"
    if "fn " in s_lower or "fn main" in s_lower or "let mut " in s_lower or "impl " in s_lower:
        return "rust"
    if "public class " in s_lower or "private " in s_lower and "void " in s_lower or "System.out" in s or "import java." in s_lower:
        return "java"
    if "def " in s_lower or "import " in s_lower or "from " in s_lower or "print(" in s_lower or "if __name__" in s_lower or "lambda " in s_lower or "try:" in s or "except:" in s:
        return "python"
    if "function " in s_lower or "=>" in s or "const " in s_lower or "let " in s_lower or "var " in s_lower or "console.log" in s_lower or "import " in s_lower or "export " in s_lower or "async " in s_lower:
        return "javascript"
    if "def " in s_lower and ("end" in s_lower or "puts " in s_lower):
        return "ruby"
    return "unknown"


def _get_api_key() -> Optional[str]:
    return os.environ.get(GROQ_API_KEY_ENV) or None


def _call_groq(
    api_key: str, messages: list[dict], max_tokens: int, json_mode: bool = False
) -> tuple[Optional[str], Optional[str]]:
    """Call Groq API. Returns (content, None) on success or (None, error_message) on failure."""
    client = Groq(api_key=api_key)
    kwargs = dict(
        model=MODEL,
        messages=messages,
        max_tokens=max_tokens,
        temperature=0,  # same input → same output (reproducible reviews)
        reasoning_effort="low",  # gpt-oss is a reasoning model; keep thinking short so it does not eat max_tokens
    )
    # JSON mode makes Groq validate the output, but it can still fail with
    # "json_validate_failed" (seen in eval/: about 1 in 40 reviews). So: try JSON mode twice,
    # then once without it; our own parser and _default_report() handle anything left over.
    attempts = [True, True, False] if json_mode else [False]
    last_error = "unknown error"
    for use_json in attempts:
        try:
            completion = client.chat.completions.create(
                **kwargs, **({"response_format": {"type": "json_object"}} if use_json else {})
            )
            content = (completion.choices[0].message.content or "").strip()
            return (content, None)
        except Exception as e:
            last_error = str(e)
            retryable = "json_validate_failed" in last_error or "response_format" in last_error
            if not (use_json and retryable):
                break
    return (None, last_error)


def _default_report(language: str, raw_fallback: str = "") -> dict:
    """Report shape the frontend expects when we have no AI result."""
    return {
        "health_score": 0,
        "summary": {
            "critical": 0,
            "high": 0,
            "medium": 0,
            "low": 0,
            "by_category": {"bugs": 0, "security": 0, "performance": 0, "style": 0},
        },
        "context": {"language": language or "unknown", "purpose": "N/A"},
        "issues": [
            {
                "severity": "info",
                "category": "style",
                "description": raw_fallback or "No review generated.",
                "suggestion": "Try again or check your API key.",
            }
        ],
        "refactored_code": None,
    }


def _check_python_syntax(code: str) -> Optional[dict]:
    """If code has a Python syntax error, return an issue dict with traceback-style output; else return None."""
    try:
        ast.parse(code)
        return None
    except SyntaxError as e:
        msg = e.msg or "invalid syntax"
        line = e.lineno or 0
        line_content = (e.text or "").rstrip("\n").strip()
        if line and line_content:
            description = f"  Line {line}\n    {line_content}\nSyntaxError: {msg}"
        elif line:
            description = f"  Line {line}\nSyntaxError: {msg}"
        else:
            description = f"SyntaxError: {msg}"
        return {
            "severity": "critical",
            "category": "bug",
            "line": line or None,
            "description": description,
            "suggestion": "Fix the syntax so the code can be parsed (e.g. check missing quotes, colons, or keywords like 'for', 'in').",
        }


def _parse_review_response(raw: str, lang: str) -> dict:
    """Strip optional markdown fence, parse JSON, fill missing keys. Raises on parse error."""
    if raw.startswith("```"):
        raw = raw.split("```", 2)[1]
        if raw.startswith("json"):
            raw = raw[4:]
        raw = raw.strip()
    report = json.loads(raw)
    report.setdefault("health_score", 70)
    report.setdefault("summary", _default_report(lang)["summary"])
    report.setdefault("context", {"language": lang, "purpose": "N/A"})
    report.setdefault("issues", [])
    report.setdefault("refactored_code", None)
    return report


_SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
_CATEGORY_ALIASES = {"bugs": "bug", "perf": "performance", "sec": "security"}


def _normalize_report(report: dict, lang: str) -> dict:
    """Make the model output consistent: clean issues, sort by severity, recount the summary."""
    issues = []
    for raw in report.get("issues") or []:
        if not isinstance(raw, dict):
            continue
        sev = str(raw.get("severity") or "info").lower()
        if sev not in _SEVERITY_ORDER:
            sev = "info"
        cat = str(raw.get("category") or "style").lower()
        cat = _CATEGORY_ALIASES.get(cat, cat)
        if cat not in ("bug", "security", "performance", "style"):
            cat = "style"
        line = raw.get("line")
        try:
            line = int(line) if line not in (None, "", "null") else None
        except (TypeError, ValueError):
            line = None
        issues.append({
            "severity": sev,
            "category": cat,
            "title": (raw.get("title") or raw.get("type") or "").strip() or "Issue",
            "line": line,
            "description": (raw.get("description") or "").strip(),
            "suggestion": (raw.get("suggestion") or "").strip(),
            "code_snippet": raw.get("code_snippet") or None,
            "fix_code": raw.get("fix_code") or None,
        })
    issues.sort(key=lambda i: (_SEVERITY_ORDER[i["severity"]], i["line"] or 0))

    summary = {"critical": 0, "high": 0, "medium": 0, "low": 0,
               "by_category": {"bugs": 0, "security": 0, "performance": 0, "style": 0}}
    for i in issues:
        if i["severity"] in summary:
            summary[i["severity"]] += 1
        summary["by_category"]["bugs" if i["category"] == "bug" else i["category"]] += 1

    try:
        score = int(report.get("health_score"))
    except (TypeError, ValueError):
        score = 70
    score = max(0, min(100, score))

    context = report.get("context") if isinstance(report.get("context"), dict) else {}
    context.setdefault("language", lang)
    context.setdefault("purpose", "N/A")

    refactored = report.get("refactored_code")
    if not isinstance(refactored, str) or not refactored.strip() or refactored.strip().lower() == "null":
        refactored = None

    return {
        "health_score": score,
        "verdict": (report.get("verdict") or "").strip(),
        "summary": summary,
        "context": context,
        "issues": issues,
        "refactored_code": refactored,
    }


def _number_lines(code: str) -> str:
    return "\n".join(f"{n:>4} | {line}" for n, line in enumerate(code.split("\n"), 1))


# --- Routes ---
@app.get("/")
def root():
    return {"message": "CodeReview AI API"}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/api/review")
def review(body: ReviewRequest):
    if not (body.code or "").strip():
        return {"success": False, "error": "Missing code"}

    api_key = _get_api_key()
    if not api_key:
        return {"success": False, "error": f"{GROQ_API_KEY_ENV} not set in .env"}

    code = body.code.rstrip()[:CODE_LIMIT_REVIEW]
    lang = (body.language or "").strip() or _detect_language(code)

    system_prompt = """You are a senior code reviewer. Review the code for real problems in four areas: bugs, security, performance, style.

Respond with ONE JSON object only (no markdown, no text around it), exactly this shape:
{
  "health_score": <integer 0-100; 90+ clean, 70-89 minor issues, 40-69 real problems, below 40 dangerous or broken>,
  "verdict": "<one or two plain sentences: what the code does and the most important thing to fix>",
  "context": { "language": "<language>", "purpose": "<what the code does, a few words>" },
  "issues": [
    {
      "severity": "critical|high|medium|low",
      "category": "bug|security|performance|style",
      "title": "<short name of the problem, max 8 words, e.g. 'SQL injection in get_user'>",
      "line": <line number from the numbered code, or null>,
      "description": "<what is wrong and why it matters, 1-2 sentences>",
      "suggestion": "<exactly what to change, 1-2 sentences>",
      "code_snippet": "<the offending line(s) copied from the code, without line numbers>",
      "fix_code": "<the corrected line(s), or null>"
    }
  ],
  "refactored_code": "<the full improved code with every issue fixed, same behaviour, or null if no change is needed>"
}

Rules:
- The code is shown with line numbers ("  12 | ..."). Use those numbers for "line". Never include the numbers in code_snippet, fix_code or refactored_code.
- Report each real problem once. Most important first. At most 8 issues. Do not invent problems; if the code is fine, return an empty issues list.
- critical = exploitable security hole or crash on normal input; high = wrong results or likely failure; medium = edge cases, resource leaks, slow code; low = readability and style.
- Be specific to THIS code. No generic advice."""

    user_prompt = f"Language: {lang}\n\nCode (with line numbers):\n```\n{_number_lines(code)}\n```"

    content, err = _call_groq(
        api_key,
        [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        MAX_TOKENS_REVIEW,
        json_mode=True,
    )
    if err:
        return {"success": False, "error": err}

    try:
        report = _normalize_report(_parse_review_response(content, lang), lang)
    except (json.JSONDecodeError, AttributeError):
        return {"success": True, "report": _default_report(lang, raw_fallback=content[:500] if content else "")}

    if "python" in lang.lower():
        syntax_issue = _check_python_syntax(code)
        if syntax_issue:
            syntax_issue["title"] = "Syntax error"
            report["issues"].insert(0, syntax_issue)
            report["summary"]["critical"] += 1
            report["summary"]["by_category"]["bugs"] += 1
            report["health_score"] = min(report["health_score"], 50)
    return {"success": True, "report": report}


@app.post("/api/refactor")
def refactor(body: ReviewRequest):
    """Refactor code only. Returns improved code without full review."""
    if not (body.code or "").strip():
        return {"success": False, "error": "Missing code"}

    api_key = _get_api_key()
    if not api_key:
        return {"success": False, "error": f"{GROQ_API_KEY_ENV} not set in .env"}

    code = body.code.strip()[:CODE_LIMIT_REVIEW]
    lang = (body.language or "").strip() or _detect_language(code)

    system_prompt = """You are a code refactoring assistant. Given code, return a JSON object only (no markdown, no extra text) with this exact shape:
{"refactored_code": "<the improved/refactored code as a single string>"}
Improve the code: fix issues, clarify names, simplify logic, follow best practices. Keep the same behavior. Escape newlines in the string as \\n and quotes as \\" so the JSON is valid."""

    user_prompt = f"Language: {lang}\n\nCode:\n```\n{code}\n```"

    content, err = _call_groq(
        api_key,
        [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        MAX_TOKENS_REVIEW,
    )
    if err:
        return {"success": False, "error": err}

    try:
        if content.startswith("```"):
            content = content.split("```", 2)[1]
            if content.startswith("json"):
                content = content[4:]
            content = content.strip()
        out = json.loads(content)
        refactored = out.get("refactored_code") or ""
        return {"success": True, "refactored_code": refactored}
    except json.JSONDecodeError:
        return {"success": False, "error": "Could not parse refactored code from model."}


@app.post("/api/chat")
def chat(body: ChatRequest):
    if not (body.message or "").strip():
        return {"success": False, "error": "Missing message"}

    api_key = _get_api_key()
    if not api_key:
        return {"success": False, "error": f"{GROQ_API_KEY_ENV} not set in .env"}

    message = body.message.strip()
    code = (body.code or "").strip()[:CODE_LIMIT_CHAT]

    system_prompt = "You are a helpful code review assistant. Answer the user's question concisely. If they shared code context, use it to give relevant advice. Remember the conversation so far."
    user_parts = [f"User: {message}"]
    if code:
        user_parts.append(f"Code context:\n```\n{code}\n```")
    user_prompt = "\n\n".join(user_parts)

    # Load and update history for this session
    history = _chat_history.get(body.session_id, [])
    history.append({"role": "user", "content": user_prompt})
    # Send system + last N messages so the model has conversation context
    messages_for_api = [
        {"role": "system", "content": system_prompt},
        *history[-MAX_CHAT_HISTORY:],
    ]

    content, err = _call_groq(api_key, messages_for_api, MAX_TOKENS_CHAT)
    if err:
        return {"success": False, "error": err}

    # Append assistant reply and trim history
    history.append({"role": "assistant", "content": content or ""})
    _chat_history[body.session_id] = history[-MAX_CHAT_HISTORY:]

    return {"success": True, "response": content or ""}


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run(app, host="0.0.0.0", port=port)
