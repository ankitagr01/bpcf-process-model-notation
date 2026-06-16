"""PME similarity — clean-room reimplementation.

Metric from Voelter et al. (2024), as used by Brissard et al. (2025)
for the PMo benchmark: per element category, generated and reference
lists are matched greedily by sentence-embedding cosine similarity
(stsb-mpnet-base-v2, threshold 0.7), duplicates are disambiguated by
frequency indexing, and a Dice coefficient is computed; the overall
score is the union-size-weighted mean over all category scores.

Implemented from the published metric definition; validated against
the reference implementation's behavior on PMo ground truth (their
repo has no license, so no code is reused).

The embedding function is injectable so unit tests run without the
model; experiments use `mpnet_similarity` (requires the
`experiments` dependency group).
"""

from __future__ import annotations

from typing import Callable

SIMILARITY_THRESHOLD = 0.7

SimilarityFunc = Callable[[str, str], float]


# --- embedding backend (lazy; experiments only) ---------------------

_model = None
_embedding_cache: dict[str, object] = {}


def mpnet_similarity(text1: str, text2: str) -> float:
    """Cosine similarity via sentence-transformers/stsb-mpnet-base-v2."""
    global _model
    if _model is None:
        from sentence_transformers import SentenceTransformer

        _model = SentenceTransformer("sentence-transformers/stsb-mpnet-base-v2")
    from sentence_transformers.util import cos_sim

    embeddings = []
    for text in (text1, text2):
        if text not in _embedding_cache:
            _embedding_cache[text] = _model.encode(text)
        embeddings.append(_embedding_cache[text])
    return float(cos_sim(embeddings[0], embeddings[1]))


# --- core matching ---------------------------------------------------


def _match_similar(
    reference: list[str], generated: list[str], similarity: SimilarityFunc, threshold: float
) -> list[str]:
    """Greedy 1:1 matching: each generated item is replaced by the best
    still-unmatched reference item with similarity >= threshold."""
    generated = list(generated)
    scores = []
    for i, ref in enumerate(reference):
        for j, gen in enumerate(generated):
            if ref == gen:
                scores.append((1.0, i, j))
            else:
                scores.append((similarity(ref, gen), i, j))
    matched_ref: set[int] = set()
    matched_gen: set[int] = set()
    for score, i, j in sorted(scores, key=lambda t: t[0], reverse=True):
        if score < threshold:
            break
        if i in matched_ref or j in matched_gen:
            continue
        generated[j] = reference[i]
        matched_ref.add(i)
        matched_gen.add(j)
    return generated


def _index_duplicates(items: list[str]) -> list[str]:
    counts: dict[str, int] = {}
    out = []
    for item in items:
        n = counts.get(item, 0)
        out.append(f"{item}{n}")
        counts[item] = n + 1
    return out


def _dice(list1: list[str], list2: list[str]) -> tuple[float, int]:
    set1, set2 = set(list1), set(list2)
    union = len(set1) + len(set2)
    if union == 0:
        return 1.0, 0
    return 2.0 * len(set1 & set2) / union, union


def similarity_sfa(
    reference: list[str],
    generated: list[str],
    similarity: SimilarityFunc,
    threshold: float = SIMILARITY_THRESHOLD,
) -> tuple[float, int]:
    """Semantic- and frequency-aware Dice similarity of two lists.
    Returns (score, union_size); union_size weights the overall mean."""
    equalized = _match_similar(reference, generated, similarity, threshold)
    return _dice(_index_duplicates(list(reference)), _index_duplicates(equalized))


def _weighted(parts: list[tuple[float, int]]) -> float:
    denominator = sum(w for _, w in parts)
    if denominator == 0:
        return 0.0
    return sum(s * w for s, w in parts) / denominator


# --- PME field extraction (mirrors the published schema) -------------


def _named(elements: list[dict], attribute: str) -> list[str]:
    return [e[attribute] for e in elements if e.get(attribute)]


def _ref_value(pme: dict, ref_id: str, include_pools: bool) -> str:
    sublists = pme.get("tasks", []) + pme.get("events", [])
    if include_pools:
        sublists += pme.get("pools", [])
    for el in sublists:
        if el.get("id") == ref_id:
            return el.get("name", "")
    for gw in pme.get("gateways", []):
        if gw.get("id") == ref_id:
            return gw.get("type", "")  # gateways are referenced by type
    return ""


def flow_strings(pme: dict, key: str, include_pools: bool) -> list[str]:
    flows = []
    for flow in pme.get(key, []):
        source = _ref_value(pme, flow["sourceRef"], include_pools)
        target = _ref_value(pme, flow["targetRef"], include_pools)
        middle = flow.get("condition", "") if key == "sequenceFlows" else flow.get("message", "")
        flows.append(" ".join([source, middle or "", target]))
    return flows


def swimlane_strings(pme: dict) -> tuple[list[str], list[str]]:
    names, with_refs = [], []
    for pool in pme.get("pools", []):
        pool_name = pool.get("name", "")
        lanes = pool.get("lanes", [])
        if not lanes:
            names.append(pool_name)
        for ref in pool.get("elemRefs", []):
            with_refs.append(f"{pool_name} - {_ref_value(pme, ref, include_pools=False)}")
        for lane in lanes:
            lane_name = f"{pool_name} - {lane.get('name', '')}"
            names.append(lane_name)
            for ref in lane.get("elemRefs", []):
                with_refs.append(f"{lane_name} - {_ref_value(pme, ref, include_pools=False)}")
    return names, with_refs


# --- public scoring API ----------------------------------------------


def score_pme(
    reference: dict,
    generated: dict,
    similarity: SimilarityFunc = mpnet_similarity,
    threshold: float = SIMILARITY_THRESHOLD,
    profile: str = "basic",
) -> dict:
    """Score a generated PME instance against a reference instance.

    profile="basic": tasks/events/gateways (names+types) + sequence flows
    — matches the published generation-experiment setting.
    profile="full": adds message flows and swimlanes (with refs).
    Returns sub-scores plus the union-weighted "overall".
    """
    include_pools = profile == "full"
    parts: dict[str, tuple[float, int]] = {}
    for category, attribute in (
        ("task_names", "name"), ("task_types", "type"),
        ("event_names", "name"), ("event_types", "type"),
        ("gateway_names", "name"), ("gateway_types", "type"),
    ):
        sublist = category.split("_")[0] + "s"
        parts[category] = similarity_sfa(
            _named(reference.get(sublist, []), attribute),
            _named(generated.get(sublist, []), attribute),
            similarity, threshold,
        )
    parts["sequence_flows"] = similarity_sfa(
        flow_strings(reference, "sequenceFlows", include_pools),
        flow_strings(generated, "sequenceFlows", include_pools),
        similarity, threshold,
    )
    if include_pools:
        parts["message_flows"] = similarity_sfa(
            flow_strings(reference, "messageFlows", include_pools),
            flow_strings(generated, "messageFlows", include_pools),
            similarity, threshold,
        )
        ref_names, ref_refs = swimlane_strings(reference)
        gen_names, gen_refs = swimlane_strings(generated)
        parts["swimlane_names"] = similarity_sfa(ref_names, gen_names, similarity, threshold)
        parts["swimlane_refs"] = similarity_sfa(ref_refs, gen_refs, similarity, threshold)

    scores = {category: score for category, (score, _) in parts.items()}
    scores["overall"] = _weighted(list(parts.values()))
    scores["tasks_overall"] = _weighted([parts["task_names"], parts["task_types"]])
    scores["events_overall"] = _weighted([parts["event_names"], parts["event_types"]])
    scores["gateways_overall"] = _weighted([parts["gateway_names"], parts["gateway_types"]])
    return scores
