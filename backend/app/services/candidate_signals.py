"""Limits and levers of the five savings signals of a call group (registro de chamadas, D4, D5, D8).

Initial values, to be calibrated with real calls. Every signal is computed in SQL over the group's
calls that reported usage (`state != none`); the limits below only decide when it turns on.
"""

from dataclasses import dataclass

MIN_CALLS = 3  # a group with fewer calls than this shows no signal

# Mecânica: share of steps that only ran mechanical tools (steps_reported calls only).
MECHANICAL_MIN_STEPS = 5
MECHANICAL_MIN_RATIO = 0.5

# Repetida: share of the calls that have the same tool signature.
REPEATED_MIN_RATIO = 0.6

# Saída previsível: structured output (`json`) whose output tokens are a small part of the input.
PREDICTABLE_OUTPUT_KINDS = ("json",)
PREDICTABLE_MAX_OUTPUT_RATIO = 0.05
PREDICTABLE_MIN_CALL_RATIO = 0.6

# Contexto inflado: input + cache tokens per step is high and little of it comes from the cache.
INFLATED_MIN_TOKENS_PER_STEP = 20_000
INFLATED_MAX_CACHE_READ_RATIO = 0.5

# Desperdício: share of the tokens spent by failed or cancelled runs, or by retries.
WASTE_STATUSES = ("failed", "cancelled")
WASTE_MIN_RATIO = 0.2

TOP_SIGNATURES = 5


@dataclass(frozen=True)
class SignalSpec:
    """A signal and the value of its `threshold`: the group's measured value must reach it."""

    key: str
    label: str
    threshold: float
    lever: str


SIGNALS = (
    SignalSpec(
        "mechanical", "Mecânica", MECHANICAL_MIN_RATIO,
        "Mover os passos mecânicos para um script ou comando determinístico, fora do modelo.",
    ),
    SignalSpec(
        "repeated", "Repetida", REPEATED_MIN_RATIO,
        "Transformar a sequência repetida de ferramentas em um script ou em um resultado reaproveitado.",
    ),
    SignalSpec(
        "predictable_output", "Saída previsível", PREDICTABLE_MIN_CALL_RATIO,
        "Usar um modelo menor ou uma saída com schema fixo, pois a resposta é estruturada e curta.",
    ),
    SignalSpec(
        "inflated_context", "Contexto inflado", INFLATED_MIN_TOKENS_PER_STEP,
        "Reduzir o contexto por passo (menos arquivos e histórico) e preservar o prefixo para o cache.",
    ),
    SignalSpec(
        "waste", "Desperdício", WASTE_MIN_RATIO,
        "Atacar a causa das falhas, cancelamentos e reexecuções antes de gastar mais tokens.",
    ),
)
