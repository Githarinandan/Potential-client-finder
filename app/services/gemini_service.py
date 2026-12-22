"""Reusable Gemini service built on the official `google-genai` SDK (generate_content API).

* Model and key come from environment variables (GEMINI_MODEL / GEMINI_API_KEY).
* Retries with exponential backoff on rate limits (429) and transient 5xx errors.
* Structured output via Pydantic `response_schema`.
* Manual function-calling support (automatic execution is disabled on purpose so the
  Python backend validates and executes every call against an allowlist).
"""
import json, logging, random, time
from typing import Type, TypeVar
from pydantic import BaseModel
from app.config import settings

log = logging.getLogger("leadscout.gemini")
T = TypeVar("T", bound=BaseModel)


class GeminiError(RuntimeError):
    pass


class GeminiNotConfigured(GeminiError):
    pass


_client = None


def get_client():
    global _client
    missing = [n for n, v in (("GEMINI_API_KEY", settings.gemini_api_key), ("GEMINI_MODEL", settings.gemini_model)) if not v]
    if missing:
        raise GeminiNotConfigured(f"Missing configuration: {', '.join(missing)}. Set it in your .env file.")
    if _client is None:
        from google import genai
        _client = genai.Client(api_key=settings.gemini_api_key)
    return _client


def reset_client():
    global _client
    _client = None


def _retryable(exc: Exception) -> bool:
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    if code in (408, 429, 500, 502, 503, 504):
        return True
    return any(s in str(exc).upper() for s in ("RESOURCE_EXHAUSTED", "UNAVAILABLE", "DEADLINE", "TIMEOUT"))


def _call(fn, retries: int = 4, base_delay: float = 1.5):
    for attempt in range(retries + 1):
        try:
            return fn()
        except GeminiError:
            raise
        except Exception as exc:  # SDK raises google.genai.errors.APIError subclasses
            if attempt < retries and _retryable(exc):
                delay = base_delay * (2 ** attempt) + random.uniform(0, 0.5)
                log.warning("Gemini transient error (%s); retry %d in %.1fs", type(exc).__name__, attempt + 1, delay)
                time.sleep(delay)
                continue
            msg = str(exc)
            if settings.gemini_api_key:
                msg = msg.replace(settings.gemini_api_key, "***")
            raise GeminiError(f"Gemini request failed: {msg[:400]}") from exc


def generate_text(prompt: str, system: str | None = None, temperature: float = 0.6) -> str:
    from google.genai import types
    client = get_client()
    resp = _call(lambda: client.models.generate_content(
        model=settings.gemini_model, contents=prompt,
        config=types.GenerateContentConfig(system_instruction=system, temperature=temperature)))
    text = (resp.text or "").strip()
    if not text:
        raise GeminiError("Gemini returned an empty response.")
    return text


def parse_structured(raw_text: str, schema: Type[T]) -> T:
    """Parse model JSON (tolerates code fences) and validate it with Pydantic."""
    t = (raw_text or "").strip()
    if t.startswith("```"):
        t = t.strip("`")
        t = t[4:] if t.lower().startswith("json") else t
    try:
        return schema.model_validate_json(t.strip())
    except Exception as exc:
        raise GeminiError(f"Model returned invalid structured output: {exc}") from exc


def generate_structured(prompt: str, schema: Type[T], system: str | None = None, temperature: float = 0.1) -> T:
    from google.genai import types
    client = get_client()
    resp = _call(lambda: client.models.generate_content(
        model=settings.gemini_model, contents=prompt,
        config=types.GenerateContentConfig(system_instruction=system, temperature=temperature,
                                           response_mime_type="application/json", response_schema=schema)))
    parsed = getattr(resp, "parsed", None)
    if isinstance(parsed, schema):
        return parsed
    return parse_structured(resp.text or "", schema)


def _json_type(t: str) -> str:
    return {"string": "STRING", "integer": "INTEGER", "number": "NUMBER", "boolean": "BOOLEAN"}.get(t, "STRING")


def build_tool(declarations: list[dict]):
    """declarations: [{name, description, parameters: {pname: {type, description}}, required: [..]}]"""
    from google.genai import types
    fds = []
    for d in declarations:
        props = {k: types.Schema(type=_json_type(v.get("type", "string")), description=v.get("description", ""))
                 for k, v in d.get("parameters", {}).items()}
        fds.append(types.FunctionDeclaration(
            name=d["name"], description=d["description"],
            parameters=types.Schema(type="OBJECT", properties=props, required=d.get("required", []))))
    return types.Tool(function_declarations=fds)


def generate_with_tools(contents: list, tool, system: str, temperature: float = 0.2):
    """One model turn with manual function calling. Returns the raw SDK response."""
    from google.genai import types
    client = get_client()
    return _call(lambda: client.models.generate_content(
        model=settings.gemini_model, contents=contents,
        config=types.GenerateContentConfig(
            system_instruction=system, tools=[tool], temperature=temperature,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True))))


def extract_function_calls(resp) -> list[tuple[str, dict]]:
    calls = []
    for cand in (getattr(resp, "candidates", None) or [])[:1]:
        for part in (getattr(cand.content, "parts", None) or []):
            fc = getattr(part, "function_call", None)
            if fc and fc.name:
                calls.append((fc.name, dict(fc.args or {})))
    return calls


def model_content(resp):
    """The model's content object (kept verbatim in history so thought signatures are preserved)."""
    return resp.candidates[0].content


def function_response_content(results: list[tuple[str, dict]]):
    from google.genai import types
    return types.Content(role="user", parts=[
        types.Part.from_function_response(name=n, response={"result": r}) for n, r in results])


def user_content(text: str):
    from google.genai import types
    return types.Content(role="user", parts=[types.Part.from_text(text=text)])


def safe_json(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, default=str)
