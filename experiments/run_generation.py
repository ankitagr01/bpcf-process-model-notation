"""LLM generation runner for the format-comparison experiments.

For every (model x format x description x run) cell, sends the format's
system prompt + the process description and stores the raw output with
token usage and latency. Resumable: existing result files are skipped.

Config via experiments/.env (see .env.example). Baseline formatting
instructions are read from the locally cloned reference repo (Brissard
et al.) for comparability; BPCF/TOON instructions are ours.

Usage:
  uv run --group experiments python experiments/run_generation.py \
      --models gpt-4o --formats bpcf_core,pme --runs 1 --stems 01,02 [--arm basic]
"""

import argparse
import asyncio
import json
import os
import time
from pathlib import Path

import litellm

ROOT = Path(__file__).resolve().parent.parent
PROMPTS = ROOT / "experiments/prompts"
BRISSARD_PROMPTS = ROOT / "data/lama_west/prompts/basic/formatting_instructions"
DESCRIPTIONS = ROOT / "data/pmo_dataset/descriptions"
RESULTS = ROOT / "results/generations"

SYSTEM_TEMPLATE = """## Task

You are a process modeling expert.
Your task is to create a process model based on a textual process description.
You need to follow closely the modeling and formatting instructions to output a valid model.

## Modeling instructions

{modeling_instructions}

## Formatting instructions

{formatting_instructions}
"""

# format key -> (instructions file, source)
FORMATS = {
    "bpcf_core": PROMPTS / "bpcf_core.md",
    "bpcf_core_fs": PROMPTS / "bpcf_core_fewshot.md",
    "bpcf_strict": PROMPTS / "bpcf_strict.md",
    "bpcf_full": PROMPTS / "bpcf_full.md",
    "toon_flat": PROMPTS / "toon_flat.md",
    "toon_nested": PROMPTS / "toon_nested.md",
    "pme": BRISSARD_PROMPTS / "pme.md",
    "json_branches": BRISSARD_PROMPTS / "json_branches.md",
    "bpmn_text": BRISSARD_PROMPTS / "bpmn_text.md",
    "mermaid": BRISSARD_PROMPTS / "mermaid.md",
    "bpmn_xml": BRISSARD_PROMPTS / "bpmn.md",
}

MAX_TOKENS = 8000
CONCURRENCY = 8
RETRIES = 3


def load_env() -> None:
    env_path = ROOT / "experiments/.env"
    if not env_path.exists():
        raise SystemExit("experiments/.env missing — copy .env.example and fill in credentials")
    for line in env_path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, _, value = line.partition("=")
            if value.strip():
                os.environ.setdefault(key.strip(), value.strip())


def model_registry() -> dict:
    """Maps model nicknames to litellm completion kwargs. A `_token_param`
    entry names the output-limit kwarg the endpoint expects (newer Azure
    and reasoning models require `max_completion_tokens`)."""
    registry = {}
    azure_common = {
        "api_key": os.environ.get("AZURE_API_KEY"),
        "api_base": os.environ.get("AZURE_API_BASE"),
        "api_version": os.environ.get("AZURE_API_VERSION", "2024-10-21"),
    }
    if os.environ.get("AZURE_GPT4O_DEPLOYMENT"):
        registry["gpt-4o"] = {
            "model": f"azure/{os.environ['AZURE_GPT4O_DEPLOYMENT']}",
            **azure_common,
            "_token_param": "max_tokens",
        }
    if os.environ.get("AZURE_GPT51_DEPLOYMENT"):
        registry["gpt-5.1"] = {
            "model": f"azure/{os.environ['AZURE_GPT51_DEPLOYMENT']}",
            **azure_common,
            "_token_param": "max_completion_tokens",
        }
    if os.environ.get("LITELLM_BASE_URL"):
        gemini = {
            "model": f"openai/{os.environ.get('LITELLM_GEMINI_MODEL', 'gemini-2.5-pro')}",
            "api_key": os.environ.get("LITELLM_API_KEY"),
            "api_base": os.environ.get("LITELLM_BASE_URL"),
            "_token_param": "max_tokens",
        }
        budget = os.environ.get("GEMINI_THINKING_BUDGET")
        if budget:
            gemini["extra_body"] = {"thinking": {"type": "enabled", "budget_tokens": int(budget)}}
        registry["gemini-2.5-pro"] = gemini
        registry["gemini-2.5-flash"] = {  # cheap tier; thinking fully off
            "model": "openai/gemini-2.5-flash",
            "api_key": os.environ.get("LITELLM_API_KEY"),
            "api_base": os.environ.get("LITELLM_BASE_URL"),
            "_token_param": "max_tokens",
            "extra_body": {"thinking": {"type": "enabled", "budget_tokens": 0}},
        }
    elif os.environ.get("VERTEXAI_PROJECT"):
        registry["gemini-2.5-pro"] = {
            "model": "vertex_ai/gemini-2.5-pro",
            "vertex_project": os.environ["VERTEXAI_PROJECT"],
            "vertex_location": os.environ.get("VERTEXAI_LOCATION", "europe-west4"),
            "_token_param": "max_tokens",
        }
    if os.environ.get("LLAMA_API_BASE"):
        registry["llama-3.3-70b"] = {
            "model": f"openai/{os.environ.get('LLAMA_MODEL', 'llama-3.3-70b-instruct')}",
            "api_key": os.environ.get("LLAMA_API_KEY", "none"),
            "api_base": os.environ["LLAMA_API_BASE"],
            "_token_param": "max_tokens",
        }
    return registry


def build_system_prompt(format_key: str, arm: str, modeling_variant: str = "default") -> str:
    if modeling_variant == "default":
        modeling = (ROOT / "data/lama_west/prompts/basic/modeling_instructions.md").read_text()
    else:  # paraphrased variants for the prompt-sensitivity study
        modeling = (PROMPTS / f"modeling_{modeling_variant}.md").read_text()
    if arm == "full":
        # full arm allows pools/lanes/message flows; relax the basic-only constraints
        modeling += (
            "\n### Extended scope\n\n"
            "If the description involves multiple organizations or roles, model them as pools "
            "(or lanes within a pool) and use message flows between pools. Message start events, "
            "intermediate events and typed tasks may be used where the description implies them.\n"
        )
    instructions_file = FORMATS[format_key]
    if arm == "full" and format_key == "pme":
        # the published PME instructions cover only the basic subset; the full
        # arm uses an extended version with the pools/messageFlows schema
        instructions_file = PROMPTS / "pme_full.md"
    formatting = instructions_file.read_text()
    return SYSTEM_TEMPLATE.format(modeling_instructions=modeling, formatting_instructions=formatting)


async def generate_one(sem, kwargs: dict, system: str, description: str, out_path: Path, meta: dict):
    kwargs = dict(kwargs)
    token_param = kwargs.pop("_token_param", "max_tokens")
    async with sem:
        for attempt in range(1, RETRIES + 1):
            start = time.perf_counter()
            try:
                response = await litellm.acompletion(
                    messages=[
                        {"role": "system", "content": system},
                        {"role": "user", "content": description},
                    ],
                    temperature=0,
                    timeout=180,
                    **{token_param: MAX_TOKENS},
                    **kwargs,
                )
                latency = time.perf_counter() - start
                usage = response.usage
                details = getattr(usage, "completion_tokens_details", None)
                record = {
                    **meta,
                    "output": response.choices[0].message.content,
                    "input_tokens": usage.prompt_tokens,
                    "output_tokens": usage.completion_tokens,
                    "reasoning_tokens": getattr(details, "reasoning_tokens", None) if details else None,
                    "latency_s": round(latency, 3),
                    "finish_reason": response.choices[0].finish_reason,
                    "served_model": getattr(response, "model", None),
                    "attempt": attempt,
                }
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_text(json.dumps(record, indent=1))
                print(f"ok  {out_path.relative_to(RESULTS)}  {latency:.1f}s")
                return
            except Exception as err:  # noqa: BLE001 — record and retry on any API error
                print(f"err {meta['model']}/{meta['format']}/{meta['stem']} r{meta['run']} "
                      f"attempt {attempt}: {type(err).__name__}: {err}")
                if attempt == RETRIES:
                    out_path.parent.mkdir(parents=True, exist_ok=True)
                    out_path.with_suffix(".error.json").write_text(
                        json.dumps({**meta, "error": f"{type(err).__name__}: {err}"})
                    )
                else:
                    await asyncio.sleep(5 * attempt)


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", default="gpt-4o")
    parser.add_argument("--formats", default=",".join(FORMATS))
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--stems", default="")  # default: all 55
    parser.add_argument("--arm", choices=("basic", "full"), default="basic")
    parser.add_argument("--modeling", choices=("default", "v2", "v3"), default="default")
    args = parser.parse_args()
    subdir = args.arm if args.modeling == "default" else f"{args.arm}_m{args.modeling}"

    load_env()
    registry = model_registry()
    models = [m.strip() for m in args.models.split(",")]
    for model in models:
        if model not in registry:
            raise SystemExit(f"model {model!r} not configured in .env (have: {list(registry)})")
    formats = [f.strip() for f in args.formats.split(",")]
    stems = [s.strip() for s in args.stems.split(",") if s.strip()] or [f"{i:02d}" for i in range(1, 56)]

    sem = asyncio.Semaphore(CONCURRENCY)
    tasks = []
    for model in models:
        for format_key in formats:
            system = build_system_prompt(format_key, args.arm, args.modeling)
            for stem in stems:
                description = (DESCRIPTIONS / f"{stem}.txt").read_text()
                for run in range(1, args.runs + 1):
                    out_path = RESULTS / subdir / model / format_key / f"{stem}_r{run}.json"
                    if out_path.exists():
                        continue
                    meta = {"arm": args.arm, "model": model, "format": format_key, "stem": stem, "run": run}
                    tasks.append(generate_one(sem, registry[model], system, description, out_path, meta))
    print(f"{len(tasks)} calls to make")
    await asyncio.gather(*tasks)


if __name__ == "__main__":
    asyncio.run(main())
