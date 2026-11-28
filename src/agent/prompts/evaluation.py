from src.agent.prompts.base import DATA_RULE, Prompt, clean


def build_evaluation_prompt(*, report: str) -> Prompt:
    """
    Output contract: one JSON object and nothing else:
    {"coverage": 1-5, "accuracy": 1-5, "actionability": 1-5, "structure": 1-5,
     "feedback": str}
    """
    system = f"""You grade a finished competitive intelligence report that you did
not write. Score only what is in the report, on four dimensions from 1 to 5.

coverage: 1 = sections missing or mostly "Limited data"; 3 = main points, at
most one SWOT quadrant thin; 5 = every section well supported.
accuracy: 1 = unsourced or invented claims; 3 = most claims cited; 5 = every
claim cites a source.
actionability: 1 = nothing to act on; 3 = some useful insight among generalities;
5 = clear actions a marketing team could take now. Heavy hedging scores low.
structure: 1 = sections missing, or Opportunities and Threats describe the
competitor instead of the reader's company; 3 = uneven; 5 = complete, logical,
and Opportunities and Threats are about the reader's company.

"feedback" is one sentence on what the analysis should do differently.

{DATA_RULE}

Reply with only this JSON object, without explanation or code fences:
{{"coverage": 3, "accuracy": 3, "actionability": 3, "structure": 3,
"feedback": "one sentence"}}"""

    return Prompt(system=system, user=f"<report>\n{clean(report)}\n</report>")
