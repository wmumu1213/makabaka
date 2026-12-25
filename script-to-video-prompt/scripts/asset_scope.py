"""Strict V1.3: compare actual shot references with a separately adopted contract.

This validates identifiers, not file contents, editorial choices or permission.
"""
from validate_plan import idx, lookup, require, table


def declared_scope(contract):
    assets = lookup(table(contract.get("assets", []), "assets"), "asset id")
    available = {key for key, row in assets.items() if row.get("status") == "available"}
    scope = contract.get("asset_shot_scope", {})
    require(type(scope) is dict and set(scope) == available,
            "asset_shot_scope: keys must exactly match available contract assets")
    for aid, shots in scope.items():
        require(type(shots) is list, f"asset_shot_scope.{aid}: expected shot ID list")
        for sid in shots:
            idx(sid, f"asset_shot_scope.{aid}")
        require(len(shots) == len(set(shots)), f"asset_shot_scope.{aid}: duplicate shot ID")
    return scope


def validate_asset_scope(contract, plan):
    scope = declared_scope(contract)
    rows = lookup(table(plan.get("shots"), "shots"), "shot id")
    expected = {sid: set() for sid in rows}
    for aid, shots in scope.items():
        for sid in shots:
            require(sid in rows, f"asset_shot_scope.{aid}: unknown shot {sid}")
            expected[sid].add(aid)
    for sid, row in rows.items():
        refs = row.get("refs", [])
        require(type(refs) is list and all(type(ref) is str for ref in refs) and
                len(refs) == len(set(refs)), f"asset_shot_scope: invalid/duplicate refs in {sid}")
        missing = sorted(expected[sid] - set(refs))
        extra = sorted(set(refs) - expected[sid])
        require(not (missing or extra),
                f"asset_shot_scope {sid}: missing={missing}, extra={extra}")
    return {"status": "ADOPTED_ASSET_SHOT_IDS_MATCH_PLAN_ONLY",
            "by_shot": {sid: sorted(ids) for sid, ids in expected.items()},
            "unused_available_assets": sorted(aid for aid, shots in scope.items() if not shots),
            "scope": "Exact ID sets only; no pixel, appearance, source suitability or rendered-media judgment."}
