from __future__ import annotations

import asyncio
import html
import sys
from pathlib import Path

import httpx
import streamlit as st

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from lineageproof.config import Settings  # noqa: E402
from lineageproof.models import VerificationResult  # noqa: E402
from lineageproof.orchestrator import investigate, verification_markdown, writeback  # noqa: E402
from lineageproof.scenarios import SCENARIOS  # noqa: E402


st.set_page_config(
    page_title="LineageProof",
    page_icon="◇",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    .stApp { background: #07111f; color: #e6edf7; }
    [data-testid="stSidebar"] { background: #0b1728; border-right: 1px solid #20324a; }
    .lp-hero { padding: 1.25rem 1.5rem; border: 1px solid #263b58; border-radius: 16px;
      background: linear-gradient(135deg, #0e2038 0%, #0a1627 65%, #14253d 100%); }
    .lp-kicker { color: #70e1c4; letter-spacing: .14em; font-size: .72rem; font-weight: 800; }
    .lp-title { font-size: 2.25rem; font-weight: 800; margin: .2rem 0; }
    .lp-subtitle { color: #a8b8ce; max-width: 900px; }
    .lp-phase { border: 1px solid #263b58; background: #0d1a2c; border-radius: 12px;
      padding: .85rem 1rem; min-height: 96px; }
    .lp-phase b { color: #70e1c4; }
    .lp-agent { border-left: 3px solid #70e1c4; background: #0c192a; padding: .8rem 1rem;
      border-radius: 4px 12px 12px 4px; margin-bottom: .6rem; }
    .lp-status { display: inline-block; padding: .25rem .65rem; border-radius: 999px;
      background: #11372f; color: #83f2d1; font-weight: 700; font-size: .8rem; }
    div[data-testid="stMetric"] { background: #0d1a2c; border: 1px solid #263b58;
      padding: .75rem; border-radius: 12px; }
    div[data-testid="stMetricValue"] { font-size: 2rem; }
    .lp-challenge { color: #f2c879; margin-top: .45rem; font-size: .92rem; }
    </style>
    """,
    unsafe_allow_html=True,
)


def service_status(settings: Settings) -> tuple[bool, bool]:
    try:
        datahub = httpx.get(
            f"{settings.datahub_gms_url}/entities/urn:li:corpuser:datahub",
            headers={"Authorization": f"Bearer {settings.datahub_gms_token}"},
            timeout=3,
        ).status_code == 200
    except httpx.HTTPError:
        datahub = False
    try:
        ollama = httpx.get(f"{settings.ollama_url}/api/tags", timeout=3).status_code == 200
    except httpx.HTTPError:
        ollama = False
    return datahub, ollama


settings = Settings()
errors = settings.validate()
datahub_ok, ollama_ok = service_status(settings)

with st.sidebar:
    st.markdown("## ◇ LineageProof")
    st.caption("Truth survives collision.")
    st.markdown("### Runtime")
    st.write("🟢 DataHub GMS" if datahub_ok else "🔴 DataHub GMS")
    st.write("🟢 DataHub MCP" if datahub_ok and not errors else "🟠 DataHub MCP")
    st.write("🟢 Gemma 3 / Ollama" if ollama_ok else "🔴 Gemma 3 / Ollama")
    st.divider()
    st.caption("MCP writeback requires explicit human approval. Source rows are always read-only.")

st.markdown(
    """
    <div class="lp-hero">
      <div class="lp-kicker">DATAHUB CONTEXT × ADVERSARIAL VERIFICATION</div>
      <div class="lp-title">LineageProof</div>
      <div class="lp-subtitle">A multi-agent circuit breaker that proves which downstream branch is unsafe,
      protects unaffected data products, and writes the verified decision back to DataHub.</div>
    </div>
    """,
    unsafe_allow_html=True,
)

st.write("")
phase_cols = st.columns(4)
for column, number, title, text in zip(
    phase_cols,
    ["01", "02", "03", "04"],
    ["Diverge", "Collide", "Converge", "Validate"],
    [
        "Collect SQL facts and DataHub context.",
        "Investigator and Skeptic attack the claim.",
        "Arbiter selects the narrowest safe action.",
        "Human approves durable MCP writeback.",
    ],
):
    column.markdown(
        f'<div class="lp-phase"><b>{number} · {title}</b><br><span>{text}</span></div>',
        unsafe_allow_html=True,
    )

if errors:
    st.error("Configuration is incomplete:\n\n" + "\n".join(f"- {error}" for error in errors))
    st.stop()

st.markdown("### Choose a planted incident")
labels = {key: value.title for key, value in SCENARIOS.items()}
scenario_key = st.selectbox(
    "Incident",
    options=list(labels),
    format_func=lambda key: labels[key],
    label_visibility="collapsed",
)
scenario = SCENARIOS[scenario_key]
st.caption(f"{scenario.description} Kill surface: {scenario.kill_surface}")

if st.button("Run adversarial verification", type="primary", width="stretch"):
    with st.status("Reading DataHub through MCP and running agent collision…", expanded=True) as status:
        st.write("Collecting deterministic SQLite evidence")
        st.write("Reading entity metadata and 3-hop lineage through DataHub MCP")
        st.write("Running Investigator → Skeptic → Arbiter")
        try:
            result = asyncio.run(investigate(scenario_key, settings))
            st.session_state["result"] = result.model_dump(mode="json")
            status.update(label="Verification complete", state="complete", expanded=False)
        except Exception as exc:
            status.update(label="Verification failed", state="error")
            st.exception(exc)

if payload := st.session_state.get("result"):
    result = VerificationResult.model_validate(payload)
    st.markdown("---")
    st.markdown(f"### {result.axiom_id} · {result.title}")
    st.markdown(f'<span class="lp-status">{result.status}</span>', unsafe_allow_html=True)

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Confidence", f"{result.confidence:.1%}")
    m2.metric("Affected rows", f"{result.sql_evidence.affected_rows:,}")
    if result.decision == "HALT_AFFECTED_BRANCH":
        m3.metric("Halt", result.affected_asset)
        m4.metric("Keep running", result.protected_asset)
    else:
        m3.metric("Action", "No automatic halt")
        m4.metric("Reason", "Scope not proven")

    st.markdown("### Agent collision")
    for finding in [result.investigator, result.skeptic, result.arbiter]:
        reasons = "<br>".join(f"• {html.escape(reason)}" for reason in finding.reasoning)
        challenges = " · ".join(html.escape(item) for item in finding.challenges)
        st.markdown(
            f'<div class="lp-agent"><b>{html.escape(finding.agent)}</b> · '
            f'{html.escape(finding.verdict)} · '
            f'{finding.confidence:.0%}<br>{reasons}'
            f'<div class="lp-challenge"><b>Challenge / kill test:</b> {challenges}</div></div>',
            unsafe_allow_html=True,
        )

    with st.expander("Evidence samples"):
        st.dataframe(result.sql_evidence.sample_rows, width="stretch")
        st.code(result.sql_evidence.query, language="sql")
    with st.expander("DataHub MCP evidence"):
        st.json(result.mcp_context)
    with st.expander("Verification document preview"):
        st.markdown(verification_markdown(result))

    st.markdown("### Human approval gate")
    approved = st.checkbox(
        "I approve saving this verified analysis to DataHub as a document linked to the affected asset."
    )
    if st.button(
        "Write verified result back through MCP",
        type="primary",
        disabled=not approved,
        width="stretch",
    ):
        try:
            with st.spinner("Writing through DataHub MCP…"):
                response = asyncio.run(writeback(result, settings))
            st.success("Writeback complete. The next human or agent can inherit this decision.")
            st.json(response)
        except Exception as exc:
            st.exception(exc)
