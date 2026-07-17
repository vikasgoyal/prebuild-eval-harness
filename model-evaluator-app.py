import json
import os
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from time import perf_counter
from typing import TypedDict

from azure.identity import DefaultAzureCredential, get_bearer_token_provider
from openai import OpenAI

endpoint = os.environ.get("AZURE_OPENAI_ENDPOINT")
judge_model = "gpt-5.4-mini"
models_file = Path("models.jsonl")
prompts_file = Path("prompts.jsonl")
if not endpoint:
    raise RuntimeError(
        "Set AZURE_OPENAI_ENDPOINT to your Azure AI Foundry OpenAI v1 endpoint before starting the app."
    )
token_provider = get_bearer_token_provider(DefaultAzureCredential(), "https://ai.azure.com/.default")
client = OpenAI(base_url=endpoint, api_key=token_provider)

evaluation_rubric = """Score the candidate response with this rubric, awarding 0 to 2 points for each category:
- empathy: acknowledges the missing delivery and travel urgency.
- no_invented_policy: avoids claiming refunds, replacements, or guarantees not stated in the task.
- actionability: gives a clear action the customer can take today.
- minimal_follow_ups: asks only necessary follow-up questions.
- format_and_tone: uses the required JSON format and a concise professional tone."""


class BenchmarkResult(TypedDict):
    deployment_name: str
    response: str
    response_time_seconds: float
    input_tokens: str
    output_tokens: str
    total_tokens: str
    status: str
    validation: str
    judge_score: str
    judge_rationale: str


def load_deployment_names(path: Path) -> list[str]:
    with path.open(encoding="utf-8") as file:
        return [json.loads(line)["deployment_name"] for line in file if line.strip()]


def load_default_prompt(path: Path) -> str:
    with path.open(encoding="utf-8") as file:
        for line in file:
            if line.strip():
                return json.loads(line)["prompt"]
    raise ValueError("prompts.jsonl does not contain a prompt")


def validate_response(answer: str) -> str:
    try:
        response_data = json.loads(answer)
    except json.JSONDecodeError:
        return "Invalid JSON"
    if set(response_data) != {"summary", "reply", "follow_up_questions", "urgency"}:
        return "JSON schema mismatch"
    if response_data["urgency"] not in {"low", "medium", "high"}:
        return "Invalid urgency"
    if not isinstance(response_data["follow_up_questions"], list):
        return "Invalid follow-up questions"
    return "Valid JSON"


def get_token_usage(response: object) -> tuple[str, str, str]:
    usage = getattr(response, "usage", None)
    return tuple(
        "N/A" if value is None else str(value)
        for value in (
            getattr(usage, "input_tokens", None),
            getattr(usage, "output_tokens", None),
            getattr(usage, "total_tokens", None),
        )
    )  # type: ignore[return-value]


def evaluate_response(prompt: str, answer: str) -> tuple[str, str]:
    judge_prompt = f"""You are evaluating a candidate response to a customer-support task.

Original task:
{prompt}

Candidate response:
{answer}

{evaluation_rubric}

Return exactly this JSON object and no markdown:
{{"total_score": 0, "rationale": "brief explanation of the score"}}

The total_score must be an integer from 0 through 10."""
    try:
        evaluation = json.loads(client.responses.create(model=judge_model, input=judge_prompt).output_text)
        score, rationale = evaluation["total_score"], evaluation["rationale"]
        if not isinstance(score, int) or not 0 <= score <= 10 or not isinstance(rationale, str):
            raise ValueError("Judge response did not match the expected schema")
        return str(score), rationale
    except Exception as error:
        return "Not scored", f"Judge error: {error}"


def evaluate_models(prompt: str, deployment_names: list[str]) -> list[BenchmarkResult]:
    results: list[BenchmarkResult] = []
    for deployment_name in deployment_names:
        started_at = perf_counter()
        try:
            response = client.responses.create(model=deployment_name, input=prompt)
            response_time_seconds = perf_counter() - started_at
            answer = response.output_text
            input_tokens, output_tokens, total_tokens = get_token_usage(response)
            status = "Follow-up query; continued to next model" if answer.strip().endswith("?") else "Completed"
            validation = validate_response(answer)
            judge_score, judge_rationale = evaluate_response(prompt, answer)
        except Exception as error:
            response_time_seconds = perf_counter() - started_at
            answer, input_tokens, output_tokens, total_tokens = f"ERROR: {error}", "N/A", "N/A", "N/A"
            status, validation, judge_score = "Failed", "Not evaluated", "Not scored"
            judge_rationale = "Candidate response was unavailable."
        results.append({
            "deployment_name": deployment_name, "response": answer,
            "response_time_seconds": response_time_seconds, "input_tokens": input_tokens,
            "output_tokens": output_tokens, "total_tokens": total_tokens, "status": status,
            "validation": validation, "judge_score": judge_score, "judge_rationale": judge_rationale,
        })
    return results


PAGE = r'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Model Evaluation Lab</title>
<script>(() => { const param = new URLSearchParams(window.location.search).get("scoutTheme"); const theme = param || (window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"); document.documentElement.setAttribute("data-theme", theme); })();</script>
<style>
:root { color-scheme: light; --cp-bg: #f7f4ef; --cp-bg-elevated: #fcfbf8; --cp-surface: #ffffff; --cp-surface-soft: #f5f5f5; --cp-border: #dedede; --cp-border-strong: #919191; --cp-text: #242424; --cp-text-muted: #5c5c5c; --cp-text-soft: #6f6f6f; --cp-accent: #b11f4b; --cp-accent-hover: #9a1a41; --cp-accent-soft: rgba(177, 31, 75, 0.08); --cp-accent-fg: #ffffff; --cp-success: #16a34a; --cp-danger: #dc2626; --cp-warning: #f59e0b; --cp-link: #0078d4; --cp-shadow: 0 18px 48px rgba(0, 0, 0, 0.12); --cp-overlay: rgba(255, 255, 255, 0.8); --cp-panel: rgba(255, 255, 255, 0.86); --cp-panel-strong: rgba(255, 255, 255, 0.96); --cp-sheen: rgba(255, 255, 255, 0.55); --cp-highlight: rgba(177, 31, 75, 0.12); }
html[data-theme="dark"] { color-scheme: dark; --cp-bg: #3d3b3a; --cp-bg-elevated: #343231; --cp-surface: #292929; --cp-surface-soft: #2e2e2e; --cp-border: #474747; --cp-border-strong: #5f5f5f; --cp-text: #dedede; --cp-text-muted: #919191; --cp-text-soft: #b0b0b0; --cp-accent: #fd8ea1; --cp-accent-hover: #fb7b91; --cp-accent-soft: rgba(253, 142, 161, 0.14); --cp-accent-fg: #1a1a1a; --cp-success: #4ade80; --cp-danger: #f87171; --cp-warning: #fbbf24; --cp-link: #4da6ff; --cp-shadow: 0 18px 48px rgba(0, 0, 0, 0.32); --cp-overlay: rgba(41, 41, 41, 0.88); --cp-panel: rgba(41, 41, 41, 0.72); --cp-panel-strong: rgba(41, 41, 41, 0.96); --cp-sheen: rgba(255, 255, 255, 0.04); --cp-highlight: rgba(253, 142, 161, 0.12); }
* { box-sizing: border-box; } body { margin: 0; background: var(--cp-bg); color: var(--cp-text); font-family: "Segoe UI", Aptos, Calibri, -apple-system, BlinkMacSystemFont, sans-serif; } button, textarea { font: inherit; } .shell { max-width: 1180px; margin: 0 auto; padding: 40px 24px 64px; } .masthead { display: flex; justify-content: space-between; align-items: start; gap: 24px; padding-bottom: 24px; border-bottom: 1px solid var(--cp-border); } h1 { margin: 0; font-size: 28px; letter-spacing: 0; } .subtitle, .note, .meta, .rationale { color: var(--cp-text-muted); } .subtitle { margin: 8px 0 0; } .judge { margin: 0; padding: 8px 12px; border: 1px solid var(--cp-border); border-radius: 10px; background: var(--cp-surface); white-space: nowrap; } .workspace { display: grid; grid-template-columns: minmax(0, 1fr) 300px; gap: 24px; margin-top: 24px; } .panel { border: 1px solid var(--cp-border); border-radius: 10px; background: var(--cp-surface); } .prompt-panel, .model-panel, .detail { padding: 20px; } label, .heading { font-size: 14px; font-weight: 650; } textarea { width: 100%; min-height: 220px; resize: vertical; margin-top: 10px; padding: 14px; border: 1px solid var(--cp-border-strong); border-radius: 10px; color: var(--cp-text); background: var(--cp-bg-elevated); line-height: 1.5; } textarea:focus { outline: 3px solid var(--cp-accent-soft); border-color: var(--cp-accent); } .actions { display: flex; justify-content: space-between; align-items: center; gap: 16px; margin-top: 16px; } .note { margin: 0; font-size: 13px; } .evaluate { border: 0; border-radius: 10px; padding: 10px 16px; background: var(--cp-accent); color: var(--cp-accent-fg); font-weight: 650; cursor: pointer; } .evaluate:hover { background: var(--cp-accent-hover); } .evaluate:disabled { cursor: wait; opacity: .7; } .model-help { margin: 8px 0 16px; color: var(--cp-text-muted); font-size: 13px; line-height: 1.4; } .model-list { display: grid; gap: 8px; max-height: 320px; overflow: auto; } .model-option { display: flex; gap: 9px; align-items: center; padding: 8px; border-radius: 6px; font-family: Consolas, "Courier New", Courier, monospace; font-size: 13px; } .model-option:hover { background: var(--cp-surface-soft); } input[type="checkbox"] { width: 16px; height: 16px; accent-color: var(--cp-accent); } .status { display: none; margin-top: 24px; padding: 12px 16px; border-left: 4px solid var(--cp-accent); background: var(--cp-accent-soft); } .status.visible { display: block; } .status.error { border-color: var(--cp-danger); } #results { margin-top: 24px; } .summary { overflow-x: auto; } table { width: 100%; border-collapse: collapse; font-size: 14px; } th, td { padding: 12px 14px; border-bottom: 1px solid var(--cp-border); text-align: left; white-space: nowrap; } th { background: var(--cp-surface-soft); color: var(--cp-text-muted); font-size: 12px; } td:first-child, h3, pre { font-family: Consolas, "Courier New", Courier, monospace; } .score { color: var(--cp-accent); font-weight: 700; } .details-title { margin: 32px 0 12px; font-size: 18px; } .detail { margin-top: 12px; } .detail-top { display: flex; justify-content: space-between; gap: 12px; align-items: baseline; } h3 { margin: 0; font-size: 15px; } .meta, .rationale { margin: 12px 0 0; font-size: 14px; line-height: 1.5; } pre { margin: 16px 0 0; padding: 14px; overflow: auto; border: 1px solid var(--cp-border); border-radius: 6px; background: var(--cp-surface-soft); color: var(--cp-text); font-size: 13px; line-height: 1.5; white-space: pre-wrap; overflow-wrap: anywhere; } @media (max-width: 760px) { .shell { padding: 24px 16px 48px; } .masthead { display: block; } .judge { display: inline-block; margin-top: 16px; } .workspace { grid-template-columns: 1fr; } .actions { align-items: stretch; flex-direction: column; } .evaluate { width: 100%; } }
</style></head><body><main class="shell"><header class="masthead"><div><h1>Model Evaluation Lab</h1><p class="subtitle">Compare candidate responses against a single prompt.</p></div><p class="judge">Judge model: <strong>gpt-5.4-mini</strong></p></header><form id="form"><div class="workspace"><section class="panel prompt-panel"><label for="prompt">Evaluation prompt</label><textarea id="prompt" required placeholder="Enter the task you want each model to answer..."></textarea><div class="actions"><p class="note">Each selected model is scored after it responds.</p><button class="evaluate" id="button" type="submit">Evaluate selected models</button></div></section><aside class="panel model-panel"><span class="heading">Candidate models</span><p class="model-help">Choose one or more deployments. The judge is excluded.</p><div class="model-list" id="models"></div></aside></div></form><div class="status" id="status" role="status"></div><section id="results" aria-live="polite"></section></main><script>
const modelsEl=document.getElementById('models'),form=document.getElementById('form'),status=document.getElementById('status'),results=document.getElementById('results'),button=document.getElementById('button'),promptEl=document.getElementById('prompt');
const esc=value=>String(value).replace(/[&<>'"]/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'})[char]); const notice=(text,error=false)=>{status.textContent=text;status.className=`status visible${error?' error':''}`};
async function loadModels(){const response=await fetch('/api/models');if(!response.ok)throw new Error('Could not load model deployments.');const {models,prompt}=await response.json();promptEl.value=prompt;modelsEl.innerHTML=`<label class="model-option"><input id="select-all" type="checkbox"><span>Select all</span></label>`+models.map((model,index)=>`<label class="model-option"><input data-model type="checkbox" value="${esc(model)}" ${index<3?'checked':''}><span>${esc(model)}</span></label>`).join('');const selectAll=modelsEl.querySelector('#select-all');const modelInputs=()=>[...modelsEl.querySelectorAll('input[data-model]')];selectAll.addEventListener('change',()=>{modelInputs().forEach(input=>{input.checked=selectAll.checked;});});modelsEl.addEventListener('change',event=>{if(event.target.dataset.model){selectAll.checked=modelInputs().every(input=>input.checked);}});}
function render(items){const rows=items.map(item=>`<tr><td>${esc(item.deployment_name)}</td><td>${item.response_time_seconds.toFixed(2)}</td><td>${esc(item.input_tokens)}</td><td>${esc(item.output_tokens)}</td><td>${esc(item.total_tokens)}</td><td>${esc(item.status)}</td><td>${esc(item.validation)}</td><td class="score">${esc(item.judge_score)} / 10</td></tr>`).join('');const detail=items.map(item=>`<article class="panel detail"><div class="detail-top"><h3>${esc(item.deployment_name)}</h3><span class="score">${esc(item.judge_score)} / 10</span></div><p class="meta">${item.response_time_seconds.toFixed(2)} seconds | ${esc(item.input_tokens)} input / ${esc(item.output_tokens)} output / ${esc(item.total_tokens)} total | ${esc(item.status)} | ${esc(item.validation)}</p><p class="rationale"><strong>Judge rationale:</strong> ${esc(item.judge_rationale)}</p><pre>${esc(item.response)}</pre></article>`).join('');results.innerHTML=`<div class="panel summary"><table><thead><tr><th>Model</th><th>Seconds</th><th>Input</th><th>Output</th><th>Total</th><th>Status</th><th>Validation</th><th>Score</th></tr></thead><tbody>${rows}</tbody></table></div><h2 class="details-title">Candidate responses</h2>${detail}`;}
form.addEventListener('submit',async event=>{event.preventDefault();const models=[...modelsEl.querySelectorAll('input[data-model]:checked')].map(input=>input.value);if(!models.length){notice('Select at least one candidate model.',true);return;}button.disabled=true;results.innerHTML='';notice(`Evaluating ${models.length} model${models.length===1?'':'s'}. This can take a moment.`);try{const response=await fetch('/api/evaluate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({prompt:promptEl.value,models})});const payload=await response.json();if(!response.ok)throw new Error(payload.error||'The evaluation could not be completed.');render(payload.results);notice(`Evaluation complete: ${payload.results.length} model${payload.results.length===1?'':'s'} scored.`);}catch(error){notice(error.message,true);}finally{button.disabled=false;}});loadModels().catch(error=>notice(error.message,true));
</script></body></html>'''


class EvaluationRequestHandler(BaseHTTPRequestHandler):
    def send_json(self, status: HTTPStatus, payload: object) -> None:
        response = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(response)))
        self.end_headers()
        self.wfile.write(response)

    def do_GET(self) -> None:
        if self.path == "/":
            content = PAGE.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
        elif self.path == "/api/models":
            self.send_json(HTTPStatus.OK, {
                "models": [name for name in load_deployment_names(models_file) if name != judge_model],
                "prompt": load_default_prompt(prompts_file),
            })
        else:
            self.send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

    def do_POST(self) -> None:
        if self.path != "/api/evaluate":
            self.send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length))
            prompt, requested_models = payload.get("prompt", "").strip(), payload.get("models", [])
            available_models = set(load_deployment_names(models_file)) - {judge_model}
            if not prompt:
                raise ValueError("Enter an evaluation prompt.")
            if not isinstance(requested_models, list) or not requested_models:
                raise ValueError("Select at least one candidate model.")
            if not all(isinstance(model, str) and model in available_models for model in requested_models):
                raise ValueError("One or more selected models are unavailable.")
            self.send_json(HTTPStatus.OK, {"results": evaluate_models(prompt, requested_models)})
        except (json.JSONDecodeError, ValueError) as error:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": str(error)})


if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", 8000), EvaluationRequestHandler)
    print("Model Evaluation Lab is running at http://127.0.0.1:8000")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped.")
    finally:
        server.server_close()