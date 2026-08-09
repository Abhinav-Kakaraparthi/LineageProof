from lineageproof.orchestrator import calculate_confidence


def test_high_confidence_requires_sql_and_lineage():
    urn = "urn:li:dataset:(urn:li:dataPlatform:sqlite,healthcare.main.mart_billing,PROD)"
    context = {"entity": {"urn": urn, "name": "mart_billing"}}
    score = calculate_confidence(
        affected_rows=100,
        target_urn=urn,
        affected_branch="mart_billing",
        mcp_context=context,
        investigator_confidence=0.9,
        skeptic_confidence=0.8,
        scope_proven=True,
    )
    assert score == 0.97


def test_no_sql_violation_cannot_verify():
    score = calculate_confidence(
        affected_rows=0,
        target_urn="urn:test",
        affected_branch="mart",
        mcp_context={},
        investigator_confidence=1.0,
        skeptic_confidence=1.0,
        scope_proven=False,
    )
    assert score == 0.2
