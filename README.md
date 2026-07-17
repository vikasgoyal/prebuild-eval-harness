# Model Evaluation Lab

A local web app for comparing Azure AI Foundry model deployments against a single prompt. Each candidate response is scored by the fixed judge deployment, `gpt-5.4-mini`, and the page shows latency, token use, JSON validation, score, rationale, and full responses.

## Prerequisites

- Python 3.10 or later
- Access to an Azure AI Foundry resource with the deployments listed in `models.jsonl`
- Azure CLI authenticated to an identity that can invoke those deployments

## Setup

Create and activate a virtual environment:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Set your resource's OpenAI v1 endpoint for the current PowerShell session, then authenticate:

```powershell
$env:AZURE_OPENAI_ENDPOINT = "https://your-resource.services.ai.azure.com/openai/v1"
az login
```

The signed-in identity must have permission to use the Azure AI Foundry resource. The app uses `DefaultAzureCredential`; no API keys are stored in this repository.

## Run

On Windows, start the app with:

```powershell
.\start-model-evaluator.bat
```

The launcher stops an existing process listening on port `8000`, then starts the app at http://127.0.0.1:8000.

You can also run it directly:

```powershell
python prebuild-eval-harness.py
```

## Configuration

- `models.jsonl` lists the selectable candidate deployments. The judge, `gpt-5.4-mini`, is automatically excluded from the list.
- `prompts.jsonl` supplies the first prompt shown in the editor when the page loads.
- Generated HTML reports are ignored by Git because evaluation prompts and responses may contain sensitive content.

## Security

Do not commit `.env` files, Azure credentials, production prompts, or evaluation output. Use `.env.example` only as a configuration reference; the app reads `AZURE_OPENAI_ENDPOINT` from the process environment.